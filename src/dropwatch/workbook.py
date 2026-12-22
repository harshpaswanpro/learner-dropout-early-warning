"""Excel report: this week's calls, a capacity planner and the funnel, with live formulas."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .pipeline import Check

HEAD, INPUT = PatternFill("solid", fgColor="1F3A5F"), PatternFill("solid", fgColor="FFF2CC")


def _sheet(wb: Workbook, name: str, title: str, note: str, head: list[str], widths: list[int]):
    ws = wb.create_sheet(name)
    ws["A1"], ws["A2"] = title, note
    ws["A1"].font, ws["A2"].font = Font(bold=True, size=14), Font(italic=True, color="666666")
    for i, text in enumerate(head, 1):
        c = ws.cell(4, i, text)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    return ws


def write_workbook(calls: pd.DataFrame, policy: pd.DataFrame, funnel: pd.DataFrame, checks: list[Check],
                   path: Path) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    ws = _sheet(wb, "Calls this week", f"Who to call after week {calls['week'].iloc[0]}",
                "Highest risk first in each course. A high risk is a reason to offer help, not a decision.",
                ["Course", "Learner", "Risk, next 28 days", "Why", "Called? (y)", "What they said"],
                [9, 11, 12, 70, 11, 40])
    for i, r in enumerate(calls.itertuples(), 5):
        for j, v in enumerate((r.course, r.learner_id, r.risk_next_28_days, r.why), 1):
            ws.cell(i, j, v)
        ws.cell(i, 3).number_format = "0.0%"
        ws.cell(i, 5).fill = INPUT
        ws.cell(i, 6).fill = INPUT
    end = 4 + len(calls)
    ws["D3"], ws["E3"] = "Calls done so far", f'=COUNTIF(E5:E{end},"y")/COUNTA(B5:B{end})'
    ws["E3"].number_format = "0%"
    ws.freeze_panes, ws.auto_filter.ref = "A5", f"A4:F{end}"

    p = policy.pivot(index="weekly_call_share", columns="method", values="share_reached").reset_index()
    ws = _sheet(wb, "Capacity planner", "How many mentors does this need?",
                "Yellow cells are yours to change. The table on the right is the backtest on the newest intake.",
                ["Input", "Value", "", "Share called weekly", "Model", "Spreadsheet rule", "Random"],
                [44, 14, 4, 14, 12, 14, 12])
    for i, r in enumerate(p.itertuples(), 5):
        for j, v in enumerate((r.weekly_call_share, r.model, r.rule, r.random), 4):
            ws.cell(i, j, v).number_format = "0%" if j == 4 else "0.0%"
    last = 4 + len(p)
    rows = [("Active learners", 1000, "#,##0"), ("Learners expected to leave this term", 200, "#,##0"),
            ("Calls one mentor makes in a week", 20, "0"), ("Mentors", 1, "0"),
            ("Calls possible in a week", "=B7*B8", "0"), ("Share of learners called weekly", "=B9/B5", "0.0%"),
            ("Row of the backtest used (rounded down)", f"=IFERROR(MATCH(B10,D5:D{last},1),0)", "0"),
            ("Leavers called in time, model", f"=IF(B11=0,0,INDEX(E5:E{last},B11)*B6)", "0"),
            ("Leavers called in time, spreadsheet rule", f"=IF(B11=0,0,INDEX(F5:F{last},B11)*B6)", "0"),
            ("Share of calls that change someone's mind (guess)", 0.1, "0%"),
            ("Learners kept, if that guess is right", "=B12*B14", "0.0")]
    for i, (label, value, fmt) in enumerate(rows, 5):
        ws.cell(i, 1, label)
        c = ws.cell(i, 2, value)
        c.number_format = fmt
        if not isinstance(value, str):
            c.fill = INPUT

    ws = _sheet(wb, "Funnel", "Where each course loses learners", "Counts are from the data; percentages are formulas.",
                ["Course", "Intake", "Enrolled", "There on day 1", "First coursework", "Halfway", "Passed",
                 "Day 1 to first coursework", "First coursework to halfway", "Halfway to passed"], [9, 9] + [12] * 8)
    for i, r in enumerate(funnel.itertuples(index=False), 5):
        for j, v in enumerate(r, 1):
            ws.cell(i, j, v)
        for j, (a, b) in enumerate((("E", "D"), ("F", "E"), ("G", "F")), 8):
            ws.cell(i, j, f"={a}{i}/{b}{i}").number_format = "0.0%"
    ws.freeze_panes = "C5"

    ws = _sheet(wb, "Data checks", "Data checks on this run", "A fail stops the run. A warning is reported.",
                ["Check", "Status", "Detail"], [38, 10, 110])
    for i, c in enumerate(checks, 5):
        for j, v in enumerate((c.name, c.status, c.detail), 1):
            ws.cell(i, j, v)
    wb.save(path)
