from datetime import datetime, timedelta, timezone

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatPermissions

from app.services import audit

FULL = ChatPermissions(
    can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True,
    can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True, can_send_polls=True,
    can_send_other_messages=True, can_add_web_page_previews=True, can_invite_users=True,
)


async def restrict(bot: Bot, chat_id: int, user_id: int, minutes: int) -> None:
    until = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    await bot.restrict_chat_member(chat_id, user_id, permissions=ChatPermissions(can_send_messages=False),
                                   until_date=until)


async def unrestrict(bot: Bot, chat_id: int, user_id: int) -> None:
    await bot.restrict_chat_member(chat_id, user_id, permissions=FULL)


async def ban(bot: Bot, chat_id: int, user_id: int) -> None:
    await bot.ban_chat_member(chat_id, user_id)


async def unban(bot: Bot, chat_id: int, user_id: int) -> None:
    await bot.unban_chat_member(chat_id, user_id, only_if_banned=True)


async def add_warn(bot, s, chat, member, actor_id, actor_name, reason) -> str:
    member.warns += 1
    await audit(s, chat.id, actor_id, actor_name, "warn", member.user_id, reason)
    if member.warns >= chat.max_warns:
        member.warns = 0
        try:
            await restrict(bot, chat.id, member.user_id, chat.mute_minutes)
        except TelegramAPIError:
            return "⚠️ هشدار ثبت شد، اما سکوت اعمال نشد (دسترسی ربات را بررسی کنید)."
        await audit(s, chat.id, 0, "ربات", "auto_mute", member.user_id, f"{chat.mute_minutes} دقیقه")
        return f"🔇 سقف هشدار پر شد؛ {chat.mute_minutes} دقیقه سکوت اعمال شد."
    return f"⚠️ هشدار {member.warns}/{chat.max_warns} ثبت شد."
