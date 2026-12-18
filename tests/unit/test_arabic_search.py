"""Arabic service/doctor search — regression for 'كم سعر تنظيف الأسنان' returning nothing."""

from __future__ import annotations

import pytest

from src.agent.tools.clinic_tools import _match_score, _tokens, build_registry


def test_normalization_and_prefix():
    assert "اسنان" in _tokens("الأسنان")
    assert "تنظيف" in _tokens("تنظيف")
    assert "الم" in _tokens("الألم")


@pytest.mark.parametrize(
    ("query", "fields"),
    [
        ("كم سعر تنظيف الأسنان عندكم", ["تنظيف وتلميع", "إزالة الجير والبلاك"]),
        ("عندي الم في سن", ["كشف شامل", "فحص الأسنان واللثة"]),
        ("مين دكتور التقويم", ["د. سارة محمود", "تقويم الأسنان"]),
        ("تبييض", ["تبيض الأسنان", "جلسة تبييض"]),
        ("حشوة", ["حشو الأسنان", "حشوة تجميلية"]),
    ],
)
def test_match_score_finds_synonyms(query, fields):
    assert _match_score(query, *fields) > 0, (query, fields)


def test_match_score_no_false_positive():
    assert _match_score("زراعة", "تنظيف وتلميع", "إزالة الجير") == 0


@pytest.mark.asyncio
async def test_search_services_arabic_natural_language():
    reg = build_registry()
    r = await reg.execute("search_services", {"query": "كم سعر تنظيف الأسنان عندكم"})
    assert r.ok
    services = r.data["services"]
    assert services, "natural-language Arabic query must return services"
    assert any("تنظيف" in s["name_ar"] for s in services)


@pytest.mark.asyncio
async def test_search_services_query_unrelated_returns_empty():
    reg = build_registry()
    r = await reg.execute("search_services", {"query": "زراعة الأسنان"})
    assert r.ok
    assert r.data["count"] == 0


@pytest.mark.asyncio
async def test_get_doctor_info_by_specialty():
    reg = build_registry()
    r = await reg.execute("get_doctor_info", {"name": "مين دكتور التقويم"})
    assert r.ok
    assert r.data["count"] >= 1
