"""Let an AI agent investigate the data: a small Model Context Protocol (MCP) server over standard input and output.

The agent gets five tools. It can only read: the database opens read-only, file and network access are switched off,
one SELECT is allowed per call, long queries are stopped, and personal attributes are not in the database at all.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path

import duckdb

from . import __version__
from .calls import call_list, reasons
from .config import load_config
from .store import TABLES

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_ROWS, MAX_SECONDS = 200, 10


def _schema(**props) -> dict:
    return {"type": "object", "properties": {k: v[0] for k, v in props.items()},
            "required": [k for k, v in props.items() if v[1]], "additionalProperties": False}


TEXT, NUMBER = {"type": "string"}, {"type": "integer"}
TOOLS = [
    {"name": "describe_data", "description": "List the tables, what each means, and their columns. Call this first.",
     "inputSchema": _schema()},
    {"name": "run_sql", "description": f"Run one read-only SELECT (DuckDB SQL). Returns at most {MAX_ROWS} rows.",
     "inputSchema": _schema(query=(TEXT, True))},
    {"name": "call_list", "description": "Learners to call at the end of a week, highest risk first, with the reasons.",
     "inputSchema": _schema(week=(NUMBER, True), course=(TEXT, False))},
    {"name": "explain_learner", "description": "One learner's recent weeks, risk and warning signs.",
     "inputSchema": _schema(course=(TEXT, True), learner_id=(NUMBER, True), week=(NUMBER, True))},
    {"name": "funnel", "description": "Where a course loses learners, for every intake.",
     "inputSchema": _schema(course=(TEXT, True))},
]


class ToolError(ValueError):
    """A problem the agent can fix by changing its request."""


class Tools:
    def __init__(self, database: Path, share: float):
        if not database.exists():
            raise FileNotFoundError(f"{database} not found: run `dropwatch run` first")
        self.con = duckdb.connect(str(database), read_only=True,
                                  config={"enable_external_access": "false", "lock_configuration": "true"})
        self.share = share

    def describe_data(self) -> dict:
        columns = self.con.execute("""select table_name, column_name, data_type from information_schema.columns
                                      order by table_name, ordinal_position""").fetchall()
        return {t: {"about": about, "columns": {c: d for n, c, d in columns if n == t}} for t, about in TABLES.items()}

    def run_sql(self, query: str) -> dict:
        try:
            statements = self.con.extract_statements(query)
        except duckdb.Error as error:
            raise ToolError(f"SQL error: {error}") from error
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise ToolError("only one SELECT statement is allowed per call")
        timer = threading.Timer(MAX_SECONDS, self.con.interrupt)
        timer.start()
        try:
            cursor = self.con.execute(query)
            names = [d[0] for d in cursor.description]
            rows = cursor.fetchmany(MAX_ROWS + 1)
        except duckdb.InterruptException as error:
            raise ToolError(f"stopped after {MAX_SECONDS} seconds: make the query smaller") from error
        except duckdb.Error as error:
            raise ToolError(f"SQL error: {error}") from error
        finally:
            timer.cancel()
        return {"columns": names, "rows": rows[:MAX_ROWS], "cut_off": len(rows) > MAX_ROWS}

    def _week(self, week: int, course: str | None):
        return self.con.execute("select * from learner_weeks where week = ? and (? is null or course = ?)",
                                [week, course, course]).df()

    def call_list(self, week: int, course: str | None = None) -> list[dict]:
        try:
            found = call_list(self._week(week, course), week, self.share, course)
        except ValueError as error:
            raise ToolError(str(error)) from error
        return json.loads(found.to_json(orient="records"))

    def explain_learner(self, course: str, learner_id: int, week: int) -> dict:
        d = self.con.execute("""select * from learner_weeks where course = ? and learner_id = ? and week <= ?
                                order by week""", [course, learner_id, week]).df()
        if d.empty or d["week"].iloc[-1] != week:
            raise ToolError("this learner was not on the course that week")
        now = d.iloc[-1]
        keep = ["week", "risk", "clicks", "days_since_seen", "coursework_missed", "coursework_due"]
        return {"why": reasons(now), "risk_next_28_days": round(float(now["risk"]), 4),
                "recent_weeks": json.loads(d[keep].tail(6).round(4).to_json(orient="records"))}

    def funnel(self, course: str) -> dict:
        found = self.run_sql("select * from funnel")
        rows = [r for r in found["rows"] if r[0] == course]
        if not rows:
            raise ToolError(f"unknown course {course!r}; use one of {sorted({r[0] for r in found['rows']})}")
        return {"columns": found["columns"], "rows": rows}


def handle(tools: Tools, message: dict) -> dict | None:
    """Answer one JSON-RPC message. Notifications get no answer."""
    if "id" not in message:
        return None
    reply = {"jsonrpc": "2.0", "id": message["id"]}
    method, params = message.get("method"), message.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        return reply | {"result": {
            "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {}},
            "serverInfo": {"name": "dropwatch", "version": __version__},
            "instructions": "Call describe_data first. Check a number with run_sql before you state it, "
                            "and give the query. A high risk is a reason to offer help, never a decision."}}
    if method == "ping":
        return reply | {"result": {}}
    if method == "tools/list":
        return reply | {"result": {"tools": TOOLS}}
    if method == "tools/call":
        spec = next((t for t in TOOLS if t["name"] == params.get("name")), None)
        if spec is None:
            return reply | {"error": {"code": -32602, "message": f"unknown tool: {params.get('name')}"}}
        try:
            args = _arguments(spec["inputSchema"], params.get("arguments") or {})
            text, bad = json.dumps(getattr(tools, spec["name"])(**args), default=str), False
        except ToolError as error:
            text, bad = str(error), True
        return reply | {"result": {"content": [{"type": "text", "text": text}], "isError": bad}}
    return reply | {"error": {"code": -32601, "message": f"unknown method: {method}"}}


def _arguments(schema: dict, args: dict) -> dict:
    kinds = {"string": str, "integer": int}
    for name in schema["required"]:
        if name not in args:
            raise ToolError(f"missing argument: {name}")
    for name, value in args.items():
        if name not in schema["properties"]:
            raise ToolError(f"unknown argument: {name}")
        kind = schema["properties"][name]["type"]
        if not isinstance(value, kinds[kind]) or isinstance(value, bool):
            raise ToolError(f"{name} must be a{'n' if kind[0] == 'i' else ''} {kind}")
    return args


def serve(tools: Tools, source, sink) -> None:
    for line in source:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
            if not isinstance(message, dict):
                raise ValueError("not an object")
        except ValueError:
            answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not valid JSON-RPC"}}
        else:
            answer = handle(tools, message)
        if answer is not None:
            sink.write(json.dumps(answer) + "\n")
            sink.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dropwatch-agent", description="Read-only data tools for an AI agent (MCP)")
    parser.add_argument("--config", default="config.yml")
    cfg = load_config(parser.parse_args(argv).config)
    try:
        tools = Tools(cfg.path("database"), cfg.warning["weekly_call_share"])
    except FileNotFoundError as error:
        print(error, file=sys.stderr)
        return 1
    serve(tools, sys.stdin, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
