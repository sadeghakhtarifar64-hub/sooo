import random
from datetime import datetime, timezone

import jdatetime
from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.utils import _DIGITS, TZ, esc, jfmt, utcnow


FLOOD_LIMIT = 3     # بیش از ۳ پیام ...
FLOOD_WINDOW = 10   # ... در ۱۰ ثانیه = اسپم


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
    ("🎂✨ <b>تولدت مبارک {who}!</b> ✨🎂\n\n"
     "امروز روز توئه؛ امیدواریم سالی پر از موفقیت، خنده و نمره‌های عالی پیش رو داشته باشی.\n"
     "همهٔ کلاس برات آرزوی بهترین‌ها رو داره 🎈🥳"),
    ("🎉🎁 <b>امروز تولد {who} است!</b> 🎁🎉\n\n"
     "یه دنیا شادی، سلامتی و موفقیت برات آرزو می‌کنیم.\n"
     "بچه‌ها، تبریک یادتون نره! 🥳🎂"),
    ("🥳🎈 <b>{who} عزیز، تولدت مبارک!</b> 🎈🥳\n\n"
     "سال جدید زندگی‌ت پر از اتفاق‌های خوب باشه.\n"
     "از طرف همهٔ اعضای گروه، یه تبریک بزرگ 💐🎂"),
]


def congrats_text(who: str, year, today) -> str:
    text = random.choice(CONGRATS).format(who=who)
    if year and today.year - year > 0:
        text += f"\n\n🎈 امروز <b>{today.year - year}</b> ساله شدی!"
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


AI_GUIDE = (
    "🤖 <b>دستیار هوشمند کلاس</b>\n"
    "برای استفاده از قابلیت‌های ربات کافیه توی گروه فقط بنویسی:\n"
    "<code>ai</code>\n\n"
    "بعدش یه منو میاد و هر کسی می‌تونه دکمه‌هاش رو بزنه 👇\n\n"
    "🧠 تست IQ\n"
    "🌈 تست گی بودن\n"
    "💅 تست فمبوی بودن\n"
    "👤 پروفایل من\n"
    "🏆 لیدربورد فعالیت\n"
    "📜 قوانین گروه\n"
    "🚫 وضعیت بن‌شده‌ها و سکوت‌شده‌ها\n"
    "🏷 دیدن لقب و نقش بچه‌ها\n\n"
    "💡 نیازی نیست دوباره ربات رو صدا بزنی؛ اگه یکی قبلاً منو رو باز کرده، از همون منو استفاده کن."
)


def rules_text(chat) -> str:
    """قوانین گروه + نحوهٔ کار با ai (هم در چت خصوصی هم در منوی ai نمایش داده می‌شود)"""
    return (f"📜 <b>قوانین گروه</b>\n━━━━━━━━━━━━━━━━\n{chat.rules or DEFAULT_RULES}\n\n"
            f"━━━━━━━━━━━━━━━━\n{AI_GUIDE}")


def short_welcome(who: str) -> str:
    """پیام کوتاه (۳ خط) برای همهٔ گروه"""
    return (f"🎉 {who} به گروه ملحق شد!\n"
            f"👋 خوش اومدی؛ قوانین گروه را از دکمهٔ زیر ببین.\n"
            f"🎂 تاریخ تولدت رو ثبت کن تا روزش تبریک بگیم!")


async def deep_link(bot: Bot, payload: str) -> str:
    me = await bot.me()
    return f"https://t.me/{me.username}?start={payload}"


async def bd_markup(bot: Bot, chat_id=None) -> InlineKeyboardMarkup:
    payload = f"bd_{chat_id}" if chat_id else "bd"
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🎂 ثبت تاریخ تولد", url=await deep_link(bot, payload))]])


async def welcome_markup(bot: Bot, chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📜 قوانین", url=await deep_link(bot, f"w_{chat_id}"))],
        [InlineKeyboardButton(text="🎂 ثبت تاریخ تولد", url=await deep_link(bot, f"bd_{chat_id}"))],
        [InlineKeyboardButton(text="📖 راهنما", url=await deep_link(bot, "help"))],
    ])
