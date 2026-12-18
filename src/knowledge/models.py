"""Database models — clinic knowledge + bookings."""

from __future__ import annotations

import enum
import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Base(DeclarativeBase):
    pass


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    name_ar: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120))
    specialty_ar: Mapped[str] = mapped_column(String(120))
    specialty_en: Mapped[str] = mapped_column(String(120))
    bio_ar: Mapped[str] = mapped_column(Text, default="")
    google_calendar_id: Mapped[str] = mapped_column(String(200), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    services: Mapped[list[DoctorService]] = relationship(back_populates="doctor")


class Service(Base):
    __tablename__ = "services"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    name_ar: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120))
    description_ar: Mapped[str] = mapped_column(Text, default="")
    base_price_egp: Mapped[float] = mapped_column(Float, default=0.0)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=30)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    doctors: Mapped[list[DoctorService]] = relationship(back_populates="service")


class DoctorService(Base):
    __tablename__ = "doctor_services"

    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctors.id"), primary_key=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("services.id"), primary_key=True)
    price_egp: Mapped[float] = mapped_column(Float, default=0.0)

    doctor: Mapped[Doctor] = relationship(back_populates="services")
    service: Mapped[Service] = relationship(back_populates="doctors")


class FAQ(Base):
    __tablename__ = "faqs"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    question_ar: Mapped[str] = mapped_column(Text)
    answer_ar: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(60), default="general")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BookingStatus(str, enum.Enum):
    PENDING_SECRETARY = "pending_secretary"
    APPROVED = "approved"
    REJECTED = "rejected"
    COUNTER_OFFERED = "counter_offered"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    status: Mapped[BookingStatus] = mapped_column(
        Enum(BookingStatus), default=BookingStatus.PENDING_SECRETARY
    )

    # Client info (plain — user opted out of phone verification)
    client_telegram_id: Mapped[int] = mapped_column(Integer, index=True)
    client_name: Mapped[str] = mapped_column(String(120), default="")
    client_email: Mapped[str] = mapped_column(String(200), default="")
    client_phone: Mapped[str] = mapped_column(String(30), default="")

    # Booking details
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctors.id"))
    service_id: Mapped[str] = mapped_column(ForeignKey("services.id"))
    slot_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    slot_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str] = mapped_column(Text, default="")

    # Secretary / manager workflow
    secretary_note: Mapped[str] = mapped_column(Text, default="")
    counter_offered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[str] = mapped_column(String(120), default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Calendar / email tracking
    google_event_id: Mapped[str] = mapped_column(String(200), default="")
    confirmation_email_sent: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    doctor: Mapped[Doctor] = relationship()
    service: Mapped[Service] = relationship()


class ChatMessage(Base):
    """Conversation log per Telegram user — for context + audit."""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(Integer, index=True)
    role: Mapped[str] = mapped_column(String(20))  # user | assistant | tool
    content: Mapped[str] = mapped_column(Text)
    booking_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
