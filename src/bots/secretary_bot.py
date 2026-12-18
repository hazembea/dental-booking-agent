"""Secretary Telegram bot — approve / reject / counter-offer pending bookings.

On approve: Google Calendar event created + SendGrid confirmation email to client.
Only chat IDs in SECRETARY_CHAT_IDS / MANAGER_CHAT_IDS may act.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import structlog
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from src.config import get_settings
from src.knowledge.db import get_session_factory, init_db, seed_fake_data
from src.knowledge.models import Booking, BookingStatus, Doctor, Service

log = structlog.get_logger()

# ---------------------------------------------------------------------------
# auth
# ---------------------------------------------------------------------------


def is_authorized(tg_id: int) -> bool:
    s = get_settings()
    return tg_id in s.secretary_ids or tg_id in s.manager_ids


async def deny(update: Update) -> None:
    if update.effective_message:
        await update.effective_message.reply_text("⛔ غير مصرح لك بهذا الإجراء.")


# ---------------------------------------------------------------------------
# booking helpers
# ---------------------------------------------------------------------------


async def load_booking(booking_id: str) -> Booking | None:
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        return (
            await session.execute(select(Booking).where(Booking.id == booking_id))
        ).scalar_one_or_none()


async def update_booking(booking_id: str, **fields) -> None:
    factory = get_session_factory()
    async with factory() as session:
        from sqlalchemy import select

        b = (
            await session.execute(select(Booking).where(Booking.id == booking_id))
        ).scalar_one_or_none()
        if not b:
            return
        for k, v in fields.items():
            setattr(b, k, v)
        await session.commit()


async def doctor_calendar_for(booking: Booking) -> str:
    """This booking's doctor calendar (empty string = clinic fallback)."""
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        doc = (
            await session.execute(select(Doctor).where(Doctor.id == booking.doctor_id))
        ).scalar_one_or_none()
    return (doc.google_calendar_id or "") if doc else ""


async def duration_for(booking: Booking) -> int:
    """Service duration for this booking, with a safe default."""
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        svc = (
            await session.execute(select(Service).where(Service.id == booking.service_id))
        ).scalar_one_or_none()
    return svc.duration_minutes if svc and svc.duration_minutes else 30


async def approve_booking(booking: Booking) -> tuple[bool, str]:
    """Create calendar event + send email. Returns (ok, message)."""
    from src.calendar_int.google_calendar import get_calendar_client
    from src.email_srv.sendgrid_client import send_confirmation

    factory = get_session_factory()
    async with factory() as session:
        from sqlalchemy import select

        svc = (
            await session.execute(select(Service).where(Service.id == booking.service_id))
        ).scalar_one_or_none()
        doc = (
            await session.execute(select(Doctor).where(Doctor.id == booking.doctor_id))
        ).scalar_one_or_none()
    svc_name = svc.name_ar if svc else "موعد عيادة"
    duration = svc.duration_minutes if svc else 30
    doctor_cal = (doc.google_calendar_id or "") if doc else ""

    # 1) calendar events — on the doctor's calendar + a copy on the manager's
    desc = (
        f"Booking {booking.id}\nClient: {booking.client_name}\n"
        f"Phone: {booking.client_phone}\nEmail: {booking.client_email}\n"
        f"Doctor: {doc.name_ar if doc else '?'}"
    )
    try:
        event_id = await get_calendar_client().acreate_event(
            summary=f"{svc_name} — {booking.client_name}",
            description=desc,
            start=booking.slot_start,
            duration_min=duration,
            calendar_id=doctor_cal,
        )
        # manager copy (aggregate view of ALL doctors) — best effort
        try:
            await get_calendar_client().acreate_event(
                summary=f"{svc_name} — {booking.client_name} ({doc.name_ar if doc else '?'})",
                description=desc,
                start=booking.slot_start,
                duration_min=duration,
                calendar_id=get_settings().google_calendar_id_manager,
            )
        except Exception:  # noqa: BLE001
            log.warning("manager_event_copy_failed", booking=booking.id)
    except Exception as e:  # noqa: BLE001
        log.error("calendar_create_failed", booking=booking.id, error=str(e)[:150])
        return False, "فشل إنشاء الحدث في التقويم — لم تتم الموافقة."

    # 2) confirmation email
    email_ok, email_msg = send_confirmation(
        to_email=booking.client_email,
        client_name=booking.client_name,
        service_name=svc_name,
        slot_start=booking.slot_start,
        booking_id=booking.id,
    )

    await update_booking(
        booking.id,
        status=BookingStatus.APPROVED,
        google_event_id=event_id,
        confirmation_email_sent=email_ok,
        decided_by="secretary_bot",
        decided_at=datetime.now(),
    )
    msg = (
        "✅ تمت الموافقة:\n"
        f"📅 حدث التقويم: {event_id[:12]}…\n"
        + ("📧 إيميل التأكيد أُرسل للعميل" if email_ok else f"⚠️ الإيميل فشل: {email_msg}")
    )
    return True, msg


