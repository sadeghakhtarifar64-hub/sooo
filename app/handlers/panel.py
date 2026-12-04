from datetime import timedelta

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import func, select

from app import moderation
from app.callbacks import Menu
from app.config import Settings
from app.models import Assignment, AuditLog, Chat, Member
from app.services import (STAFF_ROLES, audit, can_admin, can_manage, get_member, role_of, staff_chats)
from app.utils import esc, fmt_minutes, jfmt, jparse, utcnow

PAGE = 8
ROLE_ICON = {"teacher": "🎓", "assistant": "🧑‍🏫", "student": "👤"}
ROLE_NAME = {"teacher": "استاد", "assistant": "دستیار", "student": "دانشجو"}
ACTION_LABEL = {
    "warn": "⚠️ هشدار", "auto_mute": "🔇 سکوت خودکار", "mute": "🔇 سکوت", "unmute": "🔊 رفع سکوت",
    "ban": "🚫 بن", "unban": "♻️ رفع بن", "clrw": "🧹 پاک‌کردن هشدار", "role": "🎓 تغییر نقش",
    "announce": "📢 اطلاعیه", "asg_new": "📝 تکلیف جدید", "asg_del": "🗑 حذف تکلیف",
    "asg_send": "📤 ارسال تکلیف", "settings": "⚙️ تنظیمات", "captcha_kick": "🤖 اخراج (کپچا)",
}

router = Router()
router.message.filter(F.chat.type == "private")


class Form(StatesGroup):
    announce = State()
    a_title = State()
    a_due = State()
    find = State()


# ---------- ابزارهای UI ----------
def btn(text: str, **kw) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=Menu(**kw).pack())


def kb(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows])


async def show(cb: CallbackQuery, text: str, markup=None) -> None:
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            raise


async def count(s, model, *conds) -> int:
    return await s.scalar(select(func.count()).select_from(model).where(*conds)) or 0


# ---------- گارد دسترسی برای همهٔ دکمه‌ها ----------
class PanelGuard(BaseMiddleware):
    async def __call__(self, handler, event: CallbackQuery, data):
        cd = event.data or ""
        if cd.startswith("m:"):
            m = Menu.unpack(cd)
            if m.c and not await can_manage(data["session"], m.c, event.from_user.id, data["settings"].admin_ids):
                return await event.answer("⛔ دسترسی ندارید.", show_alert=True)
        return await handler(event, data)


router.callback_query.middleware(PanelGuard())


# ---------- نماها ----------
async def entry_view(s, user_id: int, settings: Settings):
    chats = await staff_chats(s, user_id, settings.admin_ids)
    if not chats:
        return ("⛔ شما مدیر هیچ گروهی نیستید.\nربات را به گروه اضافه کنید، ادمینش کنید و در گروه "
                "<code>/sync</code> بزنید."), None
    if len(chats) == 1:
        return await home_view(s, chats[0])
    rows = [[btn(f"💬 {c.title or c.id}", a="home", c=c.id)] for c in chats]
    return "🎛 <b>پنل مدیریت</b>\nگروه را انتخاب کنید:", kb(*rows)


async def home_view(s, chat: Chat):
    members = await count(s, Member, Member.chat_id == chat.id)
    open_asg = await count(s, Assignment, Assignment.chat_id == chat.id, Assignment.due_at > utcnow())
    text = (f"🎛 <b>پنل مدیریت</b>\n💬 {esc(chat.title)}\n\n"
            f"👥 اعضا: {members}\n📝 تکالیف باز: {open_asg}")
    c = chat.id
    return text, kb(
        [btn("📊 آمار", a="stats", c=c), btn("👥 اعضا", a="members", c=c)],
        [btn("📢 اطلاعیه", a="ann", c=c), btn("📝 تکالیف", a="asg", c=c)],
        [btn("🛡 تنظیمات", a="set", c=c), btn("📜 گزارش‌ها", a="log", c=c)],
        [btn("🔄 تغییر گروه", a="chats")],
    )


