import asyncio
import os
import random
import sqlite3
from typing import Any

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    PollAnswer,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DB_PATH = os.getenv("DB_PATH", "/app/data/book_quiz.db").strip()

TOTAL_PAGES = 300
DAYS = 10
DAILY_PAGES = TOTAL_PAGES // DAYS  # 30 bet / kun

# (max_page, question, options, correct_index)
QUESTIONS_DB: list[tuple[int, str, list[str], int]] = [
    (
        30,
        "Asarning bosh qahramoni kim?",
        ["Hoshimjon", "Anvar", "Otabek", "Alpomish"],
        0,
    ),
    (
        60,
        "Hoshimjon sarguzashtlarida qanday ohang ustunlik qiladi?",
        ["Faqat fojia", "Hazil va fantastika", "Quruq statistika", "Tarixiy xronika"],
        1,
    ),
    (
        90,
        "O‘quvchi nechanchi kunga kelib kitobning taxminan uchdan bir qismini o‘qigan bo‘ladi?",
        ["1-kun", "2-kun", "3-kun", "7-kun"],
        2,
    ),
    (
        120,
        "Kitobdagi sinovlarda qahramonlarga eng ko‘p nima yordam beradi?",
        ["Topqirlik va do‘stlik", "Boylik", "Sukunat", "Tengsizlik"],
        0,
    ),
    (
        180,
        "O‘qish jarayonida o‘quvchi nima qilishi foydali?",
        [
            "Faqat oxirgi sahifani ko‘rish",
            "Voqealar ketma-ketligini qayd etish",
            "Testni o‘tkazib yuborish",
            "Sahifalarni tashlab ketish",
        ],
        1,
    ),
    (
        300,
        "Asarning asosiy tarbiyaviy g‘oyasi nimaga chorlaydi?",
        ["Rostgo‘ylik, mehnat va jasoratga", "Yolg‘onga", "Dangasalikka", "Beqarorlikka"],
        0,
    ),
]


def get_conn() -> sqlite3.Connection:
    parent = os.path.dirname(DB_PATH)
    if parent:
        os.makedirs(parent, exist_ok=True)
    return sqlite3.connect(DB_PATH)


def init_db() -> None:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT,
            current_page INTEGER DEFAULT 0,
            score INTEGER DEFAULT 0,
            quizzes_taken INTEGER DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS active_polls (
            poll_id TEXT PRIMARY KEY,
            user_id INTEGER,
            correct_index INTEGER
        )
        """
    )
    conn.commit()
    conn.close()


def get_or_create_user(user_id: int, full_name: str) -> tuple[int, int, int]:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO users (user_id, full_name) VALUES (?, ?)",
        (user_id, full_name),
    )
    cur.execute(
        "UPDATE users SET full_name = ? WHERE user_id = ?",
        (full_name, user_id),
    )
    cur.execute(
        "SELECT current_page, score, quizzes_taken FROM users WHERE user_id = ?",
        (user_id,),
    )
    row = cur.fetchone()
    conn.commit()
    conn.close()
    return row if row else (0, 0, 0)


def update_page(user_id: int, page: int) -> None:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE users SET current_page = ? WHERE user_id = ?", (page, user_id))
    conn.commit()
    conn.close()


def save_poll(poll_id: str, user_id: int, correct_index: int) -> None:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO active_polls (poll_id, user_id, correct_index) VALUES (?, ?, ?)",
        (poll_id, user_id, correct_index),
    )
    conn.commit()
    conn.close()


def record_answer(poll_id: str, user_id: int, option_id: int) -> None:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT correct_index FROM active_polls WHERE poll_id = ? AND user_id = ?",
        (poll_id, user_id),
    )
    row = cur.fetchone()
    if row:
        is_correct = 1 if row[0] == option_id else 0
        cur.execute(
            """
            UPDATE users
            SET score = score + ?, quizzes_taken = quizzes_taken + 1
            WHERE user_id = ?
            """,
            (is_correct, user_id),
        )
        cur.execute("DELETE FROM active_polls WHERE poll_id = ?", (poll_id,))
    conn.commit()
    conn.close()


def get_leaderboard(limit: int = 10) -> list[tuple[Any, ...]]:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT full_name, current_page, score
        FROM users
        ORDER BY score DESC, current_page DESC
        LIMIT ?
        """,
        (limit,),
    )
    rows = cur.fetchall()
    conn.close()
    return rows


class ReadingState(StatesGroup):
    waiting_for_page = State()


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📖 Bugungi betni kiritish", callback_data="set_page")],
            [InlineKeyboardButton(text="📝 O‘qilgan betgacha test", callback_data="start_quiz")],
            [
                InlineKeyboardButton(text="📊 Mening holatim", callback_data="my_status"),
                InlineKeyboardButton(text="🏆 Reyting", callback_data="leaderboard"),
            ],
            [InlineKeyboardButton(text="📅 10 kunlik reja", callback_data="plan")],
        ]
    )


dp = Dispatcher()


@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = message.from_user
    name = user.full_name if user and user.full_name else "O‘quvchi"
    user_id = user.id if user else 0
    current_page, score, _ = get_or_create_user(user_id, name)
    await message.answer(
        f"Assalomu alaykum, <b>{name}</b>!\n"
        f"36-maktab kanikul o‘qish botiga xush kelibsiz.\n\n"
        f"Kitob: <b>«Sariq devni minib»</b>\n"
        f"Reja: <b>10 kun</b> (kuniga ~{DAILY_PAGES} bet / ~45 daqiqa)\n"
        f"Sizning betingiz: <b>{current_page}</b> | Ball: <b>{score}</b>",
        parse_mode="HTML",
        reply_markup=main_menu(),
    )


