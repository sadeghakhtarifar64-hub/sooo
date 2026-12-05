import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, BotCommandScopeAllPrivateChats

from app import config, db, scheduler
from app.features import parse_birthday
from app.handlers import fun, group, panel
from app.middlewares import DbSession
from app.models import Birthday


async def seed_owner_birthday(settings) -> None:
    """تولد مالک (اولین آیدی در ADMIN_IDS) از OWNER_BIRTHDAY خودکار ثبت می‌شود."""
    parsed = parse_birthday(settings.owner_birthday) if settings.owner_birthday else None
    if not (settings.owner_id and parsed):
        return
    async with db.Session() as s:
        if await s.get(Birthday, settings.owner_id) is None:
            y, mo, d = parsed
            s.add(Birthday(user_id=settings.owner_id, year=y, month=mo, day=d, last_congrats=""))
            await s.commit()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = config.load()
    db.init(settings.database_url)
    await db.create_all()
    await seed_owner_birthday(settings)

    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp["settings"] = settings
    dp.update.outer_middleware(DbSession(db.Session))
    dp.include_router(panel.router)
    dp.include_router(fun.router)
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
