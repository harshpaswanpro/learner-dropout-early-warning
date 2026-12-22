"""Write the small database that dashboards and AI agents read. It never holds personal attributes."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

TABLES = {
    "learner_weeks": "One row per learner per week (weeks 3 to 28) of the newest intake: activity, coursework, "
                     "and risk = predicted chance of leaving in the next 28 days. leaves_soon is what really happened.",
    "enrolments": "One row per learner per course for every intake: registration day, withdrawal day, final result. "
                  "Days count from the course start.",
    "funnel": "Learners at each step for every course and intake: enrolled, there on day 1, first coursework, "
              "halfway, passed.",
    "retention": "Share of day-1 learners still enrolled at the end of each week, for every course and intake.",
    "warning_signs": "How often learners leave within 28 days, by what they were doing at the time.",
    "backtest": "Share of leavers reached in time by the model, a spreadsheet rule and random calling, "
                "by calling capacity.",
}


def write_database(con: duckdb.DuckDBPyConnection, bt: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    weeks: pd.DataFrame = bt["test"].drop(columns=["withdrew_day", "rule", "clicks_2w"])
    con.register("weeks_df", weeks)
    con.register("policy_df", bt["policy"])
    con.execute(f"attach '{path.as_posix()}' as store")
    con.execute("create table store.learner_weeks as from weeks_df")
    con.execute("""create table store.enrolments as select course, intake, learner_id, registered_day, withdrew_day,
                   final_result, previous_attempts, credits from learners""")
    con.execute("create table store.backtest as from policy_df")
    for name in ("funnel", "retention", "warning_signs"):
        con.execute(f"create table store.{name} as from main.{name}")
    con.execute("detach store")
    con.unregister("weeks_df")
    con.unregister("policy_df")