async def stats_view(s, chat: Chat):
    cid = chat.id
    total = await count(s, Member, Member.chat_id == cid)
    warned = await count(s, Member, Member.chat_id == cid, Member.warns > 0)
    staff = await count(s, Member, Member.chat_id == cid, Member.role.in_(STAFF_ROLES))
    msgs = await s.scalar(select(func.coalesce(func.sum(Member.messages), 0)).where(Member.chat_id == cid))
    since = utcnow() - timedelta(days=7)
    acts = await count(s, AuditLog, AuditLog.chat_id == cid, AuditLog.created_at >= since)
    warns7 = await count(s, AuditLog, AuditLog.chat_id == cid, AuditLog.created_at >= since, AuditLog.action == "warn")
    top = (await s.scalars(select(Member).where(Member.chat_id == cid)
                           .order_by(Member.messages.desc()).limit(5))).all()
    lines = "\n".join(f"{i}. {esc(m.full_name)} — {m.messages}" for i, m in enumerate(top, 1)) or "—"
    text = (f"📊 <b>آمار</b>\n\n👥 اعضای ثبت‌شده: {total}\n🎓 مدیران: {staff}\n⚠️ دارای هشدار: {warned}\n"
            f"💬 مجموع پیام‌ها: {msgs}\n\n<b>۷ روز اخیر</b>\n🛠 اقدام‌های مدیریتی: {acts}\n"
            f"⚠️ هشدارها: {warns7}\n\n🏆 <b>فعال‌ترین‌ها</b>\n{lines}")
    return text, kb([btn("🔄 بازآوری", a="stats", c=cid)], [btn("🔙 منو", a="home", c=cid)])


