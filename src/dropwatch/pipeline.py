"""Load the tables, check them, and build one row of features per learner per week."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb

from .config import Config

log = logging.getLogger("dropwatch")
SQL = Path(__file__).with_name("sql")
TABLES = {"learners": "parquet", "weekly_activity": "parquet", "submissions": "parquet",
          "assessments": "csv", "courses": "csv"}


class DataError(RuntimeError):
    """The input data failed a check that would make the results wrong."""


@dataclass(frozen=True)
class Check:
    name: str
    status: str  # pass, warn or fail
    detail: str

    def as_dict(self) -> dict:
        return asdict(self)


def _one(con: duckdb.DuckDBPyConnection, sql: str) -> tuple:
    return con.execute(sql).fetchall()[0]


def run_checks(con: duckdb.DuckDBPyConnection, cfg: Config) -> list[Check]:
    checks = []

    def add(name: str, bad: bool, detail: str, level: str = "fail") -> None:
        checks.append(Check(name, level if bad else "pass", detail))

    rows, unique = _one(con, "select count(*), count(distinct (course, intake, learner_id)) from learners")
    add("one row per enrolment", rows != unique or rows == 0, f"{rows:,} rows, {unique:,} unique")
    unknown = _one(con, """select count(*) from learners l
                           where not exists (from courses c where c.course = l.course and c.intake = l.intake)""")[0]
    add("every enrolment has a course", unknown > 0, f"{unknown:,} without one")
    for table in ("weekly_activity", "submissions"):
        lost, total = _one(con, f"""select count(*) filter (l.learner_id is null), count(*) from {table} t
                                    left join learners l using (course, intake, learner_id)""")
        share = lost / max(1, total)
        add(f"{table} matches a learner", share > cfg.quality["max_unmatched_share"], f"{share:.2%} unmatched")
    bad = _one(con, "select count(*) from submissions where score not between 0 and 100")[0]
    add("scores are between 0 and 100", bad > 0, f"{bad:,} outside the range")
    bad = _one(con, "select count(*) from weekly_activity where clicks <= 0 or active_days not between 1 and 200")[0]
    add("activity counts are possible", bad > 0, f"{bad:,} impossible rows")
    bad = _one(con, """select count(*) from learners
                       where withdrew_day is not null and final_result in ('Pass', 'Distinction')""")[0]
    add("nobody withdrew and also passed", bad > 0, f"{bad:,} rows")
    undated = _one(con, "select count(*) from learners where withdrew_day is null and final_result = 'Withdrawn'")[0]
    add("withdrawals have a date", undated > 0, f"{undated:,} have no date and are treated as staying", "warn")
    odd = con.execute("""select a.course, a.intake, a.due_day, avg((s.score <= 1)::int) from submissions s
                         join assessments a using (assessment_id) group by all having avg((s.score <= 1)::int) > ?
                         order by all""", [cfg.quality["completion_share"]]).fetchall()
    add("scores are out of 100", bool(odd), "; ".join(
        f"{c} {i} due day {d}: {s:.0%} scored 0 or 1, so scores are ignored" for c, i, d, s in odd) or "all of them",
        "warn")
    bulk = con.execute("""
        select intake, withdrew_day, n, n / sum(n) over (partition by intake) as share
        from (select intake, withdrew_day, count(*) n from learners where withdrew_day >= 0 group by all)
        qualify share > ? order by share desc""", [cfg.quality["bulk_day_share"]]).fetchall()
    text = "; ".join(f"{i} day {d}: {n:,} learners ({s:.0%} of its withdrawals)" for i, d, n, s in bulk)
    add("withdrawals are spread over time", bool(bulk), text or "no single-day spikes", "warn")
    return checks


def build(cfg: Config) -> tuple[duckdb.DuckDBPyConnection, list[Check]]:
    con = duckdb.connect()
    for name, kind in TABLES.items():
        file = cfg.path("data") / f"{name}.{kind}"
        if not file.exists():
            raise DataError(f"missing input file: {file}")
        con.execute(f"create table {name} as from '{file.as_posix()}'")
    checks = run_checks(con, cfg)
    for c in checks:
        log.log({"pass": logging.INFO, "warn": logging.WARNING, "fail": logging.ERROR}[c.status],
                "check %s: %s (%s)", c.name, c.status, c.detail)
    failed = [c.name for c in checks if c.status == "fail"]
    if failed:
        raise DataError("data checks failed: " + ", ".join(failed))
    settings = {"$horizon": str(int(cfg.warning["horizon_days"])),
                "$completion_share": str(float(cfg.quality["completion_share"])),
                "$real_deadline_share": str(float(cfg.quality["real_deadline_share"]))}
    for file in sorted(SQL.glob("*.sql")):
        sql = file.read_text(encoding="utf-8")
        for name, value in settings.items():
            sql = sql.replace(name, value)
        con.execute(sql)
    ignored, total = _one(con, """select count(*) filter (d.assessment_id is null), count(*) from assessments a
                                  left join real_deadlines d using (assessment_id) where a.kind <> 'Exam'""")
    checks.append(Check("due days are real deadlines", "warn" if ignored else "pass",
                        f"{ignored} of {total} pieces have a due day almost nobody follows, so they are left out"))
    log.log(logging.WARNING if ignored else logging.INFO, "check %s: %s (%s)", *checks[-1].as_dict().values())
    return con, checks
