"""Static charts for the README and the report."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

BLUE, AMBER, GREY, INK, SOFT = "#2a78d6", "#b26a00", "#a3a29c", "#1c1c1a", "#6b6a64"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#d5d4ce", "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": INK,
    "axes.titlelocation": "left", "axes.titleweight": "bold", "axes.titlesize": 12, "axes.titlepad": 14,
    "savefig.dpi": 150, "savefig.bbox": "tight",
})


def _save(fig, path: Path) -> None:
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def policy(df: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.4))
    for name, colour, label in (("model", BLUE, "Model"), ("rule", AMBER, "Spreadsheet rule"),
                                ("random", GREY, "Random calls")):
        d = df[df.method == name]
        ax.plot(d.weekly_call_share * 100, d.share_reached * 100, "o-", color=colour, lw=2, ms=6, label=label)
    ax.set(title="The model helps most when there is little time to call", ylim=(0, 100), xlim=(0, 16),
           xlabel="Share of each class called every week, %", ylabel="Leavers called in time, %")
    ax.legend(frameon=False, loc="upper left")
    _save(fig, path)


def signs(df: pd.DataFrame, path: Path) -> None:
    d = df.sort_values("leave_rate")
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.barh(d.sign, d.leave_rate * 100, color=BLUE, height=0.55)
    for i, v in enumerate(d.leave_rate):
        ax.text(v * 100 + 0.08, i, f"{v:.1%}", va="center", color=SOFT)
    ax.set(title="How many leave within 28 days, by what they are doing now", xlabel="% of learner-weeks")
    ax.tick_params(length=0)
    _save(fig, path)


def retention(df: pd.DataFrame, intake: str, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.4))
    d = df[df.intake == intake]
    last = d.groupby("course").tail(1).sort_values("still_enrolled")
    marked = {last.course.iloc[0]: AMBER, last.course.iloc[-1]: BLUE}
    for course, g in d.groupby("course"):
        ax.plot(g.week, g.still_enrolled * 100, color=marked.get(course, GREY), lw=2.2 if course in marked else 1.2)
        if course in marked:
            ax.text(g.week.iloc[-1] + 0.4, g.still_enrolled.iloc[-1] * 100, course, color=INK, va="center")
    ax.set(title=f"Still enrolled by week, {intake} intake (grey: other courses)", xlabel="Course week",
           ylabel="% of learners there on day 1", ylim=(0, 102))
    _save(fig, path)
