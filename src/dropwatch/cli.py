"""Command line: `dropwatch run` writes everything, `dropwatch calls` prints one week's call list."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from datetime import UTC, datetime

import pandas as pd

from . import __version__, charts
from .backtest import backtest
from .calls import call_list
from .config import Config, ConfigError, load_config
from .model import FEATURES
from .pipeline import TABLES, DataError, build
from .site import write_site
from .store import write_database
from .workbook import write_workbook

log = logging.getLogger("dropwatch")


def _manifest(cfg: Config, checks) -> dict:
    """What went in, so any number can be traced to its input files."""
    files = [cfg.path("data") / f"{n}.{kind}" for n, kind in TABLES.items()]
    return {"version": __version__, "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "inputs": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
            "settings": {"warning": cfg.warning, "backtest": cfg.backtest}, "checks": [c.as_dict() for c in checks]}


def run(cfg: Config) -> None:
    con, checks = build(cfg)
    log.info("replaying the %s intake", cfg.backtest["test_intake"])
    bt = backtest(con, cfg)
    out = cfg.path("output")
    (out / "tables").mkdir(parents=True, exist_ok=True)
    tables = {n: con.execute(f"from {n}").df() for n in ("funnel", "retention", "intake_change", "warning_signs")}
    tables |= {n: bt[n] for n in ("policy", "ranking", "calibration", "fairness", "model_vs_rule")}
    tables["model_weights"] = _weights(bt["model"])
    for name, df in tables.items():
        df.to_csv(out / "tables" / f"{name}.csv", index=False, float_format="%.6g")

    calls = call_list(bt["test"], cfg.warning["report_week"], cfg.warning["weekly_call_share"])
    calls.to_csv(out / "call_list.csv", index=False)
    charts.policy(bt["policy"], out / "leavers_reached.png")
    charts.signs(tables["warning_signs"], out / "warning_signs.png")
    charts.retention(tables["retention"], cfg.backtest["test_intake"], out / "retention.png")
    write_workbook(calls, bt["policy"], tables["funnel"], checks, out / "dropout_report.xlsx")
    write_database(con, bt, cfg.path("database"))
    write_site(con, cfg, bt, cfg.path("site"))
    (out / "run_manifest.json").write_text(json.dumps(_manifest(cfg, checks), indent=2), encoding="utf-8")
    log.info("wrote %s and %s", out, cfg.path("site"))


def _weights(model) -> pd.DataFrame:
    return pd.DataFrame({"feature": FEATURES, "weight_per_standard_deviation": model.weights[1:]})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dropwatch", description="Early warning for learners about to drop out")
    parser.add_argument("command", choices=["run", "calls"])
    parser.add_argument("--config", default="config.yml")
    parser.add_argument("--week", type=int, help="course week for `calls` (default: warning.report_week)")
    parser.add_argument("--course", help="one course for `calls` (default: all)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    try:
        cfg = load_config(args.config)
        if args.command == "run":
            run(cfg)
        else:
            con, _ = build(cfg)
            found = call_list(backtest(con, cfg)["test"], args.week or cfg.warning["report_week"],
                              cfg.warning["weekly_call_share"], args.course)
            print(found[["course", "learner_id", "risk_next_28_days", "why"]].to_string(index=False))
    except (ConfigError, DataError, ValueError) as error:
        log.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
