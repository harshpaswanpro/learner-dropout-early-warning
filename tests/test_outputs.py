"""The page and the Excel file must show the same numbers as the pipeline."""

import json

import pytest
from openpyxl import load_workbook

from dropwatch.calls import call_list
from dropwatch.site import write_site
from dropwatch.workbook import write_workbook


@pytest.fixture(scope="module")
def page(real, bt, tmp_path_factory):
    cfg, con, _ = real
    file = tmp_path_factory.mktemp("site") / "index.html"
    write_site(con, cfg, bt, file)
    html = file.read_text(encoding="utf-8")
    line = next(x for x in html.splitlines() if x.startswith("const D = "))
    return html, json.loads(line.removeprefix("const D = ").removesuffix(";"))


def test_the_game_scores_are_the_ones_the_page_works_out(page, real):
    """Repeats the page's own scoring rule in Python and compares it with the stored results."""
    _, d = page
    last = (d["rounds"][-1] * 7 - 1) + d["horizon"]
    leavers = [i for i, x in enumerate(d["learners"]) if x[1] is not None and d["rounds"][0] * 7 - 1 < x[1] <= last]
    assert len(leavers) == d["leavers"]
    for name in ("model", "rule"):
        days = {}
        for week, seats in zip(d["rounds"], d["picks"][name], strict=True):
            assert len(set(seats)) == d["calls"]
            for s in seats:
                assert d["learners"][s][2][d["rounds"].index(week)] is not None  # still on the course
                days.setdefault(s, []).append(week * 7 - 1)
        hit = sum(any(0 < d["learners"][i][1] - x <= d["horizon"] for x in days.get(i, [])) for i in leavers)
        assert hit == d["reach"][name]


def test_lamps_match_the_learners(page, real):
    _, d = page
    assert len(d["learners"]) == real[0].site["learners"]
    for light, left, facts in d["learners"]:
        assert len(light) == d["rounds"][-1] + d["horizon"] // 7
        for week, f in zip(d["rounds"], facts, strict=True):
            on_course = left is None or left > week * 7 - 1
            assert (f is not None) == on_course == (light[week - 1] != "-")


def test_page_works_offline(page):
    html, _ = page
    assert "<script src" not in html and "<link" not in html.replace('<link rel="canonical"', "")
    assert html.count("</script>") == 1 and "/*DATA*/" not in html


def test_workbook(real, bt, tmp_path):
    _, con, checks = real
    calls = call_list(bt["test"], 12, 0.02)
    funnel = con.execute("from funnel").df()
    write_workbook(calls, bt["policy"], funnel, checks, tmp_path / "r.xlsx")
    wb = load_workbook(tmp_path / "r.xlsx")
    assert wb.sheetnames == ["Calls this week", "Capacity planner", "Funnel", "Data checks"]
    assert wb["Calls this week"].cell(5, 2).value == calls["learner_id"].iloc[0]
    assert wb["Capacity planner"]["B12"].value.startswith("=IF(")
    assert wb["Funnel"].max_row == 4 + len(funnel)
