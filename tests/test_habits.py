import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from bot.habits import DAILY, WORKDAYS, describe, emoji_for, progress, streak

TODAY = date(2026, 12, 23)  # среда


def ago(*days):
    return {TODAY - timedelta(days=d) for d in days}


class Streaks(unittest.TestCase):
    def test_daily(self):
        self.assertEqual(streak(DAILY, set(), TODAY), (0, 0))
        self.assertEqual(streak(DAILY, ago(0, 1, 2), TODAY), (3, 3))
        self.assertEqual(streak(DAILY, ago(1, 2, 3), TODAY), (3, 3), "сегодня ещё не кончилось")
        self.assertEqual(streak(DAILY, ago(2, 3, 4, 5), TODAY), (0, 4), "вчера пропущено")
        self.assertEqual(streak(DAILY, ago(0, 1, 3, 4, 5, 6), TODAY), (2, 4))

    def test_weekend_does_not_break_workdays(self):
        done = ago(0, 1, 2, 5, 6, 7)  # ср, вт, пн, затем пт, чт, ср прошлой недели
        self.assertEqual(streak(WORKDAYS, done, TODAY), (6, 6))
        self.assertEqual(streak(WORKDAYS, done - ago(5), TODAY)[0], 3)

    def test_weekly(self):
        done = ago(0, 7, 8, 9, 14, 15, 16)  # на этой неделе одна отметка, на двух прошлых по три
        self.assertEqual(streak("w3", done, TODAY), (2, 2), "текущая неделя ещё идёт")
        self.assertEqual(streak("w3", done | ago(1, 2), TODAY), (3, 3))
        self.assertEqual(streak("w3", ago(14, 15, 16), TODAY), (0, 1))

    def test_progress(self):
        since = TODAY - timedelta(days=9)
        self.assertEqual(progress(DAILY, ago(1, 2, 3), since, TODAY), (3, 9), "сегодняшний день без отметки не считается пропуском")
        self.assertEqual(progress(DAILY, ago(0, 1, 2, 3), since, TODAY), (4, 10))
        self.assertEqual(progress(DAILY, set(), TODAY, TODAY), (0, 0))
        self.assertEqual(progress("w3", ago(0, 1, 2, 7, 8), TODAY - timedelta(days=13), TODAY), (5, 6))

    def test_words(self):
        self.assertEqual([describe(p) for p in (DAILY, WORKDAYS, "1010100", "w3", "w5")], ["каждый день", "по будням", "пн, ср, пт", "3 раза в неделю", "5 раз в неделю"])
        self.assertEqual([emoji_for(x) for x in ("Читать 20 минут", "Не курить", "Стакан воды утром", "Что-то своё", "Скурпулёзность")], ["📖", "🚭", "💧", "⭐️", "⭐️"])


if __name__ == "__main__":
    unittest.main()
