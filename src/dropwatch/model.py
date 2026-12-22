"""Score every learner-week: a small logistic regression, a spreadsheet rule, and a weekly calling policy."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Behaviour only. Gender, age, region, disability and deprivation are never inputs; they are used to check fairness.
FEATURES = ["days_since_seen", "active_days_2w", "activity_rank", "pace_vs_before", "missed_share", "missed_latest",
            "late_share", "score_below_60", "previous_attempts", "credits"]


@dataclass(frozen=True)
class Model:
    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray  # intercept first

    def score(self, df: pd.DataFrame) -> np.ndarray:
        x = (df[FEATURES].to_numpy(float) - self.mean) / self.scale
        return 1 / (1 + np.exp(-(self.weights[0] + x @ self.weights[1:])))


def fit(df: pd.DataFrame, ridge: float = 1.0, steps: int = 25) -> Model:
    """Logistic regression by Newton's method, with a light ridge penalty on everything except the intercept."""
    x = df[FEATURES].to_numpy(float)
    y = df["leaves_soon"].to_numpy(float)
    if not 0 < y.sum() < len(y):
        raise ValueError("training data needs both leavers and stayers")
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale == 0] = 1.0
    a = np.column_stack([np.ones(len(x)), (x - mean) / scale])
    penalty = np.full(a.shape[1], ridge)
    penalty[0] = 0.0
    w = np.zeros(a.shape[1])
    for _ in range(steps):
        p = 1 / (1 + np.exp(-(a @ w)))
        step = np.linalg.solve((a * (p * (1 - p))[:, None]).T @ a + np.diag(penalty), a.T @ (y - p) - penalty * w)
        w += step
        if np.abs(step).max() < 1e-8:
            break
    return Model(mean, scale, w)


def rule_score(df: pd.DataFrame) -> np.ndarray:
    """The spreadsheet version: missed the latest coursework, then share missed, then days quiet."""
    return (df["missed_latest"] * 100 + df["missed_share"] * 10 + df["days_since_seen"] * 0.1).to_numpy(float)


def auc(score: np.ndarray, y: np.ndarray) -> float:
    ranks = pd.Series(score).rank().to_numpy()
    pos = int(y.sum())
    return float((ranks[y.astype(bool)].sum() - pos * (pos + 1) / 2) / (pos * (len(y) - pos)))


def weekly_calls(df: pd.DataFrame, score: np.ndarray, share: float, rest_weeks: int,
                 fixed: int | None = None) -> pd.DataFrame:
    """Each week, call the top `share` of every class, skipping anyone called in the last `rest_weeks` weeks.

    `fixed` replaces the share with a set number of calls per class."""
    group = df.groupby(["course", "intake"]).ngroup().to_numpy()
    week, learner = df["week"].to_numpy(), df["learner_id"].to_numpy()
    order = np.lexsort((learner, -np.asarray(score), week, group))
    g, w, who = group[order], week[order], learner[order]
    starts = np.flatnonzero(np.r_[True, (g[1:] != g[:-1]) | (w[1:] != w[:-1])])
    last: dict[tuple, int] = {}
    picked = []
    for start, end in zip(starts, np.r_[starts[1:], len(order)], strict=True):
        left = fixed if fixed is not None else int(np.ceil((end - start) * share))
        for i in range(start, end):
            if left == 0:
                break
            if w[i] - last.get((g[i], who[i]), -999) >= rest_weeks:
                last[(g[i], who[i])] = w[i]
                picked.append(order[i])
                left -= 1
    return df[["course", "intake", "learner_id", "week"]].iloc[picked]

def reached(calls: pd.DataFrame, leavers: pd.DataFrame, horizon: int) -> pd.Series:
    """Days of notice for each leaver: the first call within `horizon` days before they left, or NaN if none."""
    m = leavers.reset_index(drop=True).reset_index(names="i").merge(calls, on=["course", "intake", "learner_id"])
    m["notice"] = m["withdrew_day"] - (m["week"] * 7 - 1)
    m = m[(m["notice"] > 0) & (m["notice"] <= horizon)]
    return m.groupby("i")["notice"].max().reindex(range(len(leavers)))