async def members_view(s, chat: Chat, page: int):
    total = await count(s, Member, Member.chat_id == chat.id)
    pages = max(1, -(-total // PAGE))
    page = max(0, min(page, pages - 1))
    rows_db = (await s.scalars(select(Member).where(Member.chat_id == chat.id)
                               .order_by(Member.messages.desc(), Member.id)
                               .offset(page * PAGE).limit(PAGE))).all()
    rows = [[btn(f"{ROLE_ICON.get(m.role, '👤')} {(m.full_name or str(m.user_id))[:24]} · ⚠️{m.warns}",
                 a="mem", c=chat.id, u=m.user_id, p=page)] for m in rows_db]
    nav = []
    if page > 0:
        nav.append(btn("◀️", a="members", c=chat.id, p=page - 1))
    nav.append(btn(f"{page + 1}/{pages}", a="noop"))
    if page < pages - 1:
        nav.append(btn("▶️", a="members", c=chat.id, p=page + 1))
    rows += [nav, [btn("🔍 جستجو (آیدی/یوزرنیم)", a="find", c=chat.id)], [btn("🔙 منو", a="home", c=chat.id)]]
    return f"👥 <b>اعضا</b> ({total}) — مرتب‌شده بر اساس فعالیت", kb(*rows)


def member_view(chat: Chat, t: Member, viewer_admin: bool, page: int):
    uname = f"@{t.username}" if t.username else "—"
    text = (f"{ROLE_ICON.get(t.role, '👤')} <b>{esc(t.full_name)}</b>\n"
            f"آیدی: <code>{t.user_id}</code> · {esc(uname)}\n"
            f"نقش: {ROLE_NAME.get(t.role, t.role)}\n"
            f"⚠️ هشدار: {t.warns}/{chat.max_warns}\n💬 پیام‌ها: {t.messages}\n"
            f"📅 اولین حضور: {jfmt(t.joined_at)}\n🕒 آخرین فعالیت: {jfmt(t.last_seen)}")
    k = dict(c=chat.id, u=t.user_id, p=page)
    rows = [
        [btn("⚠️ هشدار", a="warn", **k), btn("🧹 صفر کردن هشدار", a="clrw", **k)],
        [btn("🔇 ۱ ساعت", a="mute", v="60", **k), btn("🔇 ۱ روز", a="mute", v="1440", **k),
         btn("🔊 رفع سکوت", a="unmute", **k)],
        [btn("🚫 بن", a="ban", **k), btn("♻️ رفع بن", a="unban", **k)],
    ]
    if viewer_admin:
        rows.append([btn(f"{ROLE_ICON[r]} {ROLE_NAME[r]}", a="role", v=r, **k) for r in ROLE_NAME])
    rows.append([btn("🔙 فهرست اعضا", a="members", c=chat.id, p=page)])
    return text, kb(*rows)


async def assignments_view(s, chat: Chat):
    rows_db = (await s.scalars(select(Assignment).where(Assignment.chat_id == chat.id, Assignment.due_at > utcnow())
                               .order_by(Assignment.due_at).limit(20))).all()
    rows = [[btn(f"📌 {a.title[:28]} · {jfmt(a.due_at)}", a="asgv", c=chat.id, u=a.id)] for a in rows_db]
    rows += [[btn("➕ تکلیف جدید", a="asg_new", c=chat.id)], [btn("🔙 منو", a="home", c=chat.id)]]
    head = "📝 <b>تکالیف باز</b>" + ("" if rows_db else "\n\nتکلیف بازی وجود ندارد.")
    return head, kb(*rows)


def assignment_view(a: Assignment):
    left = a.due_at - utcnow()
    days, rem = left.days, left.seconds // 3600
    text = (f"📝 <b>{esc(a.title)}</b>\n\n🗓 مهلت: {jfmt(a.due_at)}\n"
            f"⏳ باقی‌مانده: {max(days, 0)} روز و {rem} ساعت")
    return text, kb(
        [btn("📤 ارسال به گروه", a="asg_send", c=a.chat_id, u=a.id), btn("🗑 حذف", a="asg_del", c=a.chat_id, u=a.id)],
        [btn("🔙 تکالیف", a="asg", c=a.chat_id)])


def settings_view(chat: Chat):
    on = lambda b: "✅" if b else "❌"
    c = chat.id
    text = ("🛡 <b>تنظیمات گروه</b>\n\nفقط «استاد» می‌تواند تغییر دهد.\n"
            "با رسیدن به سقف هشدار، کاربر خودکار سکوت می‌شود.")
    return text, kb(
        [btn(f"{on(chat.captcha)} کپچای عضو جدید", a="setv", c=c, v="captcha")],
        [btn(f"{on(chat.block_links)} حذف لینک", a="setv", c=c, v="links")],
        [btn(f"{on(chat.block_forwards)} حذف فوروارد", a="setv", c=c, v="fwd")],
        [btn("➖", a="setv", c=c, v="warns-"), btn(f"سقف هشدار: {chat.max_warns}", a="noop"),
         btn("➕", a="setv", c=c, v="warns+")],
        [btn(f"⏱ مدت سکوت خودکار: {fmt_minutes(chat.mute_minutes)}", a="setv", c=c, v="mute")],
        [btn("🔙 منو", a="home", c=c)])


async def log_view(s, chat: Chat, page: int):
    total = await count(s, AuditLog, AuditLog.chat_id == chat.id)
    pages = max(1, -(-total // PAGE))
    page = max(0, min(page, pages - 1))
    rows_db = (await s.scalars(select(AuditLog).where(AuditLog.chat_id == chat.id)
                               .order_by(AuditLog.id.desc()).offset(page * PAGE).limit(PAGE))).all()
    lines = []
    for r in rows_db:
        tgt = f" ← <code>{r.target_id}</code>" if r.target_id else ""
        det = f" ({esc(r.details)})" if r.details else ""
        lines.append(f"{jfmt(r.created_at)} · {esc(r.actor_name)}\n{ACTION_LABEL.get(r.action, r.action)}{tgt}{det}")
    body = "\n\n".join(lines) or "گزارشی ثبت نشده."
    nav = []
    if page > 0:
        nav.append(btn("◀️", a="log", c=chat.id, p=page - 1))
    nav.append(btn(f"{page + 1}/{pages}", a="noop"))
    if page < pages - 1:
        nav.append(btn("▶️", a="log", c=chat.id, p=page + 1))
    return f"📜 <b>گزارش فعالیت‌ها</b>\n\n{body}", kb(nav, [btn("🔙 منو", a="home", c=chat.id)])


# ---------- دستورها ----------
@router.message(Command("start", "panel"))
async def start(m: Message, session, settings: Settings, state: FSMContext):
    await state.clear()
    text, markup = await entry_view(session, m.from_user.id, settings)
    await m.answer(text, reply_markup=markup)


@router.message(Command("cancel"))
async def cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("لغو شد. /panel")


# ---------- ناوبری ----------
@router.callback_query(Menu.filter(F.a == "noop"))
async def noop(cb: CallbackQuery):
    await cb.answer()


@router.callback_query(Menu.filter(F.a == "chats"))
async def chats(cb: CallbackQuery, session, settings: Settings, state: FSMContext):
    await state.clear()
    text, markup = await entry_view(session, cb.from_user.id, settings)
    await show(cb, text, markup)
    await cb.answer()


@router.callback_query(Menu.filter(F.a == "home"))
async def home(cb: CallbackQuery, callback_data: Menu, session, state: FSMContext):
    await state.clear()
    text, markup = await home_view(session, await session.get(Chat, callback_data.c))
    await show(cb, text, markup)
    await cb.answer()


@router.callback_query(Menu.filter(F.a == "stats"))
async def stats(cb: CallbackQuery, callback_data: Menu, session):
    text, markup = await stats_view(session, await session.get(Chat, callback_data.c))
    await show(cb, text, markup)
    await cb.answer()


@router.callback_query(Menu.filter(F.a == "log"))
async def log(cb: CallbackQuery, callback_data: Menu, session):
    text, markup = await log_view(session, await session.get(Chat, callback_data.c), callback_data.p)
    await show(cb, text, markup)
    await cb.answer()


# ---------- اعضا ----------
@router.callback_query(Menu.filter(F.a == "members"))
async def members(cb: CallbackQuery, callback_data: Menu, session):
    text, markup = await members_view(session, await session.get(Chat, callback_data.c), callback_data.p)
    await show(cb, text, markup)
    await cb.answer()


@router.callback_query(Menu.filter(F.a == "mem"))
async def mem(cb: CallbackQuery, callback_data: Menu, session, settings: Settings):
    d = callback_data
    chat, t = await session.get(Chat, d.c), await get_member(session, d.c, d.u)
    if not t:
        return await cb.answer("عضو پیدا نشد.", show_alert=True)
    admin = await can_admin(session, d.c, cb.from_user.id, settings.admin_ids)
    text, markup = member_view(chat, t, admin, d.p)
    await show(cb, text, markup)
    await cb.answer()


@router.callback_query(Menu.filter(F.a == "ban"))
async def ban_confirm(cb: CallbackQuery, callback_data: Menu):
    d = callback_data
    await show(cb, "🚫 مطمئنید این کاربر بن شود؟",
               kb([btn("✅ بله، بن شود", a="ban_ok", c=d.c, u=d.u, p=d.p)],
                  [btn("↩️ انصراف", a="mem", c=d.c, u=d.u, p=d.p)]))
    await cb.answer()


MEMBER_ACTIONS = {"warn", "clrw", "mute", "unmute", "ban_ok", "unban", "role"}


@router.callback_query(Menu.filter(F.a.in_(MEMBER_ACTIONS)))
async def member_action(cb: CallbackQuery, callback_data: Menu, session, bot: Bot, settings: Settings):
    d, actor = callback_data, cb.from_user
    chat, t = await session.get(Chat, d.c), await get_member(session, d.c, d.u)
    if not t:
        return await cb.answer("عضو پیدا نشد.", show_alert=True)
    viewer_role = await role_of(session, d.c, actor.id, settings.admin_ids)
    if t.user_id == actor.id and d.a != "role":
        return await cb.answer("روی خودتان نمی‌شود.", show_alert=True)
    if d.a != "role" and (t.user_id in settings.admin_ids or (t.role in STAFF_ROLES and viewer_role != "teacher")):
        return await cb.answer("⛔ اجازهٔ اقدام روی این مدیر را ندارید.", show_alert=True)

    msg = "انجام شد ✅"
    try:
        if d.a == "warn":
            msg = await moderation.add_warn(bot, session, chat, t, actor.id, actor.full_name, "دستی از پنل")
        elif d.a == "clrw":
            t.warns = 0
            await audit(session, d.c, actor.id, actor.full_name, "clrw", t.user_id)
            msg = "🧹 هشدارها صفر شد."
        elif d.a == "mute":
            minutes = int(d.v or chat.mute_minutes)
            await moderation.restrict(bot, d.c, t.user_id, minutes)
            await audit(session, d.c, actor.id, actor.full_name, "mute", t.user_id, fmt_minutes(minutes))
            msg = f"🔇 {fmt_minutes(minutes)} سکوت شد."
        elif d.a == "unmute":
            await moderation.unrestrict(bot, d.c, t.user_id)
            await audit(session, d.c, actor.id, actor.full_name, "unmute", t.user_id)
            msg = "🔊 سکوت برداشته شد."
        elif d.a == "ban_ok":
            await moderation.ban(bot, d.c, t.user_id)
            await audit(session, d.c, actor.id, actor.full_name, "ban", t.user_id)
            msg = "🚫 بن شد."
        elif d.a == "unban":
            await moderation.unban(bot, d.c, t.user_id)
            await audit(session, d.c, actor.id, actor.full_name, "unban", t.user_id)
            msg = "♻️ رفع بن شد."
        elif d.a == "role":
            if viewer_role != "teacher":
                return await cb.answer("فقط استاد می‌تواند نقش تغییر دهد.", show_alert=True)
            if d.v not in ROLE_NAME or t.user_id in settings.admin_ids:
                return await cb.answer("نقش نامعتبر.", show_alert=True)
            t.role = d.v
            await audit(session, d.c, actor.id, actor.full_name, "role", t.user_id, ROLE_NAME[d.v])
            msg = f"نقش: {ROLE_NAME[d.v]}"
    except TelegramAPIError as e:
        msg = f"❌ {e.message}"[:190]

    admin = viewer_role == "teacher"
    text, markup = member_view(chat, t, admin, d.p)
    await show(cb, text, markup)
    await cb.answer(msg[:190])


@router.callback_query(Menu.filter(F.a == "find"))
async def find(cb: CallbackQuery, callback_data: Menu, state: FSMContext):
    await state.set_state(Form.find)
    await state.update_data(chat_id=callback_data.c)
    await show(cb, "🔍 آیدی عددی یا @یوزرنیم را بفرستید:", kb([btn("❌ لغو", a="members", c=callback_data.c)]))
    await cb.answer()


@router.message(Form.find, F.text)
async def find_msg(m: Message, state: FSMContext, session, settings: Settings):
    c = (await state.get_data())["chat_id"]
    await state.clear()
    q = m.text.strip().lstrip("@")
    if q.isdigit():
        t = await get_member(session, c, int(q))
    else:
        t = await session.scalar(select(Member).where(Member.chat_id == c, func.lower(Member.username) == q.lower()))
    if not t:
        return await m.answer("❌ پیدا نشد (فقط افرادی که در گروه فعالیت داشته‌اند ثبت شده‌اند).",
                              reply_markup=kb([btn("🔙 اعضا", a="members", c=c)]))
    chat = await session.get(Chat, c)
    text, markup = member_view(chat, t, await can_admin(session, c, m.from_user.id, settings.admin_ids), 0)
    await m.answer(text, reply_markup=markup)


# ---------- اطلاعیه ----------
@router.callback_query(Menu.filter(F.a == "ann"))
async def ann(cb: CallbackQuery, callback_data: Menu, state: FSMContext):
    await state.set_state(Form.announce)
    await state.update_data(chat_id=callback_data.c)
    await show(cb, "📢 متن اطلاعیه را بفرستید.\nقالب‌بندی تلگرام (bold، لینک و …) حفظ می‌شود.",
               kb([btn("❌ لغو", a="home", c=callback_data.c)]))
    await cb.answer()


@router.message(Form.announce, F.text)
async def ann_text(m: Message, state: FSMContext):
    c = (await state.get_data())["chat_id"]
    await state.update_data(text=m.html_text)
    await state.set_state(None)
    await m.answer(f"👁 <b>پیش‌نمایش</b>\n\n{m.html_text}", reply_markup=kb(
        [btn("📤 ارسال", a="ann_go", c=c, v="0"), btn("📌 ارسال و پین", a="ann_go", c=c, v="1")],
        [btn("❌ لغو", a="home", c=c)]))


@router.callback_query(Menu.filter(F.a == "ann_go"))
async def ann_go(cb: CallbackQuery, callback_data: Menu, state: FSMContext, session, bot: Bot):
    d = callback_data
    text = (await state.get_data()).get("text")
    if not text:
        return await cb.answer("متنی برای ارسال نیست.", show_alert=True)
    try:
        sent = await bot.send_message(d.c, text)
        if d.v == "1":
            await bot.pin_chat_message(d.c, sent.message_id)
    except TelegramAPIError as e:
        return await cb.answer(f"❌ {e.message}"[:190], show_alert=True)
    await audit(session, d.c, cb.from_user.id, cb.from_user.full_name, "announce", None,
                "با پین" if d.v == "1" else "")
    await state.clear()
    await show(cb, "✅ اطلاعیه ارسال شد.", kb([btn("🔙 منو", a="home", c=d.c)]))
    await cb.answer()


# ---------- تکالیف ----------
@router.callback_query(Menu.filter(F.a == "asg"))
async def asg(cb: CallbackQuery, callback_data: Menu, session, state: FSMContext):
    await state.clear()
    text, markup = await assignments_view(session, await session.get(Chat, callback_data.c))
    await show(cb, text, markup)
    await cb.answer()


@router.callback_query(Menu.filter(F.a == "asgv"))
async def asgv(cb: CallbackQuery, callback_data: Menu, session):
    a = await session.get(Assignment, callback_data.u)
    if not a or a.chat_id != callback_data.c:
        return await cb.answer("پیدا نشد.", show_alert=True)
    text, markup = assignment_view(a)
    await show(cb, text, markup)
    await cb.answer()


@router.callback_query(Menu.filter(F.a == "asg_new"))
async def asg_new(cb: CallbackQuery, callback_data: Menu, state: FSMContext):
    await state.set_state(Form.a_title)
    await state.update_data(chat_id=callback_data.c)
    await show(cb, "📝 عنوان تکلیف را بفرستید:", kb([btn("❌ لغو", a="asg", c=callback_data.c)]))
    await cb.answer()


@router.message(Form.a_title, F.text)
async def asg_title(m: Message, state: FSMContext):
    await state.update_data(title=m.text.strip()[:200])
    await state.set_state(Form.a_due)
    await m.answer("🗓 مهلت تحویل (شمسی، وقت تهران):\nمثال: <code>1405/10/05 18:00</code>\n"
                   "اگر ساعت ننویسید، ۲۳:۵۹ در نظر گرفته می‌شود. لغو: /cancel")


@router.message(Form.a_due, F.text)
async def asg_due(m: Message, state: FSMContext, session):
    due = jparse(m.text)
    if due is None or due <= utcnow():
        return await m.answer("❌ تاریخ نامعتبر یا گذشته است. دوباره بفرستید، مثل <code>1405/10/05 18:00</code>")
    data = await state.get_data()
    a = Assignment(chat_id=data["chat_id"], title=data["title"], due_at=due, created_by=m.from_user.id)
    session.add(a)
    await session.flush()
    await audit(session, a.chat_id, m.from_user.id, m.from_user.full_name, "asg_new", None, a.title)
    await state.clear()
    text, markup = assignment_view(a)
    await m.answer("✅ ثبت شد. یادآوری خودکار ۲۴ ساعت و ۱ ساعت قبل از مهلت در گروه ارسال می‌شود.\n\n" + text,
                   reply_markup=markup)


@router.callback_query(Menu.filter(F.a == "asg_send"))
async def asg_send(cb: CallbackQuery, callback_data: Menu, session, bot: Bot):
    a = await session.get(Assignment, callback_data.u)
    if not a or a.chat_id != callback_data.c:
        return await cb.answer("پیدا نشد.", show_alert=True)
    try:
        await bot.send_message(a.chat_id, f"📝 <b>تکلیف: {esc(a.title)}</b>\n🗓 مهلت تحویل: {jfmt(a.due_at)}")
    except TelegramAPIError as e:
        return await cb.answer(f"❌ {e.message}"[:190], show_alert=True)
    await audit(session, a.chat_id, cb.from_user.id, cb.from_user.full_name, "asg_send", None, a.title)
    await cb.answer("📤 در گروه ارسال شد.")


@router.callback_query(Menu.filter(F.a == "asg_del"))
async def asg_del(cb: CallbackQuery, callback_data: Menu, session):
    d = callback_data
    a = await session.get(Assignment, d.u)
    if not a or a.chat_id != d.c:
        return await cb.answer("پیدا نشد.", show_alert=True)
    if d.v != "1":
        return await show(cb, f"🗑 تکلیف «{esc(a.title)}» حذف شود؟", kb(
            [btn("✅ حذف", a="asg_del", c=d.c, u=d.u, v="1")], [btn("↩️ انصراف", a="asgv", c=d.c, u=d.u)]))
    await audit(session, d.c, cb.from_user.id, cb.from_user.full_name, "asg_del", None, a.title)
    await session.delete(a)
    await session.flush()
    text, markup = await assignments_view(session, await session.get(Chat, d.c))
    await show(cb, text, markup)
    await cb.answer("🗑 حذف شد.")


# ---------- تنظیمات ----------
@router.callback_query(Menu.filter(F.a == "set"))
async def set_view(cb: CallbackQuery, callback_data: Menu, session):
    text, markup = settings_view(await session.get(Chat, callback_data.c))
    await show(cb, text, markup)
    await cb.answer()


MUTE_OPTIONS = [15, 60, 360, 1440, 10080]


@router.callback_query(Menu.filter(F.a == "setv"))
async def set_value(cb: CallbackQuery, callback_data: Menu, session, settings: Settings):
    d = callback_data
    if not await can_admin(session, d.c, cb.from_user.id, settings.admin_ids):
        return await cb.answer("⛔ فقط استاد می‌تواند تنظیمات را تغییر دهد.", show_alert=True)
    chat = await session.get(Chat, d.c)
    if d.v == "captcha":
        chat.captcha = not chat.captcha
    elif d.v == "links":
        chat.block_links = not chat.block_links
    elif d.v == "fwd":
        chat.block_forwards = not chat.block_forwards
    elif d.v == "warns+":
        chat.max_warns = min(10, chat.max_warns + 1)
    elif d.v == "warns-":
        chat.max_warns = max(1, chat.max_warns - 1)
    elif d.v == "mute":
        i = MUTE_OPTIONS.index(chat.mute_minutes) if chat.mute_minutes in MUTE_OPTIONS else -1
        chat.mute_minutes = MUTE_OPTIONS[(i + 1) % len(MUTE_OPTIONS)]
    await audit(session, d.c, cb.from_user.id, cb.from_user.full_name, "settings", None, d.v)
    text, markup = settings_view(chat)
    await show(cb, text, markup)
    await cb.answer("ذخیره شد ✅")