async def notify_client(telegram_id: int, text: str, reply_markup=None) -> None:
    import httpx

    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            payload = {"chat_id": telegram_id, "text": text}
            if reply_markup is not None:
                payload["reply_markup"] = reply_markup.to_dict()
            await client.post(
                f"https://api.telegram.org/bot{s.client_bot_token}/sendMessage",
                json=payload,
            )
    except Exception as e:  # noqa: BLE001
        log.error("client_notify_failed", telegram_id=telegram_id, error=str(e)[:120])


# ---------------------------------------------------------------------------
# commands + callbacks
# ---------------------------------------------------------------------------


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_user or not is_authorized(update.effective_user.id):
        await deny(update)
        return
    await update.effective_message.reply_text(
        "بوت السكرتيرة 🩺\n"
        "ستصلك إشعارات الحجوزات المعلقة هنا مع أزرار:\n"
        "✅ موافقة — تنشئ الحدث وترسل إيميل التأكيد\n"
        "❌ رفض — يبلغ العميل بالرفض\n"
        "🔄 وقت بديل — اقترح وقتًا آخر للعميل\n\n"
        "الأوامر: /pending لعرض الحجوزات المعلقة\n"
        "ويمكن الموافقة/الرفض أيضًا على الحجوزات ذات الوقت البديل المقترح."
    )


async def cmd_pending(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_user or not is_authorized(update.effective_user.id):
        await deny(update)
        return
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        rows = (
            (
                await session.execute(
                    select(Booking)
                    .where(
                        Booking.status.in_(
                            [BookingStatus.PENDING_SECRETARY, BookingStatus.COUNTER_OFFERED]
                        )
                    )
                    .order_by(Booking.created_at.desc())
                    .limit(20)
                )
            )
            .scalars()
            .all()
        )
    if not rows:
        await update.effective_message.reply_text("لا حجوزات معلقة حاليًا ✅")
        return
    for b in rows:
        state = (
            "⏳ جديدة"
            if b.status == BookingStatus.PENDING_SECRETARY
            else "🔄 رُدّ عليها بموافقة الوقت البديل"
        )
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ موافقة", callback_data=f"sec_approve:{b.id}"),
                    InlineKeyboardButton("❌ رفض", callback_data=f"sec_reject:{b.id}"),
                ],
                [InlineKeyboardButton("🔄 وقت بديل", callback_data=f"sec_counter:{b.id}")],
            ]
        )
        await update.effective_message.reply_text(
            f"🆔 {b.id} ({state})\n👤 {b.client_name}\n📧 {b.client_email}\n📱 {b.client_phone}\n"
            f"🕐 {b.slot_start.strftime('%Y-%m-%d %H:%M')}",
            reply_markup=kb,
        )


