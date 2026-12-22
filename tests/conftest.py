from pathlib import Path

import duckdb
import pytest

from dropwatch.backtest import backtest
from dropwatch.config import Config, load_config
from dropwatch.pipeline import build

ROOT = Path(__file__).resolve().parents[1]

# One course of 70 days. Work is due on days 10 and 30, plus an exam that must be
# ignored and a quiz (104) that nobody ever hands in.
LEARNERS = """
    ('X', '2020J', 1, -20, null, 'Pass'),       -- studies every week, hands everything in
    ('X', '2020J', 2, -20, 40, 'Withdrawn'),    -- goes quiet, misses the second piece, leaves on day 40
    ('X', '2020J', 3, -20, -5, 'Withdrawn'),    -- leaves before the start
    ('X', '2020J', 4, 25, null, 'Fail')         -- joins late, on day 25
"""


@pytest.fixture(scope="session")
def real():
    cfg = load_config(ROOT / "config.yml")
    con, checks = build(cfg)
    return cfg, con, checks


@pytest.fixture(scope="session")
def bt(real):
    return backtest(real[1], real[0])


@pytest.fixture
def small(tmp_path):
    """A tiny course where every feature can be worked out by hand."""
    def make(learners: str = LEARNERS, score: int = 80) -> Config:
        con = duckdb.connect()
        con.execute(f"""create table learners as select *, 0 as previous_attempts, 60 as credits, 'F' as gender,
            'r' as region, '0-35' as age_band, '0-10%' as imd_band, 'N' as disability
            from (values {learners}) t(course, intake, learner_id, registered_day, withdrew_day, final_result)""")
        con.execute("""create table weekly_activity as select 'X' as course, '2020J' as intake, * from (
            select 1 as learner_id, w as week, 20 as clicks, 4 as active_days, w * 7 - 1 as last_day
            from range(1, 11) t(w)
            union all values (2, 1, 30, 3, 6), (2, 2, 10, 1, 9), (4, 5, 5, 1, 30))""")
        con.execute(f"""create table submissions as select * from (values
            ('X', '2020J', 1, 101, 9, 0, {score}), ('X', '2020J', 1, 102, 33, 0, 60), ('X', '2020J', 2, 101, 10, 0, 40),
            ('X', '2020J', 4, 102, 29, 0, 55))
            t(course, intake, learner_id, assessment_id, submitted_day, is_banked, score)""")
        for name in ("learners", "weekly_activity", "submissions"):
            con.execute(f"copy {name} to '{(tmp_path / (name + '.parquet')).as_posix()}'")
        (tmp_path / "assessments.csv").write_text(
            "course,intake,assessment_id,kind,due_day,weight\nX,2020J,101,TMA,10,50\nX,2020J,102,TMA,30,50\n"
            "X,2020J,103,Exam,35,100\nX,2020J,104,CMA,20,0\n", encoding="utf-8")
        (tmp_path / "courses.csv").write_text("course,intake,length_days\nX,2020J,70\n", encoding="utf-8")
        base = load_config(ROOT / "config.yml")
        return Config(tmp_path, base.paths | {"data": "."}, base.warning, base.backtest, base.quality, base.site)
    return make
