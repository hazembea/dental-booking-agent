# Dental Booking Agent 🦷

Arabic-first dental appointment agent for a Cairo clinic: Telegram client bot,
secretary Telegram bot, per-doctor Google Calendars + a manager calendar,
SendGrid confirmations, and a FastAPI/htmx admin dashboard.

> **Status: MVP — Production Candidate.**
>
> Core flows verified end-to-end with real Telegram, Google Calendar and SendGrid integrations.
> Production-readiness items added: CI/CD pipeline, rate limiting, cost caps, structured logging,
> request IDs, metrics endpoint, rollback plan, security policy.
>
> ⚠️ **This repository contains no secrets.** `.env`, `secrets/` and `data/*.db`
> are git-ignored. Fill `.env` from `.env.example` before running.

See `PRODUCTION_READINESS.md` for the full checklist of what is done vs. what remains
for full production deployment.

## What is verified working

| Area | Evidence |
|------|----------|
| ReAct agent loop | max steps/tokens, repeated-call guard, typed errors, token+cost accounting |
| Arabic knowledge | 3 doctors, 6 services, 7 FAQs with Arabic token/synonym matching |
| Client Telegram bot | persistent reply keyboard, inline options, guided 5-step booking |
| Secretary Telegram bot | approve / reject / counter-offer; creates doctor event + manager copy + email |
| Google Calendar | per-doctor calendars created by service account, manager calendar, isolation test passes |
| SendGrid | confirmation email HTTP 202 on approval |
| Tests | `69 passed` — unit (fake LLM), contract, integration, injection, QA-fix regressions |
| Evals | 30 cases; offline 23/23 (live cases require model + calendar credentials) |
| QA gate | 0 blockers / 0 majors on clean checkout |
| CI/CD | GitHub Actions: lint → type → test → eval → docker build |
| Rate limiting | 60 req/min, 1000 req/hour per IP (`RateLimitMiddleware`) |
| Cost caps | Daily cost cap per session (`CostCapMiddleware`, 402 if exceeded) |
| Observability | `x-request-id` on every request, `/metrics` JSON endpoint |
| Health checks | `/healthz` (liveness), `/readyz` (readiness + DB) |
| Rollback plan | Documented in `ROLLBACK.md` |
| Security policy | Documented in `SECURITY.md` |

## Quickstart (Windows, everything on E:)

```powershell
Set-Location "E:\Default Project\dental-booking-agent"
uv venv .venv --python 3.12
uv pip install -p .venv\Scripts\python.exe -e ".[dev]"
Copy-Item .env.example .env   # fill tokens/keys; never commit it

# Tests + evals (offline, no secrets needed)
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe evals\run_eval.py

# Admin dashboard
.venv\Scripts\python.exe -m uvicorn src.admin.main:app --port 8000
# http://localhost:8000  ·  /healthz  ·  /readyz  ·  /metrics

# Telegram bots
powershell -ExecutionPolicy Bypass -File scripts\start_bots.ps1 -Restart
```

Full stack with Postgres + Redis: `docker compose up --build`.

Load test (k6, free):
```powershell
k6 run scripts/k6_load_test.js
```

## Calendar setup (important)

Sharing a secondary calendar with a service account through the Google UI does
**not** reliably grant Calendar API access. Create calendars with the service
account instead:

```powershell
.venv\Scripts\python.exe scripts\provision_calendars.py --share-owner
# then set doctor calendar IDs in .env or via scripts/set_doctor_calendar.py
.venv\Scripts\python.exe scripts\check_calendar_access.py
```

## Production deployment (free)

1. Push to GitHub (secrets in `.env` are ignored).
2. Add `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` to GitHub Secrets.
3. CI will lint, type-check, test, run evals, and build/push the Docker image.
4. Deploy `docker compose up -d` on your server.
5. Verify: `curl https://your-server/healthz && curl https://your-server/readyz`

## Honest limitations / next work

- Dashboard admin authentication (Magic Link / JWT) not yet implemented. Do not expose publicly without it.
- Per-user rate limits exist at middleware level; admin-facing kill switch UI not yet built.
- No independent security review yet (run `ai-security` agent before public exposure).
- Prices are fake placeholders by design.
- Oracle Cloud Always Free deployment not performed.

## License

Private project for clinic use.
