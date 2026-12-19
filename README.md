# Dental Booking Agent 🦷

Arabic-first dental appointment agent for a Cairo clinic: Telegram client bot,
secretary Telegram bot, per-doctor Google Calendars + a manager calendar,
SendGrid confirmations, and a FastAPI/htmx admin dashboard.

> **Status: Demo / MVP-candidate.** Core flows verified end-to-end with real
> Telegram, Google Calendar and SendGrid integrations. **Not production-ready**:
> dashboard has no authentication, no per-user rate limits or cost caps enforced
> at the UI layer, and Oracle Cloud deployment not done. See `SPEC.md` §8.
>
> ⚠️ **This repository contains no secrets.** `.env`, `secrets/` and `data/*.db`
> are git-ignored. Fill `.env` from `.env.example` before running.

## What is verified working

| Area | Evidence |
|---|---|
| ReAct agent loop | max steps/tokens, repeated-call guard, typed errors, token+cost accounting |
| Arabic knowledge | 3 doctors, 6 services (fake prices), 7 FAQs with Arabic token/synonym matching |
| Client Telegram bot | persistent reply keyboard, inline options, guided 5-step booking with slot recheck |
| Secretary Telegram bot | approve / reject / counter-offer; creates doctor event + manager copy + email |
| Google Calendar | per-doctor calendars created by the service account, manager calendar, isolation test passes |
| SendGrid | verified sender, confirmation email HTTP 202 on approval |
| Tests | `67 passed` — unit (fake LLM), contract, integration, injection, QA-fix regressions, all offline |
| Evals | 30 cases; offline 23/23, live 30/30 (model `nvidia/nemotron-3.5-bolt-e4b`) |
| QA gate | 0 blockers / 0 majors on a clean checkout (no `.env`, no `secrets/`) |
| Browser check | dashboard renders seeded bookings; console clean; `/healthz` and `/readyz` 200 |

## Quickstart (Windows, everything on E:)

```powershell
Set-Location "E:\Default Project\dental-booking-agent"
uv venv .venv --python 3.12
uv pip install -p .venv\Scripts\python.exe -e ".[dev]"
Copy-Item .env.example .env   # fill tokens/keys; never commit it

.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe evals\run_eval.py           # offline (23 cases)
.venv\Scripts\python.exe evals\run_eval.py --live    # + LLM & calendar (30 cases)

.venv\Scripts\python.exe -m uvicorn src.admin.main:app --port 8000
# http://localhost:8000  ·  /healthz  ·  /readyz

powershell -ExecutionPolicy Bypass -File scripts\start_bots.ps1 -Restart
# logs: logs/client.err.log, logs/secretary.err.log
```

Full stack with Postgres: `docker compose up --build`.

## Calendar setup (important)

Sharing a secondary calendar with a service account through the Google UI does
**not** reliably grant Calendar API access (`calendars.get` returns 404). Create
calendars with the service account instead, then share back to the human owner:

```powershell
.venv\Scripts\python.exe scripts\provision_calendars.py --only sara --share-owner
.venv\Scripts\python.exe scripts\provision_calendars.py --only khaled --share-owner
.venv\Scripts\python.exe scripts\provision_calendars.py --only manager --share-owner
.venv\Scripts\python.exe scripts\set_doctor_calendar.py "سارة" <calendar-id>
.venv\Scripts\python.exe scripts\set_doctor_calendar.py "خالد" <calendar-id>
# set GOOGLE_CALENDAR_ID_MANAGER in .env
.venv\Scripts\python.exe scripts\check_calendar_access.py
.venv\Scripts\python.exe scripts\test_calendar_isolation.py
```

Doctors without an assigned calendar fall back to the clinic calendar safely.

## Architecture

See `SPEC.md` for the component diagram and locked decisions.

## Honest limitations / next work

- Dashboard has **no auth** and no approve/reject/counter-offer UI yet (Telegram secretary flow works). Do not expose it publicly.
- Per-user rate limits (20 turns/hour, 4/minute) and a global daily spend cap are enforced in `src/bots/budget.py`; there is no admin-facing kill switch UI.
- No CI eval gate, load test, or independent security review.
- Prices are fake placeholders by design; FAQ search is token-based, not vector RAG.
- Dr Ahmed still uses the clinic calendar fallback.
- Oracle Cloud Always Free deployment not performed.
- Docker image build / `docker compose up` not verified in this session (Docker engine was stopped); Dockerfile has a pinned base digest, non-root user and `HEALTHCHECK`, but the image itself was not built.

## License

Private project for clinic use.
