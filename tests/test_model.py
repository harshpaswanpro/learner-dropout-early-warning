"""The model, the calling rules and the backtest."""

import numpy as np
import pandas as pd
import pytest

from dropwatch.calls import call_list
from dropwatch.model import FEATURES, auc, fit, reached, weekly_calls


def frame(n=4000, seed=1):
    rng = np.random.default_rng(seed)
    d = pd.DataFrame({f: rng.normal(size=n) for f in FEATURES})
    p = 1 / (1 + np.exp(-(-2 + 1.0 * d["missed_share"] - 0.5 * d["activity_rank"])))
    return d.assign(leaves_soon=rng.random(n) < p)


def test_fit_finds_the_weights_that_made_the_data():
    d = frame(40000)
    m = fit(d)
    w = dict(zip(FEATURES, m.weights[1:] / m.scale, strict=True))
    assert w["missed_share"] == pytest.approx(1.0, abs=0.06)
    assert w["activity_rank"] == pytest.approx(-0.5, abs=0.06)
    assert w["credits"] == pytest.approx(0, abs=0.06)
    assert m.score(d).mean() == pytest.approx(d["leaves_soon"].mean(), abs=1e-3)


def test_fit_needs_both_outcomes_and_copes_with_a_constant_column():
    d = frame()
    with pytest.raises(ValueError, match="leavers and stayers"):
        fit(d.assign(leaves_soon=False))
    assert np.isfinite(fit(d.assign(credits=60)).weights).all()


def test_auc_by_hand():
    y = np.array([0, 0, 1, 1])
    assert auc(np.array([1, 2, 3, 4]), y) == 1
    assert auc(np.array([1, 1, 1, 1]), y) == 0.5
    assert auc(np.array([1, 3, 2, 4]), y) == 0.75


def test_calls_respect_the_limit_and_the_rest_period():
    d = pd.DataFrame([("A", "J", i, w) for w in range(1, 9) for i in range(10)],
                     columns=["course", "intake", "learner_id", "week"])
    calls = weekly_calls(d, d["learner_id"].to_numpy(float), 0.2, rest_weeks=4)
    assert (calls.groupby("week").size() == 2).all()
    assert sorted(calls.loc[calls.week == 1, "learner_id"]) == [8, 9]
    assert sorted(calls.loc[calls.week == 2, "learner_id"]) == [6, 7]
    assert calls.groupby("learner_id")["week"].apply(lambda w: w.diff().min()).min() >= 4
    assert (weekly_calls(d, d["learner_id"].to_numpy(float), 0, 4, fixed=1).groupby("week").size() == 1).all()


def test_a_call_only_counts_in_the_28_days_before():
    calls = pd.DataFrame({"course": "A", "intake": "J", "learner_id": [1, 2, 3], "week": [3, 3, 3]})  # day 20
    leavers = pd.DataFrame({"course": "A", "intake": "J", "learner_id": [1, 2, 3, 4], "withdrew_day": [48, 49, 20, 30]})
    assert reached(calls, leavers, 28).fillna(-1).tolist() == [28, -1, -1, -1]


def test_backtest_never_trains_on_the_test_intake(real, bt):
    cfg, _, _ = real
    assert set(bt["test"]["intake"]) == {cfg.backtest["test_intake"]}
    auc_model = bt["ranking"].set_index("method").loc["model", "auc"]
    assert 0.65 < auc_model < 0.85  # much higher would mean the future is leaking in


def test_backtest_methods_spend_the_same_calls(bt):
    p = bt["policy"]
    assert (p.groupby("weekly_call_share")["calls"].nunique() == 1).all()
    wide = p.pivot(index="weekly_call_share", columns="method", values="share_reached")
    assert (wide["model"] > wide["random"] * 1.4).all() and (wide["rule"] > wide["random"] * 1.4).all()
    assert (bt["calibration"]["predicted"] - bt["calibration"]["actual"]).abs().max() < 0.02


def test_call_list_is_ranked_and_explained(bt):
    c = call_list(bt["test"], 12, 0.02, "CCC")
    assert c["risk_next_28_days"].is_monotonic_decreasing and (c["why"].str.len() > 0).all()
    assert len(c) == np.ceil((bt["test"].query("week == 12 and course == 'CCC'").shape[0]) * 0.02)
    with pytest.raises(ValueError, match="no learners"):
        call_list(bt["test"], 99, 0.02)
