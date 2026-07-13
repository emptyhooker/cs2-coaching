"""CS2 Coach Bot — стартовая версия Telegram-бота для обучения новичков."""

import logging
import os
from html import escape
from contextlib import asynccontextmanager

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
CHANNEL_URL = os.getenv("CHANNEL_URL", "")
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID", "")
WEBHOOK_BASE_URL = os.getenv("WEBHOOK_BASE_URL", "").rstrip("/")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
WEBHOOK_PATH = "/telegram/webhook"

if not BOT_TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN. Создайте файл .env по образцу .env.example.")

bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()


class QuestionForm(StatesGroup):
    waiting_for_question = State()


def main_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="📚 Гайды", callback_data="guides")],
        [InlineKeyboardButton(text="❓ Вопросы", callback_data="questions")],
    ]
    if CHANNEL_URL:
        buttons.insert(1, [InlineKeyboardButton(text="📢 Канал", url=CHANNEL_URL)])
    else:
        buttons.insert(1, [InlineKeyboardButton(text="📢 Канал", callback_data="channel_missing")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


WELCOME_TEXT = (
    "Добро пожаловать в <b>CS2 Coach</b>.\n\n"
    "Это учебный бот для начинающих игроков Counter-Strike 2. Здесь будут "
    "короткие и понятные гайды, которые помогут осознанно тренировать механику, "
    "понимать игру и быстрее прогрессировать.\n\n"
    "Выберите раздел ниже."
)


@dp.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer(WELCOME_TEXT, reply_markup=main_keyboard())


@dp.callback_query(F.data == "guides")
async def guides(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.answer(
        "<b>Гайды</b>\n\n"
        "Этот раздел готов к наполнению. Первые рекомендуемые темы:\n"
        "• настройка игры и прицела;\n"
        "• базовая стрельба и контроль отдачи;\n"
        "• экономика раунда;\n"
        "• позиции, информация и командная игра."
    )


@dp.callback_query(F.data == "questions")
async def questions(callback: CallbackQuery, state: FSMContext) -> None:
    if not ADMIN_CHAT_ID:
        await callback.answer("Раздел временно настраивается.", show_alert=True)
        return
    await callback.answer()
    await state.set_state(QuestionForm.waiting_for_question)
    await callback.message.answer(
        "<b>Вопрос администратору</b>\n\n"
        "Напишите ваш вопрос одним сообщением. Я передам его администратору."
    )


@dp.message(QuestionForm.waiting_for_question, F.text)
async def receive_question(message: Message, state: FSMContext) -> None:
    try:
        await bot.send_message(
            chat_id=ADMIN_CHAT_ID,
            text=(
                "<b>Новый вопрос в CS2 Coach</b>\n"
                f"От: {escape(message.from_user.full_name)}\n"
                f"Username: @{escape(message.from_user.username or 'не указан')}\n"
                f"Telegram ID: <code>{message.from_user.id}</code>\n\n"
                f"{escape(message.text)}"
            ),
        )
    except Exception:
        logging.exception("Не удалось отправить вопрос администратору")
        await message.answer("Не удалось передать вопрос. Попробуйте немного позже.")
        return

    await state.clear()
    await message.answer("Готово. Ваш вопрос передан администратору. Спасибо!")


@dp.message(QuestionForm.waiting_for_question)
async def receive_non_text_question(message: Message) -> None:
    await message.answer("Пожалуйста, отправьте вопрос обычным текстовым сообщением.")


@dp.callback_query(F.data == "channel_missing")
async def channel_missing(callback: CallbackQuery) -> None:
    await callback.answer("Ссылка на канал ещё не настроена.", show_alert=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if WEBHOOK_BASE_URL:
        await bot.set_webhook(
            url=f"{WEBHOOK_BASE_URL}{WEBHOOK_PATH}",
            secret_token=WEBHOOK_SECRET or None,
            allowed_updates=dp.resolve_used_update_types(),
        )
        logging.info("Webhook установлен: %s%s", WEBHOOK_BASE_URL, WEBHOOK_PATH)
    yield
    await bot.session.close()


app = FastAPI(title="CS2 Coach Bot", lifespan=lifespan)


@app.get("/")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok", "service": "cs2-coach-bot"}


@app.post(WEBHOOK_PATH)
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict[str, bool]:
    if WEBHOOK_SECRET and x_telegram_bot_api_secret_token != WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    update = Update.model_validate(await request.json(), context={"bot": bot})
    await dp.feed_update(bot, update)
    return {"ok": True}


async def run_polling() -> None:
    """Запускает бота на компьютере, когда webhook не настроен."""
    await bot.delete_webhook(drop_pending_updates=False)
    await dp.start_polling(bot)


if __name__ == "__main__":
    if WEBHOOK_BASE_URL:
        import uvicorn

        uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
    else:
        import asyncio

        asyncio.run(run_polling())
