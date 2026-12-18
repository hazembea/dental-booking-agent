"""Booking state machine for the client Telegram bot.

Stages: idle -> choose_service -> choose_doctor -> choose_slot -> ask_name
        -> ask_email -> ask_phone -> confirm -> booked
Each transition validates; user can /cancel at any point.
State is per-telegram-user, held in memory (bot process) + mirrored in DB chat log.
Finished/idle states are pruned after a TTL so memory stays bounded.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from src.knowledge.db import get_session_factory
from src.knowledge.models import Doctor, Service


@dataclass
class BookingState:
    stage: str = "idle"  # idle|choose_service|choose_doctor|choose_slot|ask_name|ask_email|ask_phone|confirm|booked
    service_id: str = ""
    service_name: str = ""
    doctor_id: str = ""
    doctor_name: str = ""
    slot_start: str = ""
    slot_label: str = ""
    client_name: str = ""
    client_email: str = ""
    client_phone: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


_STATE_TTL_MINUTES = 480  # 8h: an abandoned booking flow must not linger forever
_states: dict[int, BookingState] = {}
_timestamps: dict[int, datetime] = {}


def prune_expired(now: datetime | None = None) -> int:
    """Drop finished/idle states older than the TTL. Returns how many were removed."""
    cutoff = now or datetime.now()
    expired: list[int] = []
    for tg_id, seen in _timestamps.items():
        st = _states.get(tg_id)
        if st is None:
            expired.append(tg_id)
        elif st.stage in ("idle", "booked") and cutoff - seen > timedelta(minutes=_STATE_TTL_MINUTES):
            expired.append(tg_id)
    for tg_id in expired:
        _states.pop(tg_id, None)
        _timestamps.pop(tg_id, None)
    return len(expired)


def get_state(tg_id: int) -> BookingState:
    if tg_id not in _states:
        _states[tg_id] = BookingState()
    _timestamps[tg_id] = datetime.now()
    return _states[tg_id]


def reset_state(tg_id: int) -> BookingState:
    _states[tg_id] = BookingState()
    _timestamps[tg_id] = datetime.now()
    return _states[tg_id]


def drop_state(tg_id: int) -> None:
    _states.pop(tg_id, None)
    _timestamps.pop(tg_id, None)


def active_states() -> int:
    return len(_states)


# ---------------------------------------------------------------------------
# DB lookups
# ---------------------------------------------------------------------------


async def load_services() -> list[dict]:
    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(select(Service).where(Service.is_active.is_(True)))
        rows = result.scalars().all()
        return [{"id": r.id, "name": r.name_ar, "price": r.base_price_egp} for r in rows]


async def load_doctors() -> list[dict]:
    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(select(Doctor).where(Doctor.is_active.is_(True)))
        rows = result.scalars().all()
        return [
            {
                "id": r.id,
                "name": r.name_ar,
                "specialty": r.specialty_ar,
                "calendar_id": r.google_calendar_id or "",
            }
            for r in rows
        ]


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

EMAIL_MIN = 6  # a@b.co


def valid_email(s: str) -> bool:
    s = s.strip()
    return len(s) >= EMAIL_MIN and "@" in s and "." in s.split("@")[-1]


def valid_phone(s: str) -> bool:
    digits = sum(c.isdigit() for c in s)
    return 8 <= digits <= 15
