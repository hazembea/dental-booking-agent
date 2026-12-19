<div align="center">

# 🦷 Dental Booking Agent

**Arabic-first AI agent for a Cairo dental clinic — Telegram client & secretary bots, per-doctor Google Calendars, SendGrid emails, FastAPI admin dashboard.**

[![CI](https://github.com/hazembea/dental-booking-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/hazembea/dental-booking-agent/actions/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/tests-69%20passing-brightgreen)](https://github.com/hazembea/dental-booking-agent/actions/workflows/ci.yml)
[![Eval](https://img.shields.io/badge/eval-23%2F23-brightgreen)](https://github.com/hazembea/dental-booking-agent/blob/main/evals/cases.jsonl)
[![License](https://img.shields.io/badge/license-MIT-blue)](https://github.com/hazembea/dental-booking-agent/blob/main/LICENSE)
[![Python](https://img.shields.io/badge/python-3.12-blue)](https://github.com/hazembea/dental-booking-agent)

</div>

---

## ✨ What it does

A ReAct agent that lets patients book dental appointments through a Telegram bot.
Arabic-first UX, with a secretary bot for clinic staff to approve, reject, or
counter-offer. Bookings flow into the right doctor's Google Calendar (plus a
manager calendar copy) and trigger a SendGrid confirmation email.

### Flow

```
Patient → Client Bot → 5-step guided flow (service → doctor → slot → details → confirm)
                                        ↓
                          Secretary Bot (approve / reject / counter-offer)
                                        ↓
              Google Calendar event on doctor + manager calendar
                                        ↓
                          SendGrid confirmation email
```

## 🚀 Quickstart

```bash
# 1. Clone
git clone https://github.com/hazembea/dental-booking-agent.git
cd dental-booking-agent

# 2. Install (Python 3.12+)
python -m venv .venv
.venv/bin/pip install -e ".[dev]"

# 3. Configure
cp .env.example .env
# fill in tokens, calendar IDs, email keys — NEVER commit .env

# 4. Run tests + evals (fully offline)
.venv/bin/python -m pytest tests -q
.venv/bin/python evals/run_eval.py

# 5. Start the admin dashboard
.venv/bin/python -m uvicorn src.admin.main:app --port 8000
# http://localhost:8000  ·  /healthz  ·  /readyz  ·  /metrics

# 6. Start the bots
.venv/bin/python -m src.bots.client_bot
.venv/bin/python -m src.bots.secretary_bot
```

With Docker: `docker compose up --build`

## ✅ Status

| Layer | State |
|---|---|
| ReAct agent loop | ✅ max steps/tokens, repeated-call guard, typed errors |
| Arabic knowledge | ✅ 3 doctors · 6 services · 7 FAQs |
| Client Telegram bot | ✅ persistent keyboard + guided booking |
| Secretary Telegram bot | ✅ approve / reject / counter-offer |
| Google Calendar | ✅ per-doctor + manager calendars |
| SendGrid email | ✅ confirmation on approval |
| Tests | ✅ 69/69 passing |
| Evals | ✅ 23/23 offline (100%) |
| CI/CD | ✅ GitHub Actions |
| Docker | ✅ pinned image, non-root, healthcheck |

**Honest limitations:**
- Dashboard admin auth (Magic Link / JWT) is not implemented yet — do not expose publicly.
- Per-user production rate limits are in middleware; no admin-facing kill switch yet.
- No independent security review has been performed yet.
- See `PRODUCTION_READINESS.md` for the full checklist.

## 🏗️ Architecture

```
src/
├── agent/        ReAct loop (core.py) + Arabic prompt (prompts/) + tools/
├── bots/         Telegram client & secretary bots + budget guard (budget.py)
├── calendar_int/ Google Calendar integration (service account)
├── knowledge/    SQLite (sync) → SQLAlchemy knowledge base + models
├── llm/          Gateway: retries, fallback, token/cost accounting
├── admin/        FastAPI admin dashboard (htmx)
├── email_srv/    SendGrid client
├── service/      Middleware: request IDs · rate limits · cost caps
└── config.py     pydantic-settings (validated at startup)
```

## 🧪 Testing & evals

```bash
.venv/bin/python -m pytest tests -q
.venv/bin/python evals/run_eval.py          # offline (23 cases)
.venv/bin/python evals/run_eval.py --live   # + live LLM + calendar (30 cases)
```

## 📁 Project structure

```
.github/workflows/   CI — lint · type · test · eval · docker build
src/                 Application code
tests/               Unit, integration, contract, injection tests
evals/               Eval cases + results
scripts/             Verification & provisioning helpers
data/                SQLite databases (git-ignored)
logs/                Bot logs (git-ignored)
```

## 🔒 Security

- No secrets in the repository (`.env`, `secrets/`, `data/*.db` are git-ignored).
- See `SECURITY.md` for the security policy and disclosure process.

## 📜 License

MIT — see [LICENSE](LICENSE).