@dp.callback_query(F.data == "plan")
async def show_plan(callback: CallbackQuery) -> None:
    lines = [
        f"{d}-kun: {(d - 1) * DAILY_PAGES + 1}–{d * DAILY_PAGES}-bet"
        for d in range(1, DAYS + 1)
    ]
    if callback.message:
        await callback.message.answer(
            "📅 <b>10 kunlik o‘qish rejasi:</b>\n" + "\n".join(lines),
            parse_mode="HTML",
            reply_markup=main_menu(),
        )
    await callback.answer()


@dp.callback_query(F.data == "my_status")
async def show_status(callback: CallbackQuery) -> None:
    user = callback.from_user
    name = user.full_name if user and user.full_name else "O‘quvchi"
    user_id = user.id if user else 0
    current_page, score, quizzes_taken = get_or_create_user(user_id, name)
    percent = round((current_page / TOTAL_PAGES) * 100, 1)
    if callback.message:
        await callback.message.answer(
            f"📊 <b>Sizning natijangiz:</b>\n"
            f"• O‘qilgan bet: <b>{current_page} / {TOTAL_PAGES}</b> ({percent}%)\n"
            f"• To‘g‘ri javoblar: <b>{score}</b>\n"
            f"• Ishlangan savollar: <b>{quizzes_taken}</b>",
            parse_mode="HTML",
            reply_markup=main_menu(),
        )
    await callback.answer()


@dp.callback_query(F.data == "leaderboard")
async def show_leaderboard(callback: CallbackQuery) -> None:
    rows = get_leaderboard()
    if callback.message:
        if not rows:
            await callback.message.answer("Hali natijalar yo‘q.", reply_markup=main_menu())
        else:
            text = ["🏆 <b>36-maktab reytingi:</b>"]
            for i, (name, page, score) in enumerate(rows, start=1):
                text.append(f"{i}. {name} — {page}-bet | {score} ball")
            await callback.message.answer(
                "\n".join(text), parse_mode="HTML", reply_markup=main_menu()
            )
    await callback.answer()


@dp.callback_query(F.data == "set_page")
async def ask_page(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ReadingState.waiting_for_page)
    if callback.message:
        await callback.message.answer(
            f"Bugun nechanchi betgacha o‘qidingiz? (1 dan {TOTAL_PAGES} gacha son kiriting)"
        )
    await callback.answer()


@dp.message(ReadingState.waiting_for_page)
async def save_user_page(message: Message, state: FSMContext) -> None:
    if not message.text or not message.text.isdigit():
        await message.answer("Iltimos, faqat son kiriting (masalan: 60).")
        return

    page = int(message.text)
    if not (1 <= page <= TOTAL_PAGES):
        await message.answer(f"Bet 1 va {TOTAL_PAGES} oralig‘ida bo‘lishi kerak.")
        return

    user = message.from_user
    name = user.full_name if user and user.full_name else "O‘quvchi"
    user_id = user.id if user else 0
    get_or_create_user(user_id, name)
    update_page(user_id, page)
    await state.clear()

    await message.answer(
        f"✅ Saqlandi: <b>{page}-betgacha</b> o‘qidingiz.\n"
        f"Endi shu qismgacha test ishlashingiz mumkin.",
        parse_mode="HTML",
        reply_markup=main_menu(),
    )


@dp.callback_query(F.data == "start_quiz")
async def send_quiz(callback: CallbackQuery, bot: Bot) -> None:
    user = callback.from_user
    name = user.full_name if user and user.full_name else "O‘quvchi"
    user_id = user.id if user else 0
    current_page, _, _ = get_or_create_user(user_id, name)

    if current_page <= 0:
        if callback.message:
            await callback.message.answer(
                "Avval o‘qigan betingizni kiriting («📖 Bugungi betni kiritish»)."
            )
        await callback.answer()
        return

    eligible = [q for q in QUESTIONS_DB if q[0] <= current_page]
    if not eligible:
        if callback.message:
            await callback.message.answer(
                f"{current_page}-betgacha bazada savollar topilmadi. Savollar bazasini to‘ldiring."
            )
        await callback.answer()
        return

    selected = random.sample(eligible, k=min(5, len(eligible)))
    if callback.message:
        await callback.message.answer(
            f"📝 <b>1–{current_page}-betlar</b> bo‘yicha {len(selected)} ta test yuborilmoqda:",
            parse_mode="HTML",
        )

    for max_page, question, options, correct_idx in selected:
        poll_msg = await bot.send_poll(
            chat_id=user_id,
            question=f"[{max_page}-betgacha] {question}",
            options=options,
            type="quiz",
            correct_option_id=correct_idx,
            is_anonymous=False,
        )
        if poll_msg.poll:
            save_poll(poll_msg.poll.id, user_id, correct_idx)

    await callback.answer()


@dp.poll_answer()
async def on_poll_answer(poll_answer: PollAnswer) -> None:
    if not poll_answer.option_ids or not poll_answer.user:
        return
    record_answer(poll_answer.poll_id, poll_answer.user.id, poll_answer.option_ids[0])


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN muhit o‘zgaruvchisini kiriting.")
    init_db()
    bot = Bot(token=BOT_TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
