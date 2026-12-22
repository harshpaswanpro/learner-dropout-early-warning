# Data

Real, anonymised data from the **Open University Learning Analytics dataset** (OULAD), shared under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

> Kuzilek, J., Hlosta, M., & Zdrahal, Z. (2015). Open University Learning Analytics dataset. UCI Machine Learning
> Repository. https://doi.org/10.24432/C5KK69

| File | What it is |
|---|---|
| `learners.parquet` | 32,593 enrolments: registration day, withdrawal day, final result |
| `weekly_activity.parquet` | Clicks and active days per learner per course week |
| `submissions.parquet` | 173,912 pieces of coursework: day handed in, score |
| `assessments.csv` | What was due, and when |
| `courses.csv` | Length of each course |

**What I changed:** I renamed columns and added up 10.7 million rows of activity per learner per week, so the
repository stays small. To rebuild the files, download the original data and run:

```bash
python scripts/build_extract.py path/to/the/unzipped/csv/files
```

Days count from the start of the course. Gender, region, age band, disability and deprivation band are used only to
check that the model treats groups fairly.
