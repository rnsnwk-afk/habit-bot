"""Трекер привычек: одно сообщение, где дела отмечаются нажатием."""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from sqlite3 import Row

from aiogram import F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, ChatMemberUpdated, InlineKeyboardMarkup, Message

from bot import draw, habits
from bot.clock import MONTHS, WEEKDAYS, zone, zone_by_clock, zone_rows, zone_title
from bot.kit import About, App, Blocked, Tap, keys, reach, show, wipe
from bot.words import count, esc, plural, short, upper_first

ABOUT = About(
    description="Помогаю держать привычки.\n\nКаждый день одно сообщение: нажали на дело, и оно отмечено. Считаю серии, рисую итоги и вечером напоминаю о том, что осталось.",
    short="Привычки в одно нажатие: серии, итоги и вечернее напоминание",
    commands={"today": "Отметить сегодня", "stats": "Итоги картинкой", "habits": "Изменить привычки", "settings": "Напоминание и часовой пояс"},
)
STEPS = [
    """
    CREATE TABLE users(
        id INTEGER PRIMARY KEY, zone TEXT, remind INTEGER DEFAULT 21, reminded TEXT, board INTEGER, blocked INTEGER NOT NULL DEFAULT 0
    );
    -- plan: расписание (см. habits.py); пусто, пока человек его не выбрал
    CREATE TABLE habits(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id), name TEXT NOT NULL, emoji TEXT NOT NULL,
        plan TEXT, since TEXT NOT NULL, gone INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX habits_of ON habits(user_id, gone);
    CREATE TABLE marks(habit_id INTEGER NOT NULL REFERENCES habits(id) ON DELETE CASCADE, day TEXT NOT NULL, PRIMARY KEY(habit_id, day)) WITHOUT ROWID;
    """
]
LIMIT = 20
BACK = 7  # на сколько дней назад можно отметить забытое
NIGHT = timedelta(hours=3)  # отметка в час ночи относится к прошедшему дню
IDEAS = ("Стакан воды утром", "Зарядка", "Читать 20 минут", "Лечь до 23:00")


class Ask(StatesGroup):
    rename = State()
    clock = State()


class User:
    def __init__(self, row: Row, app: App) -> None:
        self.id, self.zone, self.zone_name, self.remind = row["id"], zone(row["zone"]), row["zone"], row["remind"]
        self.board = row["board"]
        self.now = app.now().astimezone(self.zone)
        self.today = (self.now - NIGHT).date()


def day_title(day: date, today: date) -> str:
    near = {0: "Сегодня", 1: "Вчера"}.get((today - day).days)
    return f"{near or upper_first(WEEKDAYS[day.weekday()])}, {day.day} {MONTHS[day.month - 1]}"


def plan_keys(number: int, custom: str | None = None) -> InlineKeyboardMarkup:
    """Выбор расписания. custom — недельная сетка, если человек собирает её сам."""
    if custom:
        days = [(f"{'✓ ' if on == '1' else ''}{name}", f"day:{number}:{custom}:{i}") for i, (name, on) in enumerate(zip(habits.SHORT_DAYS, custom, strict=True))]
        return keys(days[:4], days[4:], [("Готово", f"plan:{number}:{custom}", "success"), ("‹ Назад", f"plans:{number}")])
    return keys(
        [("Каждый день", f"plan:{number}:{habits.DAILY}"), ("По будням", f"plan:{number}:{habits.WORKDAYS}")],
        [("2 раза в неделю", f"plan:{number}:w2"), ("3 раза в неделю", f"plan:{number}:w3")],
        [("Выбрать дни", f"day:{number}:1010100:"), ("Отмена", f"cancel:{number}")],
    )


