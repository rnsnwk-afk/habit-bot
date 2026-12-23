"""Разговоры с ботом целиком: что человек пишет и что видит."""
import unittest
from datetime import timedelta

from tests.fake import BotCase


class Habits(BotCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.anna = self.person("Аня")
        await self.anna.says("/start")

    async def add(self, name, plan="Каждый день"):
        await self.anna.says(name)
        await self.anna.taps(plan)

    async def test_first_habit(self):
        anna = self.anna
        await anna.taps("Зарядка")
        self.assertIn("Зарядка\nКак часто?", anna.last.text)
        self.assertEqual(await anna.taps("Каждый день"), "Добавил: каждый день")
        self.assertEqual(str(anna.last), "Сегодня, 23 декабря\nСделано 0 из 1\n[💪 Зарядка]\n[‹ Вчера] [Итоги]")
        await anna.taps("Зарядка")
        self.assertEqual(str(anna.last), "Сегодня, 23 декабря\nВсё сделано. Так держать! 🎉\n[✅ Зарядка]\n[‹ Вчера] [Итоги]")
        await anna.taps("Зарядка")
        self.assertIn("Сделано 0 из 1", anna.last.text)

    async def test_streak_and_milestone(self):
        anna = self.anna
        await self.add("Читать")
        toasts = []
        for _ in range(4):
            toasts.append(await anna.taps("Читать"))
            await self.forward(days=1)
            await anna.says("/today")
        self.assertEqual(toasts, [None, None, "3 дня подряд! 🔥", None])
        self.assertIn("[📖 Читать · 4 дня]", str(anna.last))

    async def test_forgotten_day(self):
        anna = self.anna
        await self.add("Читать")
        await anna.taps("Вчера")
        self.assertIn("Вчера, 22 декабря", anna.last.text)
        await anna.taps("Читать")
        await anna.taps("Сегодня")
        await anna.taps("Читать")
        self.assertIn("[✅ Читать · 2 дня]", str(anna.last))
        for _ in range(7):
            await anna.taps("‹")
        self.assertIn("Среда, 16 декабря", anna.last.text)
        self.assertNotIn("‹", str(anna.last), "дальше недели назад не уйти")

    async def test_after_midnight_belongs_to_yesterday(self):
        await self.add("Читать")
        await self.forward(hours=11)  # час ночи
        await self.anna.says("/today")
        self.assertIn("Сегодня, 23 декабря", self.anna.last.text)
        await self.forward(hours=3)
        await self.anna.says("/today")
        self.assertIn("Сегодня, 24 декабря", self.anna.last.text)

    async def test_schedules(self):
        anna = self.anna
        await self.add("Бассейн", "3 раза в неделю")
        await anna.taps("Бассейн")
        self.assertIn("[✅ Бассейн · 1 из 3]", str(anna.last))
        await anna.says("Английский")
        await anna.taps("Выбрать дни")
        self.assertIn("[✓ пн] [вт] [✓ ср] [чт]", str(anna.last))
        await anna.taps("ср")
        await anna.taps("чт")
        await anna.taps("Готово")
        self.assertNotIn("Английский", str(anna.last), "в среду его нет в расписании")
        await self.forward(days=1)
        await anna.says("/today")
        self.assertIn("Английский", str(anna.last))

    async def test_one_board_in_chat(self):
        await self.add("Читать")
        for _ in range(3):
            await self.anna.says("/today")
        self.assertEqual(sum("Сделано" in n.text for n in self.anna.notes), 1)

    async def test_evening(self):
        anna = self.anna
        await self.add("Читать")
        await self.add("Зарядка")
        await anna.taps("Читать")
        await self.forward(hours=6)
        self.assertNotIn("Осталось", anna.screen)
        await self.forward(hours=1)
        self.assertIn("Осталось 1 дело на сегодня.\n\nСегодня, 23 декабря\nСделано 1 из 2", anna.last.text)
        await anna.taps("Зарядка")
        self.assertIn("Всё сделано", anna.last.text)
        count = len(anna.notes)
        await self.forward(minutes=10)
        await self.forward(minutes=10)
        self.assertEqual(len(anna.notes), count, "напоминание приходит один раз")

    async def test_no_reminder_when_done_or_off(self):
        anna = self.anna
        await self.add("Читать")
        await anna.taps("Читать")
        await self.forward(hours=8)
        self.assertNotIn("Осталось", anna.screen)
        await anna.says("/settings")
        await anna.taps("Не напоминать")
        self.assertIn("Напоминание: выключено", anna.last.text)
        await self.forward(days=1)
        self.assertNotIn("Осталось", anna.screen)

    async def test_chosen_hour_in_the_past(self):
        anna = self.anna
        await self.add("Читать")
        await anna.says("/settings")
        await anna.taps("13:00")
        await self.forward(minutes=1)
        self.assertNotIn("Осталось", anna.screen, "13:00 сегодня уже прошло")
        await self.forward(days=1)
        self.assertIn("Осталось", anna.screen)

    async def test_edit(self):
        anna = self.anna
        await self.add("Читать")
        await anna.taps("Читать")
        await anna.says("/habits")
        await anna.taps("Читать")
        self.assertIn("📖 Читать\nКаждый день\n\nСерия: 1 день, лучшая: 1 день\nЗа 30 дней: 1 из 1 (100%)\nВсего отметок: 1", anna.last.text)
        await anna.taps("Название")
        await anna.says("бег по утрам")
        self.assertIn("🏃 Бег по утрам", anna.last.text)
        await anna.taps("Расписание")
        await anna.taps("По будням")
        self.assertIn("По будням", anna.last.text)
        await anna.taps("Удалить")
        self.assertIn("Удалить «Бег по утрам» вместе с 1 отметкой?", anna.last.text)
        await anna.taps("Оставить")
        await anna.taps("Удалить")
        await anna.taps("Удалить")
        self.assertIn("Привычек пока нет", anna.last.text)

    async def test_stats(self):
        anna = self.anna
        await self.add("Читать 20 минут")
        self.assertEqual(await anna.taps("Итоги"), "Итоги появятся после первой отметки")
        await anna.taps("Читать")
        await anna.taps("Итоги")
        self.assertEqual((anna.last.kind, anna.last.text), ("photo", "За неделю: 1 из 1"))
        self.assertTrue(anna.last.file.startswith(b"\x89PNG"))

    async def test_strangers_cannot_touch(self):
        await self.add("Секрет")
        oleg, note = self.person("Олег"), self.anna.last
        await oleg.says("/start")
        await oleg.taps("Секрет", note=note)
        self.assertEqual(await self.db.value("SELECT count(*) FROM marks"), 0)
        self.assertNotIn("Секрет", oleg.screen)

    async def test_limits_and_odd_input(self):
        anna = self.anna
        await anna.says("x" * 61)
        self.assertIn("60 знаков", anna.last.text)
        await self.add("<b>Йога</b> & сон")
        self.assertIn("<b>Йога</b> & сон", str(anna.last))
        await anna.sends("voice")
        self.assertIn("текстом", anna.last.text)
        for i in range(19):
            await self.add(f"Дело {i}")
        await anna.says("Двадцать первая")
        self.assertIn("Уже 20 привычек", anna.last.text)

    async def test_blocked(self):
        await self.add("Читать")
        await self.anna.leaves()
        calls = len(self.tg.calls)
        await self.forward(hours=8)
        self.assertEqual(len(self.tg.calls), calls)
        await self.anna.leaves(back=True)
        self.tg.blocked.add(self.anna.id)  # остановил, пока бот был выключен
        await self.forward(days=1)
        self.assertEqual(await self.db.value("SELECT blocked FROM users"), 1)

    async def test_zone(self):
        await self.anna.says("/settings")
        await self.anna.taps("Часовой пояс")
        await self.anna.says("12:01")
        self.assertIn("UTC+03:00, сейчас 12:00", self.anna.last.text)
        self.clock += timedelta(days=1)


if __name__ == "__main__":
    unittest.main()
