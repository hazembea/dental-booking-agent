"""SendGrid confirmation email — typed result, Arabic template, no secrets logged."""

from __future__ import annotations

import os
from html import escape

import structlog

from src.config import get_settings

log = structlog.get_logger()


def _mask_email(email: str) -> str:
    """Log a masked email, never the raw address (PDPL: minimal PII in logs)."""
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    return f"{local[:1]}***@{domain}"


def _ensure_ssl_certs() -> None:
    """Windows Python: point the system SSL store at certifi's bundle.

    sendgrid uses urllib3, which trusts the OS store — and Windows often lacks
    the full chain → CERTIFICATE_VERIFY_FAILED. certifi fixes it deterministically.
    """
    try:
        import certifi

        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
    except ImportError:
        pass


_ensure_ssl_certs()


def send_confirmation(
    to_email: str,
    client_name: str,
    service_name: str,
    slot_start,
    booking_id: str,
) -> tuple[bool, str]:
    """Send the appointment confirmation. Returns (ok, message). Never raises."""
    s = get_settings()
    if s.sendgrid_api_key == "changeme" or not s.sendgrid_api_key:
        return False, "SENDGRID_API_KEY غير مضبوط"

    try:
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Mail

        when = slot_start.strftime("%Y-%m-%d %H:%M")
        message = Mail(
            from_email=(s.sendgrid_from_email, s.sendgrid_from_name),
            to_emails=to_email,
            subject=f"تأكيد حجزك في العيادة — {when}",
            html_content=f"""
            <div dir="rtl" style="font-family:Segoe UI,Tahoma,sans-serif;max-width:560px;margin:auto;padding:24px;">
              <h2 style="color:#0e7490;">✅ تم تأكيد حجزك</h2>
              <p>مرحبًا <b>{escape(client_name)}</b>،</p>
              <p>تم تأكيد موعدك في عيادة الأسنان:</p>
              <table style="width:100%;border-collapse:collapse;margin:16px 0;">
                <tr><td style="padding:8px;border:1px solid #e2e8f0;">🦷 الخدمة</td><td style="padding:8px;border:1px solid #e2e8f0;"><b>{escape(service_name)}</b></td></tr>
                <tr><td style="padding:8px;border:1px solid #e2e8f0;">🕐 الموعد</td><td style="padding:8px;border:1px solid #e2e8f0;"><b>{when}</b></td></tr>
                <tr><td style="padding:8px;border:1px solid #e2e8f0;">🆔 رقم الحجز</td><td style="padding:8px;border:1px solid #e2e8f0;">{escape(booking_id)}</td></tr>
              </table>
              <p>📍 العيادة: القاهرة الجديدة، التجمع الخامس</p>
              <p style="color:#64748b;font-size:13px;">لإلغاء أو تغيير الموعد، راسلنا عبر تليجرام.</p>
            </div>
            """,
        )
        sg = SendGridAPIClient(s.sendgrid_api_key)
        resp = sg.send(message)
        ok = 200 <= resp.status_code < 300
        log.info("email_sent", to=_mask_email(to_email), status=resp.status_code, booking=booking_id)
        return ok, f"HTTP {resp.status_code}" if ok else f"SendGrid HTTP {resp.status_code}"
    except Exception as e:  # noqa: BLE001 — typed failure, never raise to caller
        log.error("email_failed", to=_mask_email(to_email), error=str(e)[:150])
        return False, str(e)[:150]
