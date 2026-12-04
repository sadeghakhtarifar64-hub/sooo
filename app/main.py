import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, BotCommandScopeAllPrivateChats

from app import config, db, scheduler
from app.handlers import group, panel
from app.middlewares import DbSession


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = config.load()
    db.init(settings.database_url)
    await db.create_all()

    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp["settings"] = settings
    dp.update.outer_middleware(DbSession(db.Session))
    dp.include_router(panel.router)
    dp.include_router(group.router)

    await bot.set_my_commands([BotCommand(command="start", description="منوی اصلی و پنل مدیریت")],
                              scope=BotCommandScopeAllPrivateChats())
    await bot.delete_webhook()
    sched = scheduler.start(bot)
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        sched.shutdown(wait=False)
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
