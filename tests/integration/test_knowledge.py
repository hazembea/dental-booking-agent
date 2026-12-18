"""Integration tests — seeded SQLite DB, real tool handlers, no network."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

# Use a temp SQLite DB before importing src modules
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./data/test_clinic.db"
os.environ["SECRET_KEY"] = "x" * 40


@pytest.fixture(scope="module", autouse=True)
async def seeded_db():
    Path("./data").mkdir(exist_ok=True)
    db_file = Path("./data/test_clinic.db")
    if db_file.exists():
        try:
            db_file.unlink()
        except PermissionError:
            pass
    from src.knowledge.db import init_db, seed_fake_data

    await init_db()
    await seed_fake_data()
    yield


@pytest.mark.asyncio
async def test_search_services_all():
    from src.agent.tools.clinic_tools import search_services

    r = await search_services()
    assert r.ok
    assert r.data["count"] >= 5
    names = [s["name_ar"] for s in r.data["services"]]
    assert "كشف" in names
    assert "تنظيف وتلميع" in names


@pytest.mark.asyncio
async def test_search_services_query():
    from src.agent.tools.clinic_tools import search_services

    r = await search_services("حشو")
    assert r.ok
    assert r.data["count"] >= 1
    assert any("حشو" in s["name_ar"] for s in r.data["services"])
    # price must be present (fake data as agreed)
    assert all("base_price_egp" in s for s in r.data["services"])


@pytest.mark.asyncio
async def test_search_faq():
    from src.agent.tools.clinic_tools import search_faq

    r = await search_faq("هل الحشو مؤلم")
    assert r.ok
    assert len(r.data["results"]) >= 1
    top = r.data["results"][0]
    assert "تخدير" in top["answer_ar"] or "ألم" in top["answer_ar"] or "الحشو" in top["question_ar"]


@pytest.mark.asyncio
async def test_search_faq_no_match():
    from src.agent.tools.clinic_tools import search_faq

    r = await search_faq("كلمة غير موجودة ابدا فلن تجد شيئا")
    assert r.ok
    assert r.data.get("results") == [] or "message" in r.data


@pytest.mark.asyncio
async def test_get_doctor_info():
    from src.agent.tools.clinic_tools import get_doctor_info

    r = await get_doctor_info()
    assert r.ok
    assert r.data["count"] == 3
    names = [d["name_ar"] for d in r.data["doctors"]]
    assert "د. أحمد سمير" in names


@pytest.mark.asyncio
async def test_get_doctor_by_name():
    from src.agent.tools.clinic_tools import get_doctor_info

    r = await get_doctor_info("سارة")
    assert r.ok
    assert r.data["count"] == 1
    assert "سارة" in r.data["doctors"][0]["name_ar"]


@pytest.mark.asyncio
async def test_get_available_slots():
    from src.agent.tools.clinic_tools import get_available_slots

    r = await get_available_slots("د. أحمد سمير")
    assert r.ok
    assert r.data["count"] >= 1
    assert "slots" in r.data
    first = r.data["slots"][0]
    assert "start" in first and "end" in first


@pytest.mark.asyncio
async def test_get_slots_unknown_doctor():
    from src.agent.tools.clinic_tools import get_available_slots

    r = await get_available_slots("د. غير موجود")
    assert not r.ok
    assert r.code == "doctor_not_found"


@pytest.mark.asyncio
async def test_create_booking_valid():
    from src.agent.tools.clinic_tools import get_available_slots, get_doctor_info, search_services

    docs = (await get_doctor_info("أحمد")).data["doctors"]
    svcs = (await search_services("كشف")).data["services"]
    slots = (await get_available_slots(docs[0]["id"])).data["slots"]

    from src.agent.tools.clinic_tools import create_booking

    r = await create_booking(
        doctor_id=docs[0]["id"],
        service_id=svcs[0]["id"],
        slot_start=slots[0]["start"],
        client_name="محمد تجربة",
        client_email="m@test.com",
        client_phone="+201000000009",
        notes="اختبار",
    )
    assert r.ok
    assert r.data["status"] == "pending_secretary"
    assert r.data["booking_id"]


@pytest.mark.asyncio
async def test_create_booking_invalid_email():
    from src.agent.tools.clinic_tools import create_booking

    r = await create_booking(
        doctor_id="x", service_id="y", slot_start="2026-12-20T10:00:00+00:00",
        client_name="ت", client_email="not-an-email", client_phone="+2010",
    )
    assert not r.ok
    assert r.code == "invalid_email"


@pytest.mark.asyncio
async def test_create_booking_invalid_phone():
    from src.agent.tools.clinic_tools import create_booking

    r = await create_booking(
        doctor_id="x", service_id="y", slot_start="2026-12-20T10:00:00+00:00",
        client_name="ت", client_email="a@b.com", client_phone="123",
    )
    assert not r.ok
    assert r.code == "invalid_phone"


@pytest.mark.asyncio
async def test_create_booking_bad_slot():
    from src.agent.tools.clinic_tools import create_booking

    r = await create_booking(
        doctor_id="x", service_id="y", slot_start="not-a-date",
        client_name="ت", client_email="a@b.com", client_phone="+20100000",
    )
    assert not r.ok
    assert r.code == "invalid_slot"