async def on_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not q or not update.effective_user or not q.data:
        return
    if not is_authorized(update.effective_user.id):
        await q.answer("غير مصرح", show_alert=True)
        return
    await q.answer()
    action, _, booking_id = q.data.partition(":")

    booking = await load_booking(booking_id)
    if not booking:
        await q.edit_message_text(f"الطلب {booking_id} غير موجود.")
        return
    # A counter-offer is not a dead end — it can still be approved or rejected.
    if booking.status not in (
        BookingStatus.PENDING_SECRETARY,
        BookingStatus.COUNTER_OFFERED,
    ):
        await q.edit_message_text(
            f"الطلب {booking_id} حالته {booking.status.value} — لا يمكن التعديل."
        )
        return

    if action == "sec_approve":
        ok, msg = await approve_booking(booking)
        await q.edit_message_text(f"🆔 {booking.id}\n{msg}")
        if ok:
            await notify_client(
                booking.client_telegram_id,
                f"✅ تم تأكيد حجزك!\n\n🆔 {booking.id}\n"
                f"🕐 {booking.slot_start.strftime('%Y-%m-%d %H:%M')}",
            )
    elif action == "sec_reject":
        await update_booking(booking.id, status=BookingStatus.REJECTED, decided_by="secretary_bot")
        await q.edit_message_text(f"🆔 {booking.id}\n❌ تم الرفض.")
        await notify_client(
            booking.client_telegram_id,
            f"نأسف، لم يتم تأكيد حجزك ({booking.id}).\nيمكنك المحاولة بوقت آخر عبر /book",
        )
    elif action == "sec_counter":
        await q.edit_message_text(
            f"🆔 {booking.id}\n🔄 لاقتراح وقت بديل: اكتب\n"
            f"`counter {booking.id} YYYY-MM-DD HH:MM`\nمثال: `counter {booking.id} 2026-12-20 14:00`",
            parse_mode="Markdown",
        )


async def handle_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    if not is_authorized(update.effective_user.id):
        await deny(update)
        return
    text = update.message.text.strip()
    if text.lower().startswith("counter "):
        parts = text.split(maxsplit=3)
        if len(parts) < 3:
            await update.effective_message.reply_text(
                "الصيغة: counter <booking_id> <YYYY-MM-DD HH:MM>"
            )
            return
        _, booking_id, when = parts[0], parts[1], parts[2] + (
            " " + parts[3] if len(parts) > 3 else ""
        )
        booking = await load_booking(booking_id)
        if not booking or booking.status not in (
            BookingStatus.PENDING_SECRETARY,
            BookingStatus.COUNTER_OFFERED,
        ):
            await update.effective_message.reply_text("الطلب غير موجود أو ليس معلقًا.")
            return
        try:
            new_dt = datetime.strptime(when, "%Y-%m-%d %H:%M")
        except ValueError:
            await update.effective_message.reply_text(
                "التاريخ غير صالح — استخدم YYYY-MM-DD HH:MM"
            )
            return
        from src.calendar_int.google_calendar import get_calendar_client

        # availability must be checked on THIS doctor's calendar (fallback: clinic)
        if not await get_calendar_client().ais_slot_available(
            new_dt, calendar_id=await doctor_calendar_for(booking)
        ):
            await update.effective_message.reply_text("هذا الوقت غير متاح في التقويم — اختر آخر.")
            return
        await update_booking(
            booking.id,
            slot_start=new_dt,
            slot_end=new_dt + timedelta(minutes=await duration_for(booking)),
            status=BookingStatus.COUNTER_OFFERED,
            secretary_note=f"counter_offered_to:{new_dt.isoformat()}",
        )
        await update.effective_message.reply_text(
            f"تم اقتراح {new_dt.strftime('%Y-%m-%d %H:%M')} للعميل ✅"
        )
        await notify_client(
            booking.client_telegram_id,
            f"🔄 السكرتيرة تقترح وقتًا بديلًا لحجزك: {new_dt.strftime('%Y-%m-%d %H:%M')}\n"
            "هل الوقت البديل يناسبك؟",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "✅ موافق", callback_data=f"co_accept:{booking.id}"
                        ),
                        InlineKeyboardButton(
                            "❌ لا يناسبني", callback_data=f"co_decline:{booking.id}"
                        ),
                    ]
                ]
            ),
        )
        return
    await update.effective_message.reply_text("اكتب /pending لعرض الحجوزات المعلقة.")


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("secretary_bot_error", error=str(context.error)[:300])


def main() -> None:
    s = get_settings()

    async def on_init(app: Application) -> None:
        await init_db()
        await seed_fake_data()

    app = (
        Application.builder()
        .token(s.secretary_bot_token)
        .post_init(on_init)
        .build()
    )
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("pending", cmd_pending))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_error_handler(on_error)

    log.info("secretary_bot_starting", mode="polling")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
