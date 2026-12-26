# Learner Dropout Early Warning

> **Which learners are about to quit?** A model helps when there is time for few calls. With more callers a simple rule is as good.

Finds online learners who are about to quit, while there is still time to call them. It builds a weekly call list with
the reasons for each name, tests itself on a course intake it has never seen, and gives an AI agent safe tools to
investigate the data.

**Real data:** 32,593 enrolments and 10.7 million activity records from the
[Open University](https://doi.org/10.24432/C5KK69).

### [▶ Make the calls](https://harshpaswanpro.github.io/learner-dropout-early-warning/) · [Open the full hall](https://harshpaswanpro.github.io/learner-dropout-early-warning/tool/)

[![A dark lecture hall with 240 small lamps](assets/hall3d.jpg)](https://harshpaswanpro.github.io/learner-dropout-early-warning/)

Each lamp is a real learner. Two of them, one phone call: who is about to leave? The numbers come from the full tool behind it:

[![The interactive page: lamps dim and go out in a lecture hall as learners leave](assets/hall.gif)](https://harshpaswanpro.github.io/learner-dropout-early-warning/tool/)

The full tool is one file, [`docs/tool/index.html`](docs/tool/index.html), so it also works offline.

- **Every lamp is a real learner.** It dims as they study less, and goes out when they quit.
- **You get 12 calls every four weeks.** Try to reach the people who are about to leave, then compare yourself with the
  model, a simple rule and luck.
- **Move the slider** to see how many learners a bigger calling team would reach.

## What it found

1. **When there is little time to call, the model helps.** Calling 2 of every 100 learners each week, it reaches 24% of
   the people who leave, within the four weeks before they go. A simple spreadsheet rule reaches 18% and random calls 7%.
2. **With more callers, the spreadsheet rule is nearly as good.** At 10 calls per 100 learners it is 69% for both. A team
   that size does not need the model.
3. **Missed coursework is the clearest warning sign.** 6.3% of learners who missed their latest piece leave within 28
   days, against 1.7% of those who have handed in everything.
4. **Course CCC loses a third of its people before the first piece of coursework.** In the newest intake, 91 of every 100
   enrolled learners were there on day 1, but only 57 handed in the first piece. I would call before that deadline, not
   after it.
5. **Course GGG got worse.** Among learners still there after week 2, 99.1% reached week 12 in 2013 and 93.3% in 2014.

![Leavers reached by calling capacity](results/leavers_reached.png)
![Warning signs](results/warning_signs.png)

## Traps in this data

| Trap | What goes wrong | What I did |
|---|---|---|
| 30 quizzes have a "due day" that almost nobody follows | The whole class looks like it missed work | Leave out any piece that under 10% handed in by its due day |
| In one intake, 41% scored 0 or 1 on the first piece, but 62% of them passed the course | A "handed in" mark looks like a failing score | Ignore scores on pieces marked that way |
| 723 learners left on the same day (day 12 of the 2014 autumn intake) | Looks like a crisis, but is probably an administrative clean-up | Start predicting in week 3, and compare intakes only after week 2 |
| Late joiners have no record of earlier work | They look like they missed it | Count only work due after they joined |

I found the first one by playing the page: 238 of 240 lamps lit up under "missed latest work".

## How it works

```mermaid
flowchart LR
    A[Learner data] --> B[Data checks]
    B -->|a hard rule fails| X[Stop, exit code 1]
    B -->|pass or warn| C[SQL: one row per learner per week]
    C --> D[Risk model and simple rule]
    D --> E[Test on the newest intake]
    D --> F[Weekly call list with reasons]
    E --> G[Page and Excel report]
    F --> G
    F --> H[Read-only tools for an AI agent]
```

| Part | File |
|---|---|
| Settings: horizon, call limits, data rules | [`config.yml`](config.yml) |
| SQL: features, funnel, retention, warning signs | [`src/dropwatch/sql`](src/dropwatch/sql) |
| Data checks | [`pipeline.py`](src/dropwatch/pipeline.py) |
| Logistic regression, simple rule, calling limits | [`model.py`](src/dropwatch/model.py) |
| Test on the newest intake, fairness check | [`backtest.py`](src/dropwatch/backtest.py) |
| Reasons for each call | [`calls.py`](src/dropwatch/calls.py), [example list](results/call_list.csv) |
| AI agent tools | [`agent_server.py`](src/dropwatch/agent_server.py) |
| Excel report and mentor planner | [`workbook.py`](src/dropwatch/workbook.py), [open the file](results/dropout_report.xlsx) |
| Interactive page | [`site.py`](src/dropwatch/site.py), [`hall_template.html`](src/dropwatch/hall_template.html) |

## How it was tested

The model learned from three older intakes and was then replayed week by week on the newest one (October 2014), as if it
were live. A learner can be called again only after four weeks. All methods get the same number of calls.

| Learners called each week | Model | Spreadsheet rule | Random | Model minus rule (95% range) |
|---|---|---|---|---|
| 1% | 14% | 9% | 4% | +5 points (3 to 8) |
| 2% | 24% | 18% | 7% | +7 points (4 to 9) |
| 3% | 31% | 29% | 11% | +2 points (-1 to 4) |
| 5% | 47% | 43% | 18% | +3 points (1 to 5) |
| 10% | 69% | 69% | 36% | +1 point (-1 to 3) |

**Fairness:** gender, age, region, disability and deprivation are never inputs. At 2%, the model reached 26% of women who
left and 23% of men, 36% of disabled learners and 22% of others, 25% of under-35s and 21% of those aged 35 to 55. The
age gap is worth watching in real use.

## Let an AI agent investigate

`dropwatch-agent` is a small [Model Context Protocol](https://modelcontextprotocol.io) server. An AI app that supports
MCP can use it to answer questions such as "which course loses most people before the first coursework, and who should we
call there?"

| Tool | What it does |
|---|---|
| `describe_data` | Lists the tables and what they mean |
| `run_sql` | Runs one read-only query |
| `call_list` | Who to call in a given week, and why |
| `explain_learner` | One learner's recent weeks and warning signs |
| `funnel` | Where a course loses people |

It cannot change anything: the database is read-only, file and network access are off, only one `SELECT` runs per call,
long queries are stopped, and personal attributes are not in the database. The tests try ten ways around this.

```json
{"mcpServers": {"dropwatch": {"command": "dropwatch-agent", "args": ["--config", "/full/path/to/config.yml"]}}}
```

## Run it

Needs Python 3.11 or newer. The data is included.

```bash
pip install -e ".[dev]"
dropwatch run                           # writes results/ and docs/tool/index.html, about 10 seconds
dropwatch calls --week 12 --course CCC  # one week's call list
dropwatch-agent                         # tools for an AI agent (run `dropwatch run` first)
pytest                                  # 37 tests
```

The included GitHub Actions workflow runs the linter, the tests and the full pipeline on every push. To put the page
online, turn on GitHub Pages for the `docs` folder (Settings, Pages, branch `main`, folder `/docs`).

## Limits

- **A call in time is not a learner saved.** The data has no calls in it, so it cannot show how many would have stayed.
  A real launch should call a random half of the list and compare.
- In the 240-lamp hall on the page, the simple rule beats the model 8 to 6. One small room is mostly luck, and I kept the
  first random draw.
- I found two of the data traps after seeing early test results. Fixing them changed the 2% result by about one point.
- These are university distance learners from 2013 and 2014. Another course needs its own data and a new test.
- I tested the agent server with scripted messages, not yet inside an AI app. I have not built the Docker image.

## Credit

Data by Kuzilek, Hlosta and Zdrahal, CC BY 4.0: see [`data/README.md`](data/README.md). Code under the MIT licence.

**[See all my projects](https://harshpaswanpro.github.io/)** in one room.

## The 3D place

The entrance page is written with three.js. Its code is in `web/`. Build it with `npm install && npm run build`.
