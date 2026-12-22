"""Turn scores into a list a mentor can use: who to call this week, and why."""

from __future__ import annotations

import numpy as np
import pandas as pd


def reasons(row) -> str:
    """Plain facts about the learner, strongest warning signs first."""
    out = []
    if row.missed_latest:
        out.append("missed the latest coursework")
    if row.coursework_missed > 1:
        out.append(f"has missed {int(row.coursework_missed)} of {int(row.coursework_due)} pieces so far")
    if row.days_since_seen >= 28:
        out.append("not seen for 28 days or more")
    elif row.days_since_seen > 7:
        out.append(f"not seen for {int(row.days_since_seen)} days")
    if row.pace_vs_before < 0.5 and row.days_since_seen <= 7:
        out.append("studying less than half as much as before")
    if row.mean_score < 50:
        out.append(f"average score {row.mean_score:.0f}")
    if not out and row.activity_rank < 0.25:
        out.append("in the least active quarter of the class")
    return "; ".join(out) or "small signs added together, no single cause"


def call_list(test: pd.DataFrame, week: int, share: float, course: str | None = None) -> pd.DataFrame:
    """The highest-risk learners of each class at the end of `week`."""
    d = test[(test["week"] == week) & ((test["course"] == course) | (course is None))]
    if d.empty:
        raise ValueError(f"no learners for week {week}" + (f" on course {course}" if course else ""))
    d = d.sort_values(["course", "risk", "learner_id"], ascending=[True, False, True])
    rank = d.groupby("course").cumcount()
    size = d.groupby("course")["learner_id"].transform("size")
    d = d[rank < np.ceil(size * share)]
    return pd.DataFrame({
        "course": d["course"], "intake": d["intake"], "week": d["week"], "learner_id": d["learner_id"],
        "risk_next_28_days": d["risk"].round(4), "why": [reasons(r) for r in d.itertuples()],
        "days_since_seen": d["days_since_seen"], "coursework_missed": d["coursework_missed"],
        "coursework_due": d["coursework_due"], "average_score": d["mean_score"].round(0)}).reset_index(drop=True)
