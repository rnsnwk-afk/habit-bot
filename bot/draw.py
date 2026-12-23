"""Картинка «Итоги»: четыре недели, по строке на привычку."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from bot import habits
from bot.canvas import Canvas
from bot.clock import MONTH_NAMES

DAYS = 28
GREEN, DEEP, INK, SOFT = "#12b05a", "#0a7a3d", "#0c2616", "#6b7f73"
CELL, MISS, REST = "#1cc267", "#ffd9cf", "#edf4ef"


@dataclass
class Line:
    name: str
    plan: str
    since: date
    done: set[date]


def month_picture(lines: list[Line], today: date) -> bytes:
    margin, inner = 36, 1080 - 2 * 36
    row, top = 176, 230
    c = Canvas(1080, top + row * len(lines) + margin, GREEN)
    first = today - timedelta(days=DAYS - 1)
    c.text(margin + 8, 100, "Привычки", 62, "white", "Unbounded-Bold")
    months = MONTH_NAMES[first.month - 1] + (f" – {MONTH_NAMES[today.month - 1]}" if first.month != today.month else "")
    c.text(margin + 10, 156, months, 34, "#d6ffe6")
    parts = [habits.progress(x.plan, x.done, x.since, today, DAYS) for x in lines]
    total = habits.percent(sum(a for a, _ in parts), sum(b for _, b in parts))
    if total is not None:
        c.text(1080 - margin - 8, 100, f"{total}%", 76, "#fff36b", "Unbounded-Bold", "rs")
        c.text(1080 - margin - 10, 156, "выполнено", 34, "#d6ffe6", anchor="rs")
    c.rect(margin, top - 34, inner, row * len(lines) + 34, "white", 44)
    pad, gap = 36, 6
    step = (inner - 2 * pad + gap) / DAYS
    for i, (line, (made, wanted)) in enumerate(zip(lines, parts, strict=True)):
        y = top + i * row
        now, best = habits.streak(line.plan, line.done, today)
        right = habits.streak_words(line.plan, now) + " подряд" if now else f"лучшая серия {best}" if best else ""
        used = c.measure(right, 30, "Onest-Bold")
        c.text(margin + inner - pad, y + 42, right, 30, DEEP if now else SOFT, "Onest-Bold", "rs")
        c.text(margin + pad, y + 42, line.name, 38, INK, "Onest-Bold", limit=inner - 2 * pad - used - 30)
        share = habits.percent(made, wanted)
        c.text(margin + pad, y + 80, habits.describe(line.plan) + (f" · {share}%" if share is not None else ""), 27, SOFT)
        for n in range(DAYS):
            day = first + timedelta(days=n)
            x, size = margin + pad + n * step, step - gap
            if day in line.done:
                color = CELL
            elif day < line.since or not habits.is_due(line.plan, day) or line.plan[0] == "w":
                color = REST
            else:
                color = REST if day == today else MISS
            c.rect(x, y + 98, size, 40, color, 9)
            if day == today:
                c.rect(x - 3, y + 95, size + 6, 46, None, 11, INK, 2.5)
        if i < len(lines) - 1:
            c.rect(margin + pad, y + row - 14, inner - 2 * pad, 2, "#e5efe8")
    return c.png()
