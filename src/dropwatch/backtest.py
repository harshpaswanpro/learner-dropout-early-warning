"""Train on older intakes, then replay the newest one week by week as if it were live."""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd

from .config import Config
from .model import Model, auc, fit, reached, rule_score, weekly_calls

GROUPS = {"gender": "gender", "disability": "disability", "age_band": "age_band",
          "deprivation": "case when imd_band is null then 'Unknown' "
                         "when try_cast(split_part(imd_band, '-', 1) as int) < 30 then 'Most deprived 30%' "
                         "else 'Other areas' end"}


def decision_rows(con: duckdb.DuckDBPyConnection, cfg: Config) -> pd.DataFrame:
    return con.execute("select * from features where week between ? and ? order by course, intake, week, learner_id",
                       [cfg.warning["first_week"], cfg.warning["last_week"]]).df()


def leavers_of(con: duckdb.DuckDBPyConnection, cfg: Config, intake: str) -> pd.DataFrame:
    """People who left while we were making calls, so each could have been reached at least once."""
    first = cfg.warning["first_week"] * 7 - 1
    last = cfg.warning["last_week"] * 7 - 1 + cfg.warning["horizon_days"]
    return con.execute("""select course, intake, learner_id, withdrew_day from learners
                          where intake = ? and withdrew_day > ? and withdrew_day <= ? and registered_day <= ?
                          order by all""", [intake, first, last, first]).df()


def backtest(con: duckdb.DuckDBPyConnection, cfg: Config) -> dict:
    w, b = cfg.warning, cfg.backtest
    rows = decision_rows(con, cfg)
    test_intake = b["test_intake"]
    train, test = rows[rows["intake"] != test_intake], rows[rows["intake"] == test_intake].reset_index(drop=True)
    if train.empty or test.empty:
        raise ValueError(f"backtest.test_intake {test_intake!r} leaves nothing to train on or to test")
    model: Model = fit(train)
    y = test["leaves_soon"].to_numpy(bool)
    scores = {"model": model.score(test), "rule": rule_score(test)}
    leavers = leavers_of(con, cfg, test_intake)
    rng = np.random.default_rng(b["seed"])

    table, notice_at = [], {}
    for share in b["call_shares"]:
        for name in ("model", "rule", "random"):
            runs = [scores[name]] if name in scores else [rng.random(len(test)) for _ in range(b["random_runs"])]
            result = []
            for s in runs:
                calls = weekly_calls(test, s, share, w["rest_weeks"])
                notice = reached(calls, leavers, w["horizon_days"])
                result.append((len(calls), notice.notna().sum(), notice.median()))
                if name in scores:
                    notice_at[(share, name)] = notice.notna().to_numpy()
            calls_n, hit, days = np.mean(result, axis=0)
            table.append({"weekly_call_share": share, "method": name, "calls": round(calls_n), "leavers": len(leavers),
                          "leavers_reached": round(hit, 1), "share_reached": hit / len(leavers),
                          "calls_per_leaver_reached": calls_n / hit, "median_days_notice": days})
    out = {"model": model, "test": test.assign(risk=scores["model"], rule=scores["rule"]), "leavers": leavers,
           "policy": pd.DataFrame(table)}

    out["ranking"] = pd.DataFrame([{"method": k, "auc": auc(s, y)} for k, s in scores.items()])
    band = pd.qcut(pd.Series(scores["model"]).rank(method="first"), 10, labels=False) + 1
    out["calibration"] = (pd.DataFrame({"risk_band": band, "predicted": scores["model"], "actual": y})
                          .groupby("risk_band").mean().reset_index())
    gaps = []
    for share in b["call_shares"]:
        diff = notice_at[(share, "model")].astype(float) - notice_at[(share, "rule")]
        boots = [diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(1000)]
        gaps.append({"weekly_call_share": share, "extra_share_reached": diff.mean(),
                     "low": np.quantile(boots, 0.025), "high": np.quantile(boots, 0.975)})
    out["model_vs_rule"] = pd.DataFrame(gaps)
    out["fairness"] = _fairness(con, leavers.assign(hit=notice_at[(w["weekly_call_share"], "model")]))
    return out


def _fairness(con: duckdb.DuckDBPyConnection, leavers: pd.DataFrame) -> pd.DataFrame:
    """Among people who left, was each group equally likely to get a call in time?"""
    con.register("leaver_hits", leavers)
    parts = [con.execute(f"""select '{name}' as attribute, coalesce({sql}, 'Unknown') as "group", count(*) as leavers,
                                    avg(hit::int) as share_reached
                             from leaver_hits join learners using (course, intake, learner_id)
                             group by all order by 2""").df() for name, sql in GROUPS.items()]
    con.unregister("leaver_hits")
    return pd.concat(parts, ignore_index=True)
