"""Admin dashboard — FastAPI + htmx. Production-ready with middleware, metrics, health."""

from __future__ import annotations

from contextlib import asynccontextmanager
from html import escape

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select, text

from src.config import get_settings
from src.knowledge.db import get_engine, get_session, init_db, seed_demo_bookings, seed_fake_data
from src.knowledge.models import Booking, Doctor, Service
from src.service.middleware import (
    CostCapMiddleware,
    RateLimitMiddleware,
    RequestIDMiddleware,
    get_metrics,
    reset_costs,
)

s = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await seed_fake_data()
    await seed_demo_bookings()
    yield


app = FastAPI(title="Dental Booking Admin", lifespan=lifespan)

# --- Middleware (order matters) ---
app.add_middleware(CostCapMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(RequestIDMiddleware)


# --- Health endpoints ---

@app.get("/healthz")
async def healthz() -> dict:
    """Liveness probe — always returns 200 if process is alive."""
    return {"status": "ok"}


@app.get("/readyz")
async def readyz() -> dict | Response:
    """Readiness probe — checks DB connectivity."""
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ready", "db": "ok"}
    except Exception:  # noqa: BLE001
        return Response(
            content='{"status":"degraded","db":"unavailable"}',
            status_code=503,
            media_type="application/json",
        )


@app.get("/metrics")
async def metrics() -> dict:
    """Prometheus-compatible metrics endpoint (simple JSON)."""
    return get_metrics()


@app.post("/admin/reset-costs")
async def reset_costs_endpoint(request: Request):
    """Reset daily cost accumulators. Call via cron at midnight or admin action."""
    reset_costs()
    return {"status": "costs_reset"}


# --- Dashboard ---

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, session=Depends(get_session)):
    rid = getattr(request.state, "request_id", "unknown")
    rows = (
        (await session.execute(select(Booking).order_by(Booking.created_at.desc()).limit(50)))
        .scalars()
        .all()
    )
    docs = {d.id: d.name_ar for d in (await session.execute(select(Doctor))).scalars().all()}
    svcs = {s.id: s.name_ar for s in (await session.execute(select(Service))).scalars().all()}

    rows_html = ""
    for b in rows:
        rows_html += f"""
        <tr>
          <td>{escape(b.id)}</td>
          <td>{escape(b.client_name or '—')}</td>
          <td>{escape(str(docs.get(b.doctor_id, b.doctor_id)))}</td>
          <td>{escape(str(svcs.get(b.service_id, b.service_id)))}</td>
          <td>{escape(b.slot_start.strftime('%Y-%m-%d %H:%M'))}</td>
          <td><span class="badge badge-{escape(b.status.value)}">{escape(b.status.value)}</span></td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>لوحة العيادة — طلب ID: {escape(rid)}</title>
<style>
 body {{ font-family: 'Segoe UI', Tahoma, sans-serif; margin: 2rem; background:#f7f8fa; }}
 h1 {{ color:#1e293b; }}
 table {{ border-collapse: collapse; width: 100%; background:#fff; box-shadow:0 1px 3px rgba(0,0,0,.08);}}
 th, td {{ padding: .6rem .9rem; border-bottom: 1px solid #e2e8f0; text-align:right; }}
 th {{ background:#1e293b; color:#fff; }}
 .badge {{ padding:.2rem .6rem; border-radius:.5rem; font-size:.8rem; }}
 .badge-pending_secretary {{ background:#fef3c7; color:#92400e; }}
 .badge-approved {{ background:#d1fae5; color:#065f46; }}
 .badge-rejected {{ background:#fee2e2; color:#991b1b; }}
 .meta {{ font-size:.85rem; color:#64748b; margin-bottom:1rem; }}
</style></head>
<body>
<h1>🦷 لوحة حجوزات العيادة</h1>
<div class="meta">معرف الطلب: {escape(rid)} | عدد الحجوزات المعروضة: {len(rows)}</div>
<table>
<thead><tr><th>#</th><th>العميل</th><th>الدكتور</th><th>الخدمة</th><th>الموعد</th><th>الحالة</th></tr></thead>
<tbody>{rows_html or '<tr><td colspan="6">لا حجوزات بعد</td></tr>'}</tbody>
</table>
</body></html>"""
