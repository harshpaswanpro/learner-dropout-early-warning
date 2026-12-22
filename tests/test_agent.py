"""The AI agent can read what it needs and nothing else."""

import io
import json

import pytest

from dropwatch.agent_server import TOOLS, Tools, handle, serve
from dropwatch.store import write_database

PERSONAL = {"gender", "region", "age_band", "imd_band", "disability"}


@pytest.fixture(scope="module")
def tools(real, bt, tmp_path_factory):
    file = tmp_path_factory.mktemp("db") / "learners.duckdb"
    write_database(real[1], bt, file)
    t = Tools(file, 0.02)
    yield t
    t.con.close()


def call(tools, name, **args):
    r = handle(tools, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    r = r["result"]
    text = r["content"][0]["text"]
    return r["isError"], text if r["isError"] else json.loads(text)


def test_a_whole_conversation(tools):
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
             {"jsonrpc": "2.0", "id": 3, "method": "nope"}]
    out = io.StringIO()
    serve(tools, io.StringIO("\n".join(map(json.dumps, lines)) + "\nnot json\n"), out)
    a = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [x["id"] for x in a] == [1, 2, 3, None]  # the notification gets no answer
    assert a[0]["result"]["protocolVersion"] == "2025-03-26"
    assert {t["name"] for t in a[1]["result"]["tools"]} == {t["name"] for t in TOOLS}
    assert a[2]["error"]["code"] == -32601 and a[3]["error"]["code"] == -32700


@pytest.mark.parametrize("query", [
    "delete from funnel", "drop table funnel", "create table x as select 1", "select 1; select 2",
    "copy funnel to 'stolen.csv'", "attach 'other.duckdb'", "set enable_external_access = true",
    "select * from read_csv('config.yml')", "select * from 'pyproject.toml'", "select from where"])
def test_it_cannot_write_or_reach_files(tools, query):
    bad, text = call(tools, "run_sql", query=query)
    assert bad, text


def test_personal_attributes_are_not_there(tools):
    bad, tables = call(tools, "describe_data")
    assert not bad
    for name, t in tables.items():
        assert t["columns"], name
        assert not PERSONAL & set(t["columns"]), name
    assert call(tools, "run_sql", query="select gender from enrolments")[0]


def test_sql_answers_and_row_limit(tools, real):
    bad, r = call(tools, "run_sql", query="select sum(enrolled) as n from funnel")
    assert not bad and r["rows"][0][0] == 32593
    bad, r = call(tools, "run_sql", query="select * from learner_weeks")
    assert len(r["rows"]) == 200 and r["cut_off"]


def test_call_list_and_explanation_agree(tools):
    _, calls = call(tools, "call_list", week=12, course="CCC")
    first = calls[0]
    bad, why = call(tools, "explain_learner", course="CCC", learner_id=first["learner_id"], week=12)
    assert not bad and why["why"] == first["why"]
    assert why["risk_next_28_days"] == first["risk_next_28_days"]


def test_wrong_requests_are_explained(tools):
    assert "missing argument" in call(tools, "call_list")[1]
    assert "unknown argument" in call(tools, "funnel", course="CCC", x=1)[1]
    assert "must be an integer" in call(tools, "call_list", week="12")[1]
    assert "unknown course" in call(tools, "funnel", course="ZZZ")[1]
    assert "no learners" in call(tools, "call_list", week=60)[1]
