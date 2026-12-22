"""Turn the raw Open University files (about 480 MB) into the small tables in data/.

    python scripts/build_extract.py <folder with the unzipped CSV files>

The only change is that 10.7 million daily activity rows become one row per learner per course week.
Gender, region, age band, disability and deprivation band are kept for the fairness check only.
"""

import sys
from pathlib import Path

import duckdb

raw = Path(sys.argv[1])
out = Path(__file__).resolve().parents[1] / "data"
con = duckdb.connect()


def csv(name: str) -> str:
    return f"read_csv('{(raw / name).as_posix()}', header=true, nullstr='?')"


def save(name: str, sql: str) -> None:
    con.execute(f"copy ({sql}) to '{(out / name).as_posix()}' (format parquet, compression zstd)")
    print(name, con.execute(f"select count(*) from '{(out / name).as_posix()}'").fetchall()[0][0], "rows")


save("learners.parquet", f"""
    select i.code_module as course, i.code_presentation as intake, i.id_student as learner_id,
           r.date_registration as registered_day, r.date_unregistration as withdrew_day, i.final_result,
           i.num_of_prev_attempts as previous_attempts, i.studied_credits as credits,
           i.gender, i.region, i.age_band, i.imd_band, i.disability
    from {csv('studentInfo.csv')} i
    join {csv('studentRegistration.csv')} r using (code_module, code_presentation, id_student)
    order by 1, 2, 3""")

# Week 1 is days 0 to 6. Week 0 collects everything done before the course opened.
save("weekly_activity.parquet", f"""
    select code_module as course, code_presentation as intake, id_student as learner_id,
           greatest(0, cast(floor(date / 7.0) as integer) + 1) as week,
           cast(sum(sum_click) as integer) as clicks, cast(count(distinct date) as utinyint) as active_days,
           cast(max(date) as smallint) as last_day
    from {csv('studentVle.csv')} group by all order by 1, 2, 3, 4""")

save("submissions.parquet", f"""
    select a.code_module as course, a.code_presentation as intake, s.id_student as learner_id,
           s.id_assessment as assessment_id, s.date_submitted as submitted_day, s.is_banked, s.score
    from {csv('studentAssessment.csv')} s join {csv('assessments.csv')} a using (id_assessment)
    order by 1, 2, 3, 4""")

for name, sql in {
    "assessments.csv": f"""select code_module as course, code_presentation as intake, id_assessment as assessment_id,
                                  assessment_type as kind, date as due_day, weight
                           from {csv('assessments.csv')} order by 1, 2, 3""",
    "courses.csv": f"""select code_module as course, code_presentation as intake,
                              module_presentation_length as length_days from {csv('courses.csv')} order by 1, 2""",
}.items():
    con.execute(f"copy ({sql}) to '{(out / name).as_posix()}' (header)")
