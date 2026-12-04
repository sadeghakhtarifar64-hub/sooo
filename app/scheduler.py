import logging
from datetime import timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app import db
from app.models import Assignment
from app.utils import esc, jfmt, utcnow

log = logging.getLogger(__name__)


async def remind(bot: Bot) -> None:
    """وضعیت یادآوری در دیتابیس ذخیره می‌شود؛ پس ری‌استارت چیزی گم یا تکراری نمی‌شود."""
    async with db.Session() as s:
        now = utcnow()
        rows = (await s.scalars(select(Assignment).where(Assignment.due_at > now))).all()
        for a in rows:
            left = a.due_at - now
            label = None
            if left <= timedelta(hours=1) and not a.reminded_1h:
                label = "⏰ کمتر از ۱ ساعت تا مهلت تحویل"
                a.reminded_1h = a.reminded_24h = True
            elif left <= timedelta(hours=24) and not a.reminded_24h:
                label = "🔔 کمتر از ۲۴ ساعت تا مهلت تحویل"
                a.reminded_24h = True
            if label:
                try:
                    await bot.send_message(a.chat_id, f"{label}\n\n📝 <b>{esc(a.title)}</b>\n🗓 {jfmt(a.due_at)}")
                except TelegramAPIError as e:
                    log.warning("reminder failed for chat %s: %s", a.chat_id, e)
        await s.commit()


def start(bot: Bot) -> AsyncIOScheduler:
    sched = AsyncIOScheduler(timezone="UTC")
    sched.add_job(remind, "interval", minutes=1, args=[bot], max_instances=1, coalesce=True)
    sched.start()
    return sched
