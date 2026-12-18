"""Client Telegram bot — Phase 2.1: persistent reply keyboard + contextual options.

Free conversation goes through the ReAct agent; every agent reply gets a
contextual inline keyboard of quick actions. A persistent reply keyboard
(above the input bar) gives one-tap access to: booking, services, doctors,
my bookings.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import structlog
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from src.agent.core import AgentTurn, get_agent
from src.bots.booking_flow import (
    BookingState,
    get_state,
    load_doctors,
    load_services,
    reset_state,
    valid_email,
    valid_phone,
)
from src.bots.budget import get_budget
from src.config import get_settings
from src.knowledge.db import get_session_factory, init_db, seed_fake_data
from src.knowledge.models import Booking, BookingStatus, ChatMessage, Service

log = structlog.get_logger()

# ---------------------------------------------------------------------------
# Persistent reply keyboard (attached to the message input bar)
# ---------------------------------------------------------------------------

BTN_BOOK = "📅 حجز موعد"
BTN_SERVICES = "🦷 الخدمات والأسعار"
BTN_DOCTORS = "👨‍⚕️ الأطباء"
BTN_MY = "🕐 مواعيدي"
BTN_HELP = "💬 اسألني"

MAIN_REPLY_KB = ReplyKeyboardMarkup(
    [
        [KeyboardButton(BTN_BOOK), KeyboardButton(BTN_SERVICES)],
        [KeyboardButton(BTN_DOCTORS), KeyboardButton(BTN_MY)],
    ],
    resize_keyboard=True,
    is_persistent=True,
    input_field_placeholder="اكتب سؤالك… أو استخدم الأزرار 👇",
)


# ---------------------------------------------------------------------------
# Contextual inline keyboard appended after every agent reply
# ---------------------------------------------------------------------------


def contextual_keyboard(reply_text: str) -> InlineKeyboardMarkup:
    """Build 1-3 rows of quick actions based on what the agent just said."""
    rows: list[list[InlineKeyboardButton]] = []
    t = reply_text

    # If the reply mentions a specific service, offer to book it directly
    services_hint = [
        ("تنظيف", "book_svc:تنظيف وتلميع"),
        ("حشو", "book_svc:حشو"),
        ("خلع", "book_svc:خلع"),
        ("تقويم", "book_svc:تقويم (قسط شهري)"),
        ("تبييض", "book_svc:تبييض"),
        ("كشف", "book_svc:كشف"),
    ]
    offered: set[str] = set()
    for kw, cb in services_hint:
        if kw in t and cb.split(":")[1] not in offered:
            offered.add(cb.split(":")[1])
            rows.append([InlineKeyboardButton(f"📅 احجز {kw}", callback_data=cb)])
            if len(rows) >= 1:
                break

    rows.append(
        [
            InlineKeyboardButton("📅 احجز موعد", callback_data="book_start"),
            InlineKeyboardButton("🦷 الأسعار", callback_data="show_services"),
        ]
    )
    return InlineKeyboardMarkup(rows[:2])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def save_message(telegram_id: int, role: str, content: str, booking_id: str | None = None) -> None:
    factory = get_session_factory()
    async with factory() as session:
        session.add(
            ChatMessage(telegram_id=telegram_id, role=role, content=content[:4000], booking_id=booking_id)
        )
        await session.commit()


async def notify_secretary(
    booking: Booking, service_name: str, text_override: str | None = None
) -> None:
    """Push a pending-booking notification to the secretary bot chats."""
    s = get_settings()
    text = text_override or (
        "🔔 طلب حجز جديد\n\n"
        f"🆔 {booking.id}\n"
        f"👤 {booking.client_name}\n"
        f"📧 {booking.client_email}\n"
        f"📱 {booking.client_phone}\n"
        f"🦷 الخدمة: {service_name}\n"
        f"🕐 {booking.slot_start.strftime('%Y-%m-%d %H:%M')}\n"
        + (f"📝 {booking.notes}" if booking.notes else "")
    )
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ موافقة", callback_data=f"sec_approve:{booking.id}"),
                InlineKeyboardButton("❌ رفض", callback_data=f"sec_reject:{booking.id}"),
            ],
            [InlineKeyboardButton("🔄 اقتراح وقت بديل", callback_data=f"sec_counter:{booking.id}")],
        ]
    )
    import httpx

    for chat_id in s.secretary_ids:
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                await client.post(
                    f"https://api.telegram.org/bot{s.secretary_bot_token}/sendMessage",
                    json={"chat_id": chat_id, "text": text, "reply_markup": kb.to_dict()},
                )
        except Exception as e:  # noqa: BLE001
            log.error("secretary_notify_failed", chat_id=chat_id, error=str(e)[:120])


async def create_pending_booking(st: BookingState, tg_id: int) -> Booking:
    factory = get_session_factory()
    async with factory() as session:
        start = datetime.fromisoformat(st.slot_start)
        # duration from the chosen service, never a zero-length appointment
        duration = get_settings().booking_slot_minutes
        if st.service_id:
            from sqlalchemy import select

            svc = (
                await session.execute(
                    select(Service).where(Service.id == st.service_id)
                )
            ).scalar_one_or_none()
            if svc and svc.duration_minutes:
                duration = svc.duration_minutes
        b = Booking(
            status=BookingStatus.PENDING_SECRETARY,
            client_telegram_id=tg_id,
            client_name=st.client_name,
            client_email=st.client_email,
            client_phone=st.client_phone,
            doctor_id=st.doctor_id,
            service_id=st.service_id,
            slot_start=start,
            slot_end=start + timedelta(minutes=duration),
            notes="",
        )
        session.add(b)
        await session.commit()
        await session.refresh(b)
        return b


async def respond_to_counter(booking_id: str, tg_id: int, accept: bool) -> tuple[bool, str]:
    """Client answers a secretary counter-offer.

    accept  → booking returns to pending so the secretary can confirm it.
    decline → booking is cancelled and the secretary is notified.
    """
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        b = (
            await session.execute(select(Booking).where(Booking.id == booking_id))
        ).scalar_one_or_none()
        if not b:
            return False, "الطلب غير موجود."
        if b.client_telegram_id != tg_id:
            return False, "لا يمكنك الرد على طلب غيرك."
        if b.status != BookingStatus.COUNTER_OFFERED:
            return False, "هذا الطلب ما عادش في حالة انتظار ردك."
        if accept:
            b.status = BookingStatus.PENDING_SECRETARY
            b.secretary_note = (b.secretary_note or "") + f" client_accepted:{b.slot_start.isoformat()}"
        else:
            b.status = BookingStatus.CANCELLED
            b.secretary_note = (b.secretary_note or "") + " client_declined"
        await session.commit()
        when = b.slot_start.strftime("%Y-%m-%d %H:%M")
    if accept:
        await notify_secretary(
            b, "", text_override=f"✅ العميل وافق على الوقت البديل\n🆔 {b.id}\n🕐 {when}"
        )
        return True, f"تمام ✅ {when} — رجعنا للسكرتيرة للتأكيد النهائي."
    await notify_secretary(
        b, "", text_override=f"❌ العميل رفض الوقت البديل\n🆔 {b.id}\n🕐 {when}"
    )
    return True, f"تم إلغاء الطلب {b.id}. اضغط «📅 حجز موعد» لاختيار وقت آخر."


# ---------------------------------------------------------------------------
# Menu actions (shared by reply-keyboard texts and commands)
# ---------------------------------------------------------------------------


async def start_booking(update: Update, tg_id: int) -> None:
    st = reset_state(tg_id)
    st.stage = "choose_service"
    services = await load_services()
    if not services:
        await update.effective_message.reply_text("عذرًا، لا خدمات متاحة حاليًا. حاول لاحقًا.")
        st.stage = "idle"
        return
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(f"{s['name']} — {int(s['price'])}ج", callback_data=f"svc:{s['id']}")]
            for s in services
        ]
    )
    await update.effective_message.reply_text("خطوة 1 من 5: اختر الخدمة 🦷", reply_markup=kb)


async def show_services(update: Update) -> None:
    services = await load_services()
    if not services:
        await update.effective_message.reply_text("لا خدمات متاحة حاليًا.")
        return
    lines = "\n".join(f"• {s['name']}: {int(s['price'])} جنيه" for s in services)
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(f"📅 احجز {s['name']}", callback_data=f"svc:{s['id']}"),
            ]
            for s in services[:6]
        ]
    )
    await update.effective_message.reply_text(
        f"🦷 خدماتنا وأسعارنا:\n{lines}\n\nاختر خدمة للحجز مباشرة 👇", reply_markup=kb
    )


async def show_doctors(update: Update) -> None:
    doctors = await load_doctors()
    if not doctors:
        await update.effective_message.reply_text("لا أطباء متاحين حاليًا.")
        return
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(f"📅 احجز مع {d['name']}", callback_data=f"doc:{d['id']}")] for d in doctors]
    )
    text = "👨‍⚕️ أطباؤنا:\n" + "\n".join(f"• {d['name']} — {d['specialty']}" for d in doctors)
    await update.effective_message.reply_text(text + "\n\nاختر دكتورًا للحجز 👇", reply_markup=kb)


async def show_my_bookings(update: Update, tg_id: int) -> None:
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        rows = (
            (
                await session.execute(
                    select(Booking)
                    .where(Booking.client_telegram_id == tg_id)
                    .order_by(Booking.created_at.desc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )
    if not rows:
        await update.effective_message.reply_text(
            "لا مواعيد لك بعد — اضغط «📅 حجز موعد» للبدء!"
        )
        return
    status_ar = {
        BookingStatus.PENDING_SECRETARY: "⏳ بانتظار موافقة السكرتيرة",
        BookingStatus.APPROVED: "✅ مؤكد",
        BookingStatus.REJECTED: "❌ مرفوض",
        BookingStatus.COUNTER_OFFERED: "🔄 وقت بديل مقترح",
        BookingStatus.CANCELLED: "🚫 ملغي",
        BookingStatus.COMPLETED: "✔️ منتهي",
    }
    lines = []
    for b in rows:
        when = b.slot_start.strftime("%Y-%m-%d %H:%M")
        lines.append(f"🆔 {b.id}\n   🕐 {when}\n   {status_ar.get(b.status, b.status.value)}")
    await update.effective_message.reply_text("🕐 مواعيدك:\n\n" + "\n\n".join(lines))


# ---------------------------------------------------------------------------
# /start, /cancel, /book
# ---------------------------------------------------------------------------


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "أهلًا بك في عيادة الأسنان! 🦷\n\n"
        "استخدم الأزرار اللي تحت 👇 أو اكتب سؤالك مباشرة:\n"
        "• «عندي ألم في سن» — أساعدك فورًا\n"
        "• «كم سعر التبييض؟» — الأسعار الحقيقية\n"
        "• «مين دكتور التقويم؟» — أرشح لك",
        reply_markup=MAIN_REPLY_KB,
    )


async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_user:
        return
    reset_state(update.effective_user.id)
    await update.effective_message.reply_text(
        "تم الإلغاء ✅ — تقدر تبدأ من جديد في أي وقت.", reply_markup=MAIN_REPLY_KB
    )


async def cmd_book(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_user:
        return
    await start_booking(update, update.effective_user.id)


# ---------------------------------------------------------------------------
# Inline keyboard callbacks (client side)
# ---------------------------------------------------------------------------


async def on_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not q or not q.message or not update.effective_user:
        return
    tg_id = update.effective_user.id
    data = q.data or ""
    await q.answer()

    st = get_state(tg_id)

    # --- menu buttons ---
    if data == "book_start":
        await start_booking(update, tg_id)
        return
    if data == "show_services":
        await show_services(update)
        return
    if data == "free_chat_hint":
        await q.message.reply_text("اكتب سؤالك هنا مباشرة وسأجيبك 👇", reply_markup=MAIN_REPLY_KB)
        return

    # --- contextual: book a specific service by name ---
    if data.startswith("book_svc:"):
        svc_name = data.split(":", 1)[1]
        services = await load_services()
        svc = next((s for s in services if s["name"] == svc_name), None)
        if svc:
            st2 = reset_state(tg_id)
            st2.service_id, st2.service_name = svc["id"], svc["name"]
            st2.stage = "choose_doctor"
            doctors = await load_doctors()
            kb = InlineKeyboardMarkup(
                [[InlineKeyboardButton(d["name"], callback_data=f"doc:{d['id']}")] for d in doctors]
            )
            await q.message.reply_text(
                f"اخترت: {svc['name']} ✅\nخطوة 2 من 5: اختر الدكتور 👨‍⚕️", reply_markup=kb
            )
        else:
            await q.message.reply_text("الخدمة غير متاحة — اضغط «📅 حجز موعد».")
        return

    # --- booking flow ---
    if data.startswith("svc:"):
        sid = data.split(":", 1)[1]
        services = await load_services()
        svc = next((s for s in services if s["id"] == sid), None)
        if not svc:
            await q.message.reply_text("الخدمة غير متاحة — جرّب من جديد.")
            return
        st.service_id, st.service_name = sid, svc["name"]
        st.stage = "choose_doctor"
        doctors = await load_doctors()
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton(d["name"], callback_data=f"doc:{d['id']}")] for d in doctors]
        )
        await q.message.reply_text(
            f"اخترت: {svc['name']} ✅\nخطوة 2 من 5: اختر الدكتور 👨‍⚕️", reply_markup=kb
        )

    elif data.startswith("doc:"):
        did = data.split(":", 1)[1]
        doctors = await load_doctors()
        doc = next((d for d in doctors if d["id"] == did), None)
        if not doc:
            await q.message.reply_text("الدكتور غير متاح — جرّب من جديد.")
            return
        st.doctor_id, st.doctor_name = did, doc["name"]
        st.extra["calendar_id"] = doc.get("calendar_id", "")
        st.stage = "choose_slot"
        await q.message.reply_text(f"اخترت: {doc['name']} ✅\nخطوة 3 من 5: جاري جلب الأوقات المتاحة...")
        try:
            from src.calendar_int.google_calendar import get_calendar_client

            slots = await get_calendar_client().aget_available_slots(
                days_ahead=7, max_slots=8, calendar_id=st.extra.get("calendar_id")
            )
        except Exception:  # noqa: BLE001
            await q.message.reply_text("تعذر جلب المواعيد حاليًا — حاول بعد قليل.")
            return
        if not slots:
            await q.message.reply_text("لا مواعيد متاحة خلال أسبوع — جرّب لاحقًا.")
            return
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton(s.label_ar(), callback_data=f"slot:{s.start.isoformat()}")]
                for s in slots
            ]
        )
        await q.message.reply_text("الأوقات المتاحة 👇", reply_markup=kb)

    elif data.startswith("slot:"):
        iso = data.split(":", 1)[1]
        st.slot_start = iso
        try:
            dt = datetime.fromisoformat(iso)
            days = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
            st.slot_label = f"{days[dt.weekday()]} {dt.strftime('%Y-%m-%d %I:%M %p')}"
        except ValueError:
            st.slot_label = iso
        st.stage = "ask_name"
        await q.message.reply_text(f"اخترت: {st.slot_label} ✅\nخطوة 4 من 5: اكتب اسمك الكامل:")

    elif data.startswith("confirm_yes:"):
        st2 = get_state(tg_id)
        if st2.stage != "confirm":
            await q.message.reply_text("انتهت صلاحية هذا الطلب — اكتب /book للحجز من جديد.")
            return
        # Re-check the slot is still free (on the chosen doctor's calendar)
        try:
            from datetime import datetime as _dt

            from src.calendar_int.google_calendar import get_calendar_client

            slot_dt = _dt.fromisoformat(st2.slot_start)
            if not await get_calendar_client().ais_slot_available(
                slot_dt, calendar_id=st2.extra.get("calendar_id")
            ):
                await q.message.reply_text(
                    "عذرًا، هذا الوقت حُجز للتو 😔 — اضغط «📅 حجز موعد» لاختيار وقت آخر."
                )
                reset_state(tg_id)
                return
        except FileNotFoundError:
            pass  # calendar not configured (tests)
        except Exception as e:  # noqa: BLE001 — degrade gracefully, still create pending
            log.warning("slot_recheck_failed", booking_check=str(e)[:120])
        booking = await create_pending_booking(st2, tg_id)
        await save_message(tg_id, "assistant", f"booking_created:{booking.id}", booking_id=booking.id)
        await notify_secretary(booking, st2.service_name)
        await q.message.reply_text(
            "🎉 تم إرسال طلب الحجز!\n\n"
            "📩 السكرتيرة ستراجع الطلب وتتواصل معك قريبًا للتأكيد.\n"
            "ستصلك رسالة هنا فور الموافقة.\n\n"
            f"رقم الطلب: {booking.id}",
            reply_markup=MAIN_REPLY_KB,
        )
        reset_state(tg_id)

    elif data.startswith("confirm_no:"):
        reset_state(tg_id)
        await q.message.reply_text("تم الإلغاء. اضغط «📅 حجز موعد» للبداية من جديد.", reply_markup=MAIN_REPLY_KB)

    # --- response to a secretary counter-offer ---
    elif data.startswith("co_accept:"):
        booking_id = data.split(":", 1)[1]
        ok, msg = await respond_to_counter(booking_id, tg_id, accept=True)
        await q.message.reply_text(msg, reply_markup=MAIN_REPLY_KB)

    elif data.startswith("co_decline:"):
        booking_id = data.split(":", 1)[1]
        ok, msg = await respond_to_counter(booking_id, tg_id, accept=False)
        await q.message.reply_text(msg, reply_markup=MAIN_REPLY_KB)


# ---------------------------------------------------------------------------
# Text handler — reply-keyboard menu texts, booking flow input, free chat
# ---------------------------------------------------------------------------


async def handle_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text or not update.effective_user:
        return
    tg_id = update.effective_user.id
    text = update.message.text.strip()
    st = get_state(tg_id)

    await save_message(tg_id, "user", text)

    # ---- persistent menu buttons (reply keyboard) ----
    if st.stage in ("idle", "booked", "confirm") or st.stage == "idle":
        if text == BTN_BOOK:
            await start_booking(update, tg_id)
            return
        if text == BTN_SERVICES:
            await show_services(update)
            return
        if text == BTN_DOCTORS:
            await show_doctors(update)
            return
        if text == BTN_MY:
            await show_my_bookings(update, tg_id)
            return

    # ---- guided flow stages ----
    if st.stage == "ask_name":
        if len(text) < 3:
            await update.effective_message.reply_text("الاسم قصير جدًا — اكتب اسمك الكامل:")
            return
        st.client_name = text
        st.stage = "ask_email"
        await update.effective_message.reply_text(f"تشرفنا يا {st.client_name} ✅\nاكتب بريدك الإلكتروني:")
        return

    if st.stage == "ask_email":
        if not valid_email(text):
            await update.effective_message.reply_text(
                "الإيميل غير صالح — مثال: name@gmail.com\nاكتبه مرة أخرى:"
            )
            return
        st.client_email = text
        st.stage = "ask_phone"
        await update.effective_message.reply_text("تم ✅\nاكتب رقم هاتفك (مثال: 01012345678):")
        return

    if st.stage == "ask_phone":
        if not valid_phone(text):
            await update.effective_message.reply_text("الرقم غير صالح — 8 أرقام على الأقل. اكتبه مرة أخرى:")
            return
        st.client_phone = text
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ تأكيد الحجز", callback_data="confirm_yes:go"),
                    InlineKeyboardButton("❌ إلغاء", callback_data="confirm_no:x"),
                ]
            ]
        )
        await update.effective_message.reply_text(
            "خطوة 5 من 5 — راجع بياناتك:\n\n"
            f"🦷 الخدمة: {st.service_name}\n"
            f"👨‍⚕️ الدكتور: {st.doctor_name}\n"
            f"🕐 الموعد: {st.slot_label}\n"
            f"👤 الاسم: {st.client_name}\n"
            f"📧 الإيميل: {st.client_email}\n"
            f"📱 الهاتف: {st.client_phone}\n\n"
            "كل شيء صحيح؟",
            reply_markup=kb,
        )
        st.stage = "confirm"
        return

    # ---- free chat via agent (with contextual options) ----
    # Rate limit + cost cap are enforced HERE, not just declared in config.
    if not get_budget().allow_turn(tg_id):
        await update.effective_message.reply_text(
            "وصلت للحد الأقصى من الرسائل دلوقتي ⏳ — استنى دقيقة أو اتصل بالعيادة مباشرة."
        )
        return
    if get_budget().spent_today_usd() >= get_settings().max_cost_usd_per_day:
        await update.effective_message.reply_text(
            "خدمة الردود الآلية متوقفة مؤقتًا (تجاوزت الميزانية اليومية). اتصل بالعيادة مباشرة."
        )
        return
    agent = get_agent()
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        rows = (
            (
                await session.execute(
                    select(ChatMessage)
                    .where(ChatMessage.telegram_id == tg_id)
                    .order_by(ChatMessage.created_at.desc())
                    .limit(16)
                )
            )
            .scalars()
            .all()
        )
        rows.reverse()
        history = [{"role": r.role, "content": r.content} for r in rows]
    if not history or history[-1].get("content") != text:
        history.append({"role": "user", "content": text})

    result = await agent.run(
        AgentTurn(messages=history, client_name=update.effective_user.first_name or "")
    )
    get_budget().record_turn(tg_id, result.cost_usd)
    get_budget().prune()
    await update.effective_message.reply_text(result.reply, reply_markup=contextual_keyboard(result.reply))
    await save_message(tg_id, "assistant", result.reply)
    log.info(
        "client_turn",
        telegram_id=tg_id,
        stop_reason=result.stop_reason,
        steps=result.steps_used,
        cost_usd=result.cost_usd,
        latency_s=result.latency_s,
    )


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("client_bot_error", error=str(context.error)[:300])


def main() -> None:
    s = get_settings()

    async def on_init(app: Application) -> None:
        await init_db()
        await seed_fake_data()

    app = Application.builder().token(s.client_bot_token).post_init(on_init).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(CommandHandler("book", cmd_book))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_error_handler(on_error)

    log.info("client_bot_starting", mode="polling")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
