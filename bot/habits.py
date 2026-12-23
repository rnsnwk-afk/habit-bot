"""Расписания, серии и проценты. Здесь нет ни Telegram, ни базы.

Расписание хранится строкой: «1111100» — дни недели с понедельника, «w3» — три раза в неделю в любые дни.
"""
from __future__ import annotations

import re
from collections.abc import Collection
from datetime import date, timedelta

from bot.words import count

DAILY, WORKDAYS, WEEKENDS = "1111111", "1111100", "0000011"
SHORT_DAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
MILESTONES = (3, 7, 14, 21, 30, 50, 75, 100, 150, 200, 250, 300, 365, 500, 1000)
EMOJI = (
    ("💧", "вод[аыу]|пить|стакан"), ("🏃", "бег|пробеж|кросс"), ("💪", "зарядк|спорт|трениров|зал|отжим|пресс|планк|присед"),
    ("📖", "чита|чтен|книг|страниц"), ("🧘", "медит|йог|растяж|дыхан"), ("😴", "спать|сон|лечь|подъем|вста"),
    ("🚭", "кур|сигар|вейп"), ("🍬", "сахар|сладк"), ("💊", "витамин|таблет|лекарств"), ("☕️", "кофе"), ("💻", "код|програм"),
    ("🎸", "гитар|музык|пиани|вокал"), ("🧹", "убор|посуд|пыль"), ("🪥", "зуб"), ("✍️", "дневник|писать|записа|план"),
    ("🚶", "шаг|прогул|ходить|пешком"), ("🥗", "завтрак|овощ|салат|фрукт|питан|еда"), ("📵", "телефон|соцсет|экран|инстаграм|тикток"),
    ("🇬🇧", "английск"), ("🗣", "язык|слов"), ("💰", "деньг|расход|копи"), ("🎨", "рисов"), ("🐕", "собак"), ("📞", "звон"), ("🍺", "алкогол|пив"),
)


def emoji_for(name: str) -> str:
    low = name.lower().replace("ё", "е")
    return next((e for e, words in EMOJI if re.search(rf"\b(?:{words})", low)), "⭐️")


def is_due(plan: str, day: date) -> bool:
    return plan[0] == "w" or plan[day.weekday()] == "1"


def week_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def describe(plan: str) -> str:
    if plan[0] == "w":
        return f"{count(int(plan[1:]), 'раз', 'раза', 'раз')} в неделю"
    known = {DAILY: "каждый день", WORKDAYS: "по будням", WEEKENDS: "по выходным"}
    return known.get(plan) or ", ".join(name for name, on in zip(SHORT_DAYS, plan, strict=True) if on == "1")


def streak(plan: str, done: Collection[date], today: date) -> tuple[int, int]:
    """Текущая и лучшая серия. Сегодняшний день серию не рвёт: он ещё не кончился.

    Для «трёх раз в неделю» серия считается неделями, для остальных — отмеченными днями без пропуска по расписанию.
    """
    if not done:
        return 0, 0
    current = best = 0
    if plan[0] == "w":
        goal, week = int(plan[1:]), week_of(min(done))
        while week <= today:
            if sum(week <= d < week + timedelta(days=7) for d in done) >= goal:
                current += 1
            elif week != week_of(today):
                current = 0
            best = max(best, current)
            week += timedelta(days=7)
        return current, best
    day = min(done)
    while day <= today:
        if day in done:
            current += 1
        elif is_due(plan, day) and day != today:
            current = 0
        best = max(best, current)
        day += timedelta(days=1)
    return current, best


def streak_words(plan: str, n: int) -> str:
    return count(n, "неделя", "недели", "недель") if plan[0] == "w" else count(n, "день", "дня", "дней")


def progress(plan: str, done: Collection[date], since: date, today: date, days: int = 30) -> tuple[int, int]:
    """Сколько сделано и сколько было запланировано за последние days дней. Незакрытый сегодняшний день не в счёт."""
    start = max(since, today - timedelta(days=days - 1))
    if done:
        start = max(min(start, min(done)), today - timedelta(days=days - 1))
    span = [start + timedelta(days=i) for i in range((today - start).days + 1)]
    made = sum(d in done for d in span)
    if plan[0] == "w":
        wanted = round(int(plan[1:]) * len(span) / 7) if len(span) >= 7 else made
        return min(made, max(wanted, 0)) if wanted else made, wanted
    wanted = sum(is_due(plan, d) and (d != today or d in done) for d in span)
    return sum(d in done and is_due(plan, d) for d in span), wanted


def percent(made: int, wanted: int) -> int | None:
    return round(100 * made / wanted) if wanted else None
