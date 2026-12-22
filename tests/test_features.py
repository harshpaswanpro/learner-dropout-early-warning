"""Features checked by hand on a tiny course, and against the future leaking in."""

import pytest

from dropwatch.config import ConfigError, load_config
from dropwatch.pipeline import DataError, build


def week(con, learner, number):
    d = con.execute("select * from features where learner_id = ? and week = ?", [learner, number]).df()
    return None if d.empty else d.iloc[0]


def test_only_people_on_the_course_get_a_row(small):
    con, _ = build(small())
    weeks = dict(con.execute("select learner_id, list(week order by week) from features group by 1").fetchall())
    assert weeks[1] == list(range(1, 11))
    assert weeks[2] == [1, 2, 3, 4, 5]  # left on day 40, before week 6 ended on day 41
    assert 3 not in weeks  # never started
    assert weeks[4] == [4, 5, 6, 7, 8, 9, 10]  # joined on day 25, week 4 ends on day 27


def test_leaves_soon_looks_exactly_28_days_ahead(small):
    con, _ = build(small())
    soon = dict(con.execute("select week, leaves_soon from features where learner_id = 2").fetchall())
    assert soon == {1: False, 2: True, 3: True, 4: True, 5: True}  # week 1 ends on day 6, 34 days before


def test_coursework_and_quiet_days(small):
    con, _ = build(small())
    r = week(con, 2, 5)  # day 34: second piece was due on day 30, last seen on day 9
    assert (r.coursework_due, r.coursework_missed, r.missed_latest, r.days_since_seen) == (2, 1, 1, 25)
    assert r.mean_score == 40 and r.score_below_60 == 20
    r = week(con, 1, 5)
    assert (r.coursework_due, r.coursework_missed, r.days_since_seen) == (2, 0, 0)
    assert r.late_share == 0.5  # handed in on day 33, due on day 30


def test_work_handed_in_later_is_not_known_yet(small):
    cfg = small()
    con, _ = build(cfg)
    before = week(con, 1, 4)
    assert before.coursework_due == 1  # the day-30 piece is not due on day 27
    # deleting everything after day 27 must not change what we knew on day 27
    con.execute("delete from submissions where submitted_day > 27")
    con.execute("delete from weekly_activity where week > 4")
    for table in ("submissions", "weekly_activity"):
        con.execute(f"copy {table} to '{(cfg.path('data') / (table + '.parquet')).as_posix()}'")
    after = week(build(cfg)[0], 1, 4)
    assert before.drop("withdrew_day").equals(after.drop("withdrew_day"))


def test_pass_fail_marks_are_not_read_as_scores(small):
    con, checks = build(small(score=1))
    assert next(c for c in checks if c.name == "scores are out of 100").status == "warn"
    assert week(con, 1, 4).score_below_60 == 0
    assert week(con, 1, 5).mean_score == 60  # only the piece marked out of 100


def test_due_days_nobody_follows_are_left_out(small):
    con, checks = build(small())
    check = next(c for c in checks if c.name == "due days are real deadlines")
    assert check.status == "warn" and check.detail.startswith("1 of 3")
    assert week(con, 1, 4).coursework_missed == 0  # the day-20 quiz does not count as missed


def test_late_joiners_did_not_miss_work_due_before_they_joined(small):
    con, _ = build(small())
    r = week(con, 4, 5)  # joined on day 25, so only the day-30 piece counts
    assert (r.coursework_due, r.coursework_missed) == (1, 0)


def test_bad_data_stops_the_run(small):
    with pytest.raises(DataError, match="also passed"):
        build(small("('X', '2020J', 1, -20, 40, 'Pass')"))
    with pytest.raises(DataError, match="one row per enrolment"):
        build(small("('X', '2020J', 1, -20, null, 'Pass'), ('X', '2020J', 1, -20, null, 'Pass')"))
    cfg = small()
    (cfg.path("data") / "courses.csv").unlink()
    with pytest.raises(DataError, match="missing input file"):
        build(cfg)


def test_bad_settings_are_refused(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "none.yml")
    file = tmp_path / "config.yml"
    file.write_text("paths: {}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="missing"):
        load_config(file)


def test_real_data(real):
    _, con, checks = real
    assert not [c.name for c in checks if c.status == "fail"]
    rows, unique, empty = con.execute("""select count(*), count(distinct (course, intake, learner_id, week)),
        count(*) filter (activity_rank is null or days_since_seen is null or pace_vs_before is null)
        from features""").fetchall()[0]
    assert rows == unique and empty == 0
    steps = con.execute("""select count(*) from funnel where not (enrolled >= there_on_day_1
        and there_on_day_1 >= first_coursework and first_coursework >= halfway
        and halfway >= passed)""").fetchall()[0][0]
    assert steps == 0