def build(app: App) -> None:
    r, db = app.router, app.db
    r.message.filter(F.chat.type == "private")

    async def get_user(number: int) -> User:
        row = await db.one("SELECT * FROM users WHERE id = ?", number)
        if not row:
            await db.run("INSERT OR IGNORE INTO users(id, zone) VALUES(?, ?)", number, app.env.get("TIMEZONE") or None)
            row = await db.one("SELECT * FROM users WHERE id = ?", number)
        return User(row, app)

    async def mine(owner: int, number: str | int) -> Row | None:
        return await db.one("SELECT * FROM habits WHERE id = ? AND user_id = ? AND NOT gone", int(number), owner)

    async def all_habits(owner: int) -> list[tuple[Row, set[date]]]:
        rows = await db.all("SELECT * FROM habits WHERE user_id = ? AND NOT gone AND plan IS NOT NULL ORDER BY id", owner)
        marks: dict[int, set[date]] = {h["id"]: set() for h in rows}
        for m in await db.all("SELECT m.* FROM marks m JOIN habits h ON h.id = m.habit_id WHERE h.user_id = ? AND NOT h.gone AND h.plan IS NOT NULL", owner):
            marks[m["habit_id"]].add(date.fromisoformat(m["day"]))
        return [(h, marks[h["id"]]) for h in rows]

    # --- главный экран
    async def board(user: User, day: date, hello: str = "") -> tuple[str, InlineKeyboardMarkup]:
        items = await all_habits(user.id)
        if not items:
            return "Привычек пока нет. Напишите, что хотите делать регулярно, или выберите:", keys(*([(x, f"idea:{i}")] for i, x in enumerate(IDEAS)))
        due = [(h, done) for h, done in items if habits.is_due(h["plan"], day)]
        rows, made = [], 0
        for h, done in due:
            now, _ = habits.streak(h["plan"], done, day)
            marked = day in done
            made += marked
            label = f"{'✅' if marked else h['emoji']} {short(h['name'], 34)}"
            if h["plan"][0] == "w":
                week = sum(habits.week_of(d) == habits.week_of(day) for d in done)
                label += f" · {week} из {h['plan'][1:]}"
            elif now > 1:
                label += f" · {habits.streak_words(h['plan'], now)}"
            rows.append([(label, f"mark:{h['id']}:{day:%Y%m%d}", *(("success",) if marked else ()))])
        if not due:
            status = "По расписанию сегодня отдых." if day == user.today else "В этот день дел не было."
        elif made == len(due):
            status = "Всё сделано. Так держать! 🎉"
        else:
            status = f"Сделано {made} из {len(due)}"
        age = (user.today - day).days
        turn = [("‹ " + ("Вчера" if not age else f"{day - timedelta(days=1):%d.%m}"), f"day_at:{day - timedelta(days=1):%Y%m%d}")] if age < BACK else []
        turn += [("Сегодня ›" if age == 1 else f"{day + timedelta(days=1):%d.%m} ›", f"day_at:{day + timedelta(days=1):%Y%m%d}")] if age else [("Итоги", "stats")]
        return f"{hello}<b>{day_title(day, user.today)}</b>\n{status}", keys(*rows, turn)

    async def send_board(user: User, hello: str = "", quiet: bool = False) -> None:
        """В чате остаётся одно сообщение со списком: старое удаляется."""
        text, kb = await board(user, user.today, hello)
        sent = await reach(app.bot.send_message(user.id, text, reply_markup=kb, disable_notification=quiet))
        await wipe(app.bot, user.id, user.board)
        await db.run("UPDATE users SET board = ? WHERE id = ?", sent.message_id, user.id)

    @r.my_chat_member()
    async def stopped_or_back(event: ChatMemberUpdated) -> None:
        await db.run("UPDATE users SET blocked = ? WHERE id = ?", event.new_chat_member.status == "kicked", event.from_user.id)

    @r.message(CommandStart())
    async def start(message: Message, state: FSMContext) -> None:
        await state.clear()
        user = await get_user(message.from_user.id)
        await db.run("UPDATE users SET blocked = 0 WHERE id = ?", user.id)
        if await all_habits(user.id):
            return await send_board(user)
        text = "Привет! Напишите, что хотите делать регулярно, например «Читать 20 минут». Или начните с готового:"
        if user.zone_name:
            text += f"\n\n<i>Часовой пояс: {zone_title(user.zone_name)}, сейчас {user.now:%H:%M}. Изменить: /settings</i>"
        await message.answer(text, reply_markup=keys(*([(x, f"idea:{i}")] for i, x in enumerate(IDEAS))))

    @r.message(Command("today"))
    async def today(message: Message, state: FSMContext) -> None:
        await state.clear()
        await send_board(await get_user(message.from_user.id))

    @r.callback_query(Tap("day_at"))
    async def other_day(call: CallbackQuery, args: list[str]) -> str | None:
        user, day = await get_user(call.from_user.id), datetime.strptime(args[0], "%Y%m%d").date()
        if day > user.today or (user.today - day).days > BACK:
            await show(call, *await board(user, user.today))
            return "Показываю сегодняшний день"
        await show(call, *await board(user, day))

    @r.callback_query(Tap("mark"))
    async def mark(call: CallbackQuery, args: list[str]) -> str | None:
        user, day = await get_user(call.from_user.id), datetime.strptime(args[1], "%Y%m%d").date()
        habit = await mine(user.id, args[0])
        if not habit or not 0 <= (user.today - day).days <= BACK:
            await show(call, *await board(user, user.today))
            return "Привычка удалена" if not habit else "Этот день уже не изменить"
        added = not await db.run("DELETE FROM marks WHERE habit_id = ? AND day = ?", habit["id"], day.isoformat())
        if added:
            await db.run("INSERT OR IGNORE INTO marks VALUES(?, ?)", habit["id"], day.isoformat())
        await show(call, *await board(user, day))
        if not added:
            return None
        done = {date.fromisoformat(m["day"]) for m in await db.all("SELECT day FROM marks WHERE habit_id = ?", habit["id"])}
        now, best = habits.streak(habit["plan"], done, day)
        if now in habits.MILESTONES:
            return f"{habits.streak_words(habit['plan'], now)} подряд! 🔥" + (" Это рекорд" if now == best and now > 3 else "")
        return None

    # --- новая привычка
    async def ask_plan(event: Message | CallbackQuery, user: User, name: str) -> str | None:
        if len(await all_habits(user.id)) >= LIMIT:
            text = f"Уже {LIMIT} привычек, за бо́льшим уследить трудно. Удалите лишнюю в /habits"
            await show(event, text)
            return None
        number = await db.add("INSERT INTO habits(user_id, name, emoji, since) VALUES(?, ?, ?, ?)", user.id, name, habits.emoji_for(name), user.today.isoformat())
        await show(event, f"<b>{esc(name)}</b>\nКак часто?", plan_keys(number))
        return None

    @r.callback_query(Tap("idea"))
    async def idea(call: CallbackQuery, args: list[str]) -> str | None:
        return await ask_plan(call, await get_user(call.from_user.id), IDEAS[int(args[0])])

    @r.callback_query(Tap("plans"))
    async def plans(call: CallbackQuery, args: list[str]) -> str | None:
        habit = await mine(call.from_user.id, args[0])
        if not habit:
            return "Этой привычки уже нет"
        await show(call, f"<b>{esc(habit['name'])}</b>\nКак часто?", plan_keys(habit["id"]))

    @r.callback_query(Tap("day"))
    async def pick_day(call: CallbackQuery, args: list[str]) -> str | None:
        habit, week = await mine(call.from_user.id, args[0]), list(args[1])
        if not habit:
            return "Этой привычки уже нет"
        if args[2]:
            week[int(args[2])] = "0" if week[int(args[2])] == "1" else "1"
        if "1" not in week:
            return "Нужен хотя бы один день"
        await show(call, f"<b>{esc(habit['name'])}</b>\nОтметьте дни недели", plan_keys(habit["id"], "".join(week)))

    @r.callback_query(Tap("plan"))
    async def set_plan(call: CallbackQuery, args: list[str]) -> str | None:
        user, habit = await get_user(call.from_user.id), await mine(call.from_user.id, args[0])
        if not habit:
            return "Этой привычки уже нет"
        await db.run("UPDATE habits SET plan = ? WHERE id = ?", args[1], habit["id"])
        if habit["plan"]:
            return await habit_card(call, habit["id"])
        await show(call, *await board(user, user.today))
        if user.board != call.message.message_id:
            await wipe(app.bot, user.id, user.board)
            await db.run("UPDATE users SET board = ? WHERE id = ?", call.message.message_id, user.id)
        return f"Добавил: {habits.describe(args[1])}"

    @r.callback_query(Tap("cancel"))
    async def cancel(call: CallbackQuery, args: list[str]) -> str | None:
        user, habit = await get_user(call.from_user.id), await mine(call.from_user.id, args[0])
        if habit and habit["plan"]:
            return await habit_card(call, habit["id"])
        await db.run("DELETE FROM habits WHERE id = ? AND user_id = ? AND plan IS NULL", int(args[0]), user.id)
        await show(call, *await board(user, user.today))

    # --- управление
    async def habit_list(owner: int) -> tuple[str, InlineKeyboardMarkup]:
        items = await all_habits(owner)
        if not items:
            return "Привычек пока нет. Напишите название первой.", keys()
        return "Какую привычку изменить? Чтобы добавить новую, просто напишите её название.", keys(
            *([(f"{h['emoji']} {short(h['name'], 34)} · {habits.describe(h['plan'])}", f"card:{h['id']}")] for h, _ in items)
        )

    async def habit_card(event: Message | CallbackQuery, number: int) -> str | None:
        user = await get_user(event.from_user.id)
        found = next(((h, done) for h, done in await all_habits(user.id) if h["id"] == number), None)
        if not found:
            await show(event, *await habit_list(user.id))
            return "Этой привычки уже нет"
        h, done = found
        now, best = habits.streak(h["plan"], done, user.today)
        made, wanted = habits.progress(h["plan"], done, date.fromisoformat(h["since"]), user.today)
        lines = [f"{h['emoji']} <b>{esc(h['name'])}</b>", upper_first(habits.describe(h["plan"]))]
        if done:
            lines.append(f"\nСерия: {habits.streak_words(h['plan'], now)}, лучшая: {habits.streak_words(h['plan'], best)}")
            lines.append(f"За 30 дней: {made} из {wanted}" + (f" ({habits.percent(made, wanted)}%)" if wanted else ""))
            lines.append(f"Всего отметок: {len(done)}")
        kb = keys([("Расписание", f"plans:{number}"), ("Название", f"rename:{number}")], [("Удалить", f"gone:{number}:ask", "danger"), ("‹ Назад", "habits")])
        await show(event, "\n".join(lines), kb)
        return None

    @r.message(Command("habits"))
    async def manage(message: Message, state: FSMContext) -> None:
        await state.clear()
        await get_user(message.from_user.id)
        await show(message, *await habit_list(message.from_user.id))

    @r.callback_query(Tap("habits"))
    async def back_to_list(call: CallbackQuery) -> None:
        await show(call, *await habit_list(call.from_user.id))

    @r.callback_query(Tap("card"))
    async def open_card(call: CallbackQuery, args: list[str]) -> str | None:
        return await habit_card(call, int(args[0]))

    @r.callback_query(Tap("gone"))
    async def delete(call: CallbackQuery, args: list[str]) -> str | None:
        habit = await mine(call.from_user.id, args[0])
        if not habit:
            await show(call, *await habit_list(call.from_user.id))
            return "Уже удалена"
        if args[1] == "ask":
            total = await db.value("SELECT count(*) FROM marks WHERE habit_id = ?", habit["id"])
            loss = f" вместе с {count(total, 'отметкой', 'отметками', 'отметками')}" if total else ""
            await show(call, f"Удалить «{esc(habit['name'])}»{loss}?", keys([("Удалить", f"gone:{habit['id']}:yes", "danger"), ("Оставить", f"card:{habit['id']}")]))
            return None
        await db.run("UPDATE habits SET gone = 1 WHERE id = ?", habit["id"])
        await show(call, *await habit_list(call.from_user.id))
        return "Удалена"

    @r.callback_query(Tap("rename"))
    async def ask_name(call: CallbackQuery, args: list[str], state: FSMContext) -> str | None:
        habit = await mine(call.from_user.id, args[0])
        if not habit:
            return "Этой привычки уже нет"
        await state.set_state(Ask.rename)
        await state.set_data({"id": habit["id"]})
        await show(call, f"Напишите новое название вместо «{esc(habit['name'])}».", keys([("Отмена", f"card:{habit['id']}")]))

    # --- итоги
    async def send_stats(user: User) -> str | None:
        items = await all_habits(user.id)
        if not any(done for _, done in items):
            return "Итоги появятся после первой отметки"
        lines = [draw.Line(h["name"], h["plan"], date.fromisoformat(h["since"]), done) for h, done in items]
        picture = await asyncio.to_thread(draw.month_picture, lines, user.today)
        week = [habits.progress(x.plan, x.done, x.since, user.today, 7) for x in lines]
        caption = f"За неделю: {sum(a for a, _ in week)} из {sum(b for _, b in week)}"
        top = max(((habits.streak(x.plan, x.done, user.today)[0], x) for x in lines), key=lambda p: p[0])
        if top[0] > 1:
            caption += f"\nСамая длинная серия: {esc(top[1].name)}, {habits.streak_words(top[1].plan, top[0])}"
        await app.bot.send_photo(user.id, BufferedInputFile(picture, "habits.png"), caption=caption)
        return None

    @r.message(Command("stats"))
    async def stats(message: Message, state: FSMContext) -> None:
        await state.clear()
        if text := await send_stats(await get_user(message.from_user.id)):
            await message.answer(text + ". Отметить: /today")

    @r.callback_query(Tap("stats"))
    async def stats_button(call: CallbackQuery) -> str | None:
        return await send_stats(await get_user(call.from_user.id))

    # --- настройки
    async def settings_page(event: Message | CallbackQuery, user: User) -> None:
        when = f"в {user.remind}:00, если что-то осталось" if user.remind is not None else "выключено"
        text = f"<b>Напоминание:</b> {when}\n<b>Часовой пояс:</b> {zone_title(user.zone_name)}, сейчас {user.now:%H:%M}"
        hours = [(f"{'• ' if user.remind == h else ''}{h}:00", f"remind:{h}") for h in (9, 13, 18, 19, 20, 21, 22, 23)]
        await show(event, text, keys(hours[:4], hours[4:], [("Не напоминать", "remind:off"), ("Часовой пояс", "zones")]))

    @r.message(Command("settings"))
    async def settings(message: Message, state: FSMContext) -> None:
        await state.clear()
        await settings_page(message, await get_user(message.from_user.id))

    @r.callback_query(Tap("remind"))
    async def set_remind(call: CallbackQuery, args: list[str]) -> str:
        user = await get_user(call.from_user.id)
        hour = None if args[0] == "off" else int(args[0])
        # если выбранный час сегодня уже прошёл, первое напоминание будет завтра
        passed = user.today.isoformat() if hour is not None and user.now.hour >= hour else None
        await db.run("UPDATE users SET remind = ?, reminded = ? WHERE id = ?", hour, passed, user.id)
        await settings_page(call, await get_user(user.id))
        return "Запомнил"

    @r.callback_query(Tap("zones"))
    async def zones(call: CallbackQuery, state: FSMContext) -> None:
        await state.set_state(Ask.clock)
        text = f"Выберите город, где часы идут так же, как у вас. Или напишите, который у вас час, например {app.now():%H:%M}."
        await show(call, text, keys(*zone_rows(app.now(), "zone")))

    @r.callback_query(Tap("zone"))
    async def set_zone(call: CallbackQuery, args: list[str], state: FSMContext) -> str:
        await state.clear()
        await get_user(call.from_user.id)
        await db.run("UPDATE users SET zone = ? WHERE id = ?", ":".join(args), call.from_user.id)
        await settings_page(call, await get_user(call.from_user.id))
        return "Часы сверили"

    # --- просто текст
    @r.message(F.text.startswith("/"))
    async def unknown(message: Message) -> None:
        await message.answer("Такой команды нет. Отметить дела: /today")

    @r.message(Ask.clock, F.text)
    async def zone_from_clock(message: Message, state: FSMContext) -> None:
        name = zone_by_clock(message.text, app.now())
        if not name:
            await message.answer(f"Напишите время цифрами, например {app.now():%H:%M}, или выберите город выше.")
            return
        await state.clear()
        await db.run("UPDATE users SET zone = ? WHERE id = ?", name, message.from_user.id)
        await settings_page(message, await get_user(message.from_user.id))

    @r.message(F.text)
    async def typed(message: Message, state: FSMContext) -> None:
        user, name = await get_user(message.from_user.id), " ".join(message.text.split())
        if len(name) > 60:
            await message.answer("Слишком длинно для списка. Уложитесь в 60 знаков, например «Читать 20 минут».")
            return
        name = upper_first(name)
        if await state.get_state() == Ask.rename.state:
            number = (await state.get_data()).get("id", 0)
            await state.clear()
            if await db.run("UPDATE habits SET name = ?, emoji = ? WHERE id = ? AND user_id = ? AND NOT gone", name, habits.emoji_for(name), number, user.id):
                await habit_card(message, number)
                return
        await ask_plan(message, user, name)

    @r.message()
    async def not_text(message: Message) -> None:
        await message.answer("Напишите название привычки текстом, например «Зарядка».")

    # --- вечером
    async def evening(app: App) -> None:
        for row in await db.all("SELECT * FROM users WHERE remind IS NOT NULL AND NOT blocked"):
            user = User(row, app)
            day = user.today.isoformat()
            if user.now.hour < user.remind or user.now.date() != user.today or row["reminded"] == day:
                continue
            if not await db.run("UPDATE users SET reminded = ? WHERE id = ? AND reminded IS NOT ?", day, user.id, day):
                continue
            items = [(h, done) for h, done in await all_habits(user.id) if habits.is_due(h["plan"], user.today)]
            left = [h for h, done in items if user.today not in done and not (h["plan"][0] == "w" and week_done(h["plan"], done, user.today))]
            if not left:
                continue
            hello = f"Осталось {len(left)} {plural(len(left), 'дело', 'дела', 'дел')} на сегодня.\n\n"
            try:
                await send_board(user, hello)
            except Blocked:
                await db.run("UPDATE users SET blocked = 1 WHERE id = ?", user.id)
        await db.run("DELETE FROM habits WHERE plan IS NULL AND since < ?", (app.now() - timedelta(days=2)).date().isoformat())

    def week_done(plan: str, done: set[date], today: date) -> bool:
        return sum(habits.week_of(d) == habits.week_of(today) for d in done) >= int(plan[1:])

    app.every(30, evening)


__all__ = ["ABOUT", "STEPS", "build"]
