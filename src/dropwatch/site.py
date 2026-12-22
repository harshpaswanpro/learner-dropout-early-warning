"""The interactive page: a lecture hall where every lamp is a real learner. One HTML file, no server needed."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from .config import Config
from .model import reached, weekly_calls

TEMPLATE = Path(__file__).with_name("hall_template.html")
RANDOM_GAMES = 200


def page_data(con: duckdb.DuckDBPyConnection, cfg: Config, bt: dict) -> dict:
    s, w, intake = cfg.site, cfg.warning, cfg.backtest["test_intake"]
    rounds, horizon = list(s["rounds"]), w["horizon_days"]
    room = bt["test"][bt["test"]["course"] == s["course"]]
    ids = np.sort(room.loc[room["week"] == rounds[0], "learner_id"].unique())
    rng = np.random.default_rng(cfg.backtest["seed"])
    ids = rng.permutation(ids)[:s["learners"]]  # a plain random sample, in random seats
    last_week = rounds[-1] + horizon // 7

    now = room[room["learner_id"].isin(ids) & room["week"].isin(rounds)].reset_index(drop=True)
    con.register("seats", pd.DataFrame({"learner_id": ids}))
    history = con.execute("""select learner_id, week, activity_rank from features join seats using (learner_id)
                             where course = ? and intake = ? and week <= ?""",
                          [s["course"], intake, last_week]).fetchall()
    left = dict(con.execute("""select learner_id, withdrew_day from learners join seats using (learner_id)
                               where course = ? and intake = ?""", [s["course"], intake]).fetchall())
    con.unregister("seats")
    light = {i: ["-"] * last_week for i in ids}
    for learner, week, rank in history:
        light[learner][week - 1] = str(min(9, int(rank * 10)))
    facts = {(r.learner_id, r.week): [int(r.days_since_seen), int(r.coursework_due), int(r.coursework_missed),
                                      int(r.missed_latest), -1 if pd.isna(r.mean_score) else round(r.mean_score),
                                      round(r.risk * 1000)] for r in now.itertuples()}

    first_day, last_day = rounds[0] * 7 - 1, rounds[-1] * 7 - 1 + horizon
    leavers = pd.DataFrame([{"course": s["course"], "intake": intake, "learner_id": i, "withdrew_day": left[i]}
                            for i in ids if left[i] is not None and first_day < left[i] <= last_day])
    seat = {learner: n for n, learner in enumerate(ids)}

    def play(score) -> pd.DataFrame:
        return weekly_calls(now, score, 0, w["rest_weeks"], fixed=s["calls_per_round"])

    picks, reach = {}, {}
    for name, column in (("model", "risk"), ("rule", "rule")):
        calls = play(now[column].to_numpy())
        picks[name] = [[seat[i] for i in calls.loc[calls["week"] == r, "learner_id"]] for r in rounds]
        reach[name] = int(reached(calls, leavers, horizon).notna().sum())
    reach["random"] = round(float(np.mean([reached(play(rng.random(len(now))), leavers, horizon).notna().sum()
                                           for _ in range(RANDOM_GAMES)])), 1)
    policy = bt["policy"].pivot(index="weekly_call_share", columns="method", values="share_reached")
    funnel = con.execute("select * from funnel where intake = ? order by course", [intake]).fetchall()
    return {
        "course": s["course"], "intake": intake, "rounds": rounds, "calls": s["calls_per_round"], "horizon": horizon,
        "rest": w["rest_weeks"], "leavers": len(leavers), "picks": picks, "reach": reach,
        # activity by week (0 quiet to 9 busy, - gone), day they left, facts at the start of each round
        "learners": [["".join(light[i]), int(left[i]) if left[i] is not None else None,
                      [facts.get((i, r)) for r in rounds]] for i in ids],
        "policy": [[float(k), *(round(float(r[m]), 4) for m in ("model", "rule", "random"))]
                   for k, r in policy.iterrows()],
        "tested": int(len(bt["leavers"])),
        "funnel": [[r[0], *map(int, r[2:])] for r in funnel],
    }


def write_site(con: duckdb.DuckDBPyConnection, cfg: Config, bt: dict, path: Path) -> None:
    text = json.dumps(page_data(con, cfg, bt), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/null", text), encoding="utf-8")
