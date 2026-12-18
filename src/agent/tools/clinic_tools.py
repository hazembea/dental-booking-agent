"""Clinic tools — knowledge search, slots, booking creation, doctor info."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from src.agent.tools.registry import Tool, ToolRegistry, ToolResult
from src.knowledge.db import get_session_factory
from src.knowledge.models import FAQ, Booking, BookingStatus, Doctor, Service

# ---------------------------------------------------------------------------
# Demo slot generation (Phase 1 — replaced by Google Calendar read in Phase 2)
# ---------------------------------------------------------------------------

WORK_START = 9
WORK_END = 21
SLOT_MIN = 30


def _generate_demo_slots(doctor_id: str, days_ahead: int = 5) -> list[dict[str, Any]]:
    """Deterministic pseudo-slots for demo. Will be replaced by Google Calendar."""
    slots: list[dict[str, Any]] = []
    base = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    for day in range(1, days_ahead + 1):
        for hour in range(WORK_START, WORK_END, 2):
            start = base + timedelta(days=day, hours=hour)
            # pseudo-random but stable: skip slots where day+hour+doctor is divisible by 3
            seed = (day * 31 + hour * 7 + sum(ord(c) for c in doctor_id)) % 5
            if seed != 0:
                slots.append(
                    {
                        "start": start.isoformat(),
                        "end": (start + timedelta(minutes=SLOT_MIN)).isoformat(),
                        "label": start.strftime("%A %H:%M"),
                    }
                )
    return slots[:12]


# ---------------------------------------------------------------------------
# Arabic-aware text matching
# ---------------------------------------------------------------------------

_AR_NORMALIZE = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ة": "ه",
        "ى": "ي",
        "ؤ": "و",
        "ئ": "ي",
        "\u064b": "",
        "\u064c": "",
        "\u064d": "",
        "\u064e": "",
        "\u064f": "",
        "\u0650": "",
        "\u0651": "",
        "\u0652": "",
    }
)
_STOPWORDS = {"سعر", "اسعار", "كم", "عندكم", "في", "ال", "من", "مين", "متى", "ممكن", "عايز", "عاوز"}


def _norm(text: str) -> str:
    return text.lower().translate(_AR_NORMALIZE)


_SYNONYMS: dict[str, set[str]] = {
    "سن": {"سن", "اسنان", "سنان", "ضرس"},
    "اسنان": {"اسنان", "سن", "سنان", "ضرس"},
    "سنان": {"سنان", "اسنان", "سن"},
    "ضرس": {"ضرس", "سن", "اسنان"},
    "تنظيف": {"تنظيف", "تلميع", "جير"},
    "تلميع": {"تلميع", "تنظيف"},
    "تبييض": {"تبييض", "تبيض"},
    "حشو": {"حشو", "حشوه", "حشوة"},
    "خلع": {"خلع", "قلع"},
    "تقويم": {"تقويم", "اسلاك", "برackets"},
    "كشف": {"كشف", "فحص", "استشاره"},
    "الم": {"الم", "وجع"},
    "وجع": {"وجع", "الم"},
}
_SYNONYMS_NORM = {_norm(k): {_norm(v) for v in vs} for k, vs in _SYNONYMS.items()}


def _tokens(text: str) -> set[str]:
    out: set[str] = set()
    for raw in _norm(text).split():
        tok = raw.strip("،.؟!()[]\"'")
        if not tok:
            continue
        if tok.startswith("ال") and len(tok) > 3:
            tok = tok[2:]
        if tok and tok not in _STOPWORDS:
            out.add(tok)
    return out


def _match_score(query: str, *fields: str) -> float:
    """Token/synonym overlap score in [0, 1]. Handles 'تنظيف الأسنان' → 'تنظيف وتلميع'."""
    q = _tokens(query)
    if not q:
        return 1.0
    hay = set().union(*(_tokens(f) for f in fields)) if fields else set()
    hits = 0
    for tok in q:
        variants = _SYNONYMS_NORM.get(tok, set()) | {tok}
        if variants & hay:
            hits += 1
            continue
        # Arabic clitics/suffixes: خدي ↔ خد، السنان ↔ سنان
        if any(
            len(v) >= 2 and len(h) >= 2 and (h.startswith(v) or v.startswith(h))
            for v in variants
            for h in hay
        ):
            hits += 1
    return hits / len(q)


# ---------------------------------------------------------------------------
# Tool handlers
# ---------------------------------------------------------------------------


async def search_services(query: str = "") -> ToolResult:
    factory = get_session_factory()
    async with factory() as session:
        stmt = select(Service).where(Service.is_active.is_(True))
        rows = (await session.execute(stmt)).scalars().all()
        if query:
            scored = [
                (
                    _match_score(
                        query,
                        r.name_ar,
                        r.name_en,
                        r.description_ar,
                    ),
                    r,
                )
                for r in rows
            ]
            rows = [r for s, r in sorted(scored, key=lambda x: -x[0]) if s > 0]
        data = [
            {
                "id": r.id,
                "name_ar": r.name_ar,
                "name_en": r.name_en,
                "description_ar": r.description_ar[:150],
                "base_price_egp": r.base_price_egp,
                "duration_minutes": r.duration_minutes,
            }
            for r in rows
        ]
        return ToolResult(ok=True, data={"services": data, "count": len(data)})


async def search_faq(query: str) -> ToolResult:
    factory = get_session_factory()
    async with factory() as session:
        rows = (await session.execute(select(FAQ))).scalars().all()
        scored: list[tuple[float, FAQ]] = []
        for r in rows:
            score = _match_score(query, r.question_ar, r.answer_ar)
            if score >= 0.3:  # reject weak single-token coincidences
                scored.append((score, r))
        scored.sort(key=lambda x: -x[0])
        top = scored[:3]
        data = [
            {
                "id": r.id,
                "question_ar": r.question_ar,
                "answer_ar": r.answer_ar,
                "category": r.category,
                "score": round(s, 2),
            }
            for s, r in top
        ]
        if not data:
            return ToolResult(ok=True, data={"results": [], "message": "لا توجد نتيجة مطابقة"})
        return ToolResult(ok=True, data={"results": data})


async def get_doctor_info(name: str = "") -> ToolResult:
    factory = get_session_factory()
    async with factory() as session:
        stmt = select(Doctor).where(Doctor.is_active.is_(True))
        rows = (await session.execute(stmt)).scalars().all()
        if name:
            scored = [
                (_match_score(name, r.name_ar, r.name_en, r.specialty_ar), r) for r in rows
            ]
            rows = [r for s, r in sorted(scored, key=lambda x: -x[0]) if s > 0]
        data = [
            {
                "id": r.id,
                "name_ar": r.name_ar,
                "name_en": r.name_en,
                "specialty_ar": r.specialty_ar,
                "bio_ar": r.bio_ar[:200],
            }
            for r in rows
        ]
        return ToolResult(ok=True, data={"doctors": data, "count": len(data)})


async def get_available_slots(doctor_id: str, days_ahead: int = 5) -> ToolResult:
    """Real slots from the clinic Google Calendar (Phase 2)."""
    factory = get_session_factory()
    async with factory() as session:
        doc = (
            await session.execute(select(Doctor).where(Doctor.id == doctor_id))
        ).scalar_one_or_none()
        if not doc:
            docs = (await session.execute(select(Doctor))).scalars().all()
            matches = [d for d in docs if doctor_id.lower() in d.name_ar.lower()]
            if not matches:
                return ToolResult(
                    ok=False,
                    error="لم أجد هذا الدكتور — جرّب اسمًا آخر",
                    code="doctor_not_found",
                )
            doc = matches[0]
        try:
            from src.calendar_int.google_calendar import get_calendar_client

            slots = await get_calendar_client().aget_available_slots(
                days_ahead=min(max(days_ahead, 1), 14),
                max_slots=10,
                calendar_id=doc.google_calendar_id,
            )
        except Exception:  # noqa: BLE001 — degrade to typed error
            return ToolResult(
                ok=False,
                error="تعذر جلب المواعيد من التقويم حاليًا — حاول لاحقًا",
                code="calendar_unavailable",
            )
        data = [
            {
                "start": s.start.isoformat(),
                "end": s.end.isoformat(),
                "label": s.label_ar(),
            }
            for s in slots
        ]
        return ToolResult(
            ok=True,
            data={
                "doctor_id": doc.id,
                "doctor_name_ar": doc.name_ar,
                "slots": data,
                "count": len(data),
            },
        )


async def create_booking(
    doctor_id: str,
    service_id: str,
    slot_start: str,
    client_name: str,
    client_email: str,
    client_phone: str,
    notes: str = "",
) -> ToolResult:
    """Creates a PENDING booking. Side effect gated by secretary approval (Phase 2)."""
    if "@" not in client_email or "." not in client_email:
        return ToolResult(ok=False, error="الإيميل غير صالح", code="invalid_email")
    phone_digits = sum(c.isdigit() for c in client_phone)
    if phone_digits < 8:
        return ToolResult(ok=False, error="رقم الهاتف غير صالح", code="invalid_phone")
    try:
        start = datetime.fromisoformat(slot_start)
    except ValueError:
        return ToolResult(ok=False, error="صيغة الوقت غير صالحة", code="invalid_slot")

    factory = get_session_factory()
    async with factory() as session:
        doc = (
            await session.execute(select(Doctor).where(Doctor.id == doctor_id))
        ).scalar_one_or_none()
        svc = (
            await session.execute(select(Service).where(Service.id == service_id))
        ).scalar_one_or_none()
        if not doc or not svc:
            return ToolResult(
                ok=False, error="الدكتور أو الخدمة غير موجودين", code="not_found"
            )

        # Availability check scoped to THIS doctor's calendar (fallback: clinic)
        try:
            from src.calendar_int.google_calendar import get_calendar_client

            if not await get_calendar_client().ais_slot_available(
                start, calendar_id=doc.google_calendar_id
            ):
                return ToolResult(
                    ok=False,
                    error="هذا الوقت غير متاح لهذا الدكتور — اختر وقتًا آخر من المواعيد المتاحة",
                    code="slot_taken",
                )
        except FileNotFoundError:
            pass  # calendar not configured (tests) — proceed
        except Exception:  # noqa: BLE001
            return ToolResult(
                ok=False,
                error="تعذر التحقق من التقويم — حاول لاحقًا",
                code="calendar_unavailable",
            )

        end = start + timedelta(minutes=svc.duration_minutes)

        booking = Booking(
            status=BookingStatus.PENDING_SECRETARY,
            client_telegram_id=0,  # set by bot layer with real telegram id
            client_name=client_name,
            client_email=client_email,
            client_phone=client_phone,
            doctor_id=doctor_id,
            service_id=service_id,
            slot_start=start,
            slot_end=end,
            notes=notes,
        )
        session.add(booking)
        await session.commit()
        return ToolResult(
            ok=True,
            data={
                "booking_id": booking.id,
                "status": booking.status.value,
                "doctor_ar": doc.name_ar,
                "service_ar": svc.name_ar,
                "slot_start": start.isoformat(),
                "message": "تم إنشاء طلب الحجز — السكرتيرة ستتواصل معك للتأكيد",
            },
        )


# ---------------------------------------------------------------------------
# Registry builder
# ---------------------------------------------------------------------------


def build_registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(
        Tool(
            name="search_services",
            description="بحث في خدمات العيادة والأسعار. أدخل كلمة مثل: تنظيف، حشو، تبييض.",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string", "description": "كلمة البحث"}},
                "required": [],
                "additionalProperties": False,
            },
            handler=search_services,
        )
    )
    reg.register(
        Tool(
            name="search_faq",
            description="بحث في الأسئلة الشائعة عن العيادة (الألم، الدفع، الموقع...).",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string", "description": "السؤال"}},
                "required": ["query"],
                "additionalProperties": False,
            },
            handler=search_faq,
        )
    )
    reg.register(
        Tool(
            name="get_doctor_info",
            description="معلومات الأطباء: الاسم، التخصص، السيرة. اترك الاسم فارغًا للكل.",
            parameters={
                "type": "object",
                "properties": {"name": {"type": "string", "description": "اسم الدكتور"}},
                "required": [],
                "additionalProperties": False,
            },
            handler=get_doctor_info,
        )
    )
    reg.register(
        Tool(
            name="get_available_slots",
            description="عرض الأوقات المتاحة لدكتور معين. أدخل doctor_id أو اسم الدكتور.",
            parameters={
                "type": "object",
                "properties": {
                    "doctor_id": {"type": "string", "description": "معرف أو اسم الدكتور"},
                    "days_ahead": {"type": "integer", "description": "عدد الأيام القادمة (1-14)"},
                },
                "required": ["doctor_id"],
                "additionalProperties": False,
            },
            handler=get_available_slots,
        )
    )
    reg.register(
        Tool(
            name="create_booking",
            description=(
                "إنشاء طلب حجز موعد. يُستدعى فقط بعد اكتمال: doctor_id، service_id، "
                "slot_start، الاسم، الإيميل، الهاتف."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "doctor_id": {"type": "string"},
                    "service_id": {"type": "string"},
                    "slot_start": {"type": "string", "description": "ISO datetime"},
                    "client_name": {"type": "string"},
                    "client_email": {"type": "string"},
                    "client_phone": {"type": "string"},
                    "notes": {"type": "string"},
                },
                "required": [
                    "doctor_id",
                    "service_id",
                    "slot_start",
                    "client_name",
                    "client_email",
                    "client_phone",
                ],
                "additionalProperties": False,
            },
            handler=create_booking,
            read_only=False,
            approval_required=True,  # secretary must approve in Phase 2 flow
        )
    )
    return reg
