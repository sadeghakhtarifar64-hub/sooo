import random
from datetime import datetime, timezone

import jdatetime
from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.utils import _DIGITS, TZ, esc, jfmt, utcnow


def now_local() -> datetime:
    return datetime.now(TZ)


def jtoday() -> jdatetime.date:
    return jdatetime.date.fromgregorian(date=now_local().date())


def parse_birthday(text: str):
    """'1380/05/20' یا '05/20' -> (سال|None, ماه, روز) یا None"""
    t = (text or "").translate(_DIGITS).strip().replace("-", "/")
    try:
        nums = [int(p) for p in t.split("/")]
    except ValueError:
        return None
    if len(nums) == 3:
        y, m, d = nums
    elif len(nums) == 2:
        y, (m, d) = None, nums
    else:
        return None
    if not 1 <= m <= 12 or d < 1 or d > (31 if m <= 6 else 30):
        return None
    if y is not None and not 1300 <= y <= jtoday().year:
        return None
    return y, m, d


def fmt_bd(y, m, d) -> str:
    return f"{y}/{m:02d}/{d:02d}" if y else f"{m:02d}/{d:02d}"


def _safe_date(y, m, d):
    for dd in (d, d - 1):
        try:
            return jdatetime.date(y, m, dd)
        except ValueError:
            continue
    return None


def days_until_birthday(today, m, d):
    for y in (today.year, today.year + 1):
        c = _safe_date(y, m, d)
        if c and c >= today:
            return (c.togregorian() - today.togregorian()).days
    return None


def is_birthday_today(today, m, d) -> bool:
    if (m, d) == (today.month, today.day):
        return True
    return today.month == 12 and today.day == 29 and not today.isleap() and (m, d) == (12, 30)


CONGRATS = [
    "🎂🎉 تولدت مبارک {who}! امیدواریم سال پر از موفقیتی داشته باشی.",
    "🎈🥳 {who} عزیز، تولدت مبارک! همهٔ کلاس برات آرزوی بهترین‌ها رو داره.",
    "🎁🎂 امروز تولد {who} است! تولدت مبارک، شاد و سلامت باشی.",
]


def congrats_text(who: str, year, today) -> str:
    text = random.choice(CONGRATS).format(who=who)
    if year and today.year - year > 0:
        text += f"\n🎈 {today.year - year} ساله شدی!"
    return text


def countdown_text(cd, now=None):
    """-> (متن، تمام‌شده؟)"""
    now = now or utcnow()
    left = cd.due_at - now
    if left.total_seconds() <= 0:
        return f"✅ <b>{esc(cd.title)}</b>\n\nزمانش رسید! 🎉", True
    due_d = cd.due_at.replace(tzinfo=timezone.utc).astimezone(TZ).date()
    today_d = now.replace(tzinfo=timezone.utc).astimezone(TZ).date()
    days = (due_d - today_d).days
    if days >= 1:
        body = f"⏳ <b>{days}</b> روز مانده"
    else:
        h = int(left.total_seconds() // 3600)
        body = "🔥 امروز است! " + (f"حدود {h} ساعت مانده" if h >= 1 else "کمتر از ۱ ساعت مانده")
    return f"⏳ <b>{esc(cd.title)}</b>\n\n🗓 {jfmt(cd.due_at)}\n{body}", False


DEFAULT_RULES = (
    "1️⃣ احترام متقابل را رعایت کنید؛ توهین و تمسخر ممنوع است.\n"
    "2️⃣ از ارسال لینک، تبلیغات و پیام‌های بی‌ربط خودداری کنید.\n"
    "3️⃣ پیام‌های پشت‌سرهم و تکراری (اسپم) نفرستید.\n"
    "4️⃣ سؤال‌های درسی را واضح و کامل بپرسید و اطلاعیه‌ها را دنبال کنید.\n"
    "5️⃣ تصمیم نهایی دربارهٔ موارد اختلافی با ادمین است."
)


def welcome_text(chat, who: str) -> str:
    """who = منشن HTML کاربر"""
    rules = chat.rules or DEFAULT_RULES
    return (
        f"🌟 <b>خوش آمدی {who}!</b>\n\n"
        f"به «{esc(chat.title)}» خوش اومدی؛ خوشحالیم که کنار ما هستی 🤝\n\n"
        f"📜 <b>قوانین گروه</b>\n{rules}\n\n"
        f"⚖️ <b>سیستم اخطار</b>\n"
        f"• هر تخلف (لینک یا پیام‌های پشت‌سرهم) = ۱ اخطار\n"
        f"• {chat.max_warns} اخطار = سکوت موقت\n"
        f"• تکرار بعد از سکوت = بن (رفع بن فقط با نظر ادمین)\n\n"
        f"🎂 تاریخ تولدت را ثبت کن تا روز تولدت در گروه تبریک بگیم!"
    )


async def bd_markup(bot: Bot, chat_id=None) -> InlineKeyboardMarkup:
    me = await bot.me()
    payload = f"bd_{chat_id}" if chat_id else "bd"
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🎂 ثبت تاریخ تولد", url=f"https://t.me/{me.username}?start={payload}")]])
