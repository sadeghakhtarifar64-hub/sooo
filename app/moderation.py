from datetime import datetime, timedelta, timezone

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatPermissions

from app.services import audit
from app.utils import esc, fmt_minutes, mention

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


async def add_warn(bot, s, chat, member, actor_id, actor_name, reason, public=False) -> str:
    """اخطار → (سقف اخطار) سکوت خودکار → (تکرار) بن. public=True یعنی متن برای گروه."""
    plain = member.full_name or str(member.user_id)
    name = mention(member.user_id, plain) if public else plain
    why = esc(reason) if public else reason
    member.warns += 1
    await audit(s, chat.id, actor_id, actor_name, "warn", member.user_id, reason)
    if member.warns < chat.max_warns:
        return f"⚠️ {name}: اخطار {member.warns} از {chat.max_warns} — {why}"

    member.warns = 0
    if member.strikes == 0:  # بار اول: سکوت
        member.strikes = 1
        try:
            await restrict(bot, chat.id, member.user_id, chat.mute_minutes)
        except TelegramAPIError:
            return f"⚠️ {name}: سقف اخطار پر شد، اما سکوت اعمال نشد (دسترسی ربات را بررسی کنید)."
        await audit(s, chat.id, 0, "ربات", "auto_mute", member.user_id, fmt_minutes(chat.mute_minutes))
        if public:
            return (f"🔇 {name} به {chat.max_warns} اخطار رسیدی و {fmt_minutes(chat.mute_minutes)} سکوت شدی.\n"
                    "در صورت تکرار، بن می‌شوی.")
        return f"🔇 کاربر به‌دلیل سقف اخطار {fmt_minutes(chat.mute_minutes)} سکوت شد."

    member.strikes += 1  # تکرار: بن
    try:
        await ban(bot, chat.id, member.user_id)
    except TelegramAPIError:
        return f"⚠️ {name}: سقف اخطار پر شد، اما بن اعمال نشد (دسترسی ربات را بررسی کنید)."
    member.banned = True
    await audit(s, chat.id, 0, "ربات", "auto_ban", member.user_id, "تکرار تخلف")
    if public:
        return (f"🚫 {name} بن شدی!\nبه‌دلیل تکرار تخلف از گروه حذف شدی. "
                "فقط اگر ادمین صلاح بداند، رفع بن می‌شوی.")
    return "🚫 کاربر به‌دلیل تکرار تخلف بن شد."
