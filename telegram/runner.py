from __future__ import annotations

import asyncio
import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from openai import AsyncOpenAI

from api import CardService

from .handlers import register_handlers

logger = logging.getLogger("anki_streamliner.telegram"); logging.basicConfig(level=logging.INFO)


async def run_bot() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN environment variable is not set.")

    bot = Bot(token=token)
    dp = Dispatcher(storage=MemoryStorage())

    card_service = CardService()
    llm = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY", ""))

    register_handlers(dp, card_service, llm)

    logger.info("Starting Telegram bot...")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        await llm.close()


def main() -> None:
    asyncio.run(run_bot())
