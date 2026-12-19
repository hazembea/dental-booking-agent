# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Arabic-first ReAct agent loop with max-steps/token budgets, repeated-call guard, typed errors
- Arabic-first knowledge base (3 doctors, 6 services, 7 FAQs) with synonym matching
- Telegram client bot with guided 5-step booking flow
- Telegram secretary bot with approve / reject / counter-offer flow
- Per-doctor + manager Google Calendar integration (service account)
- SendGrid confirmation emails on approval
- FastAPI admin dashboard with `/healthz`, `/readyz`, `/metrics` endpoints
- Middleware: request IDs · rate limiting (60 req/min, 1000 req/hour) · daily cost caps
- CI/CD pipeline (GitHub Actions): lint · type · test · eval · docker build
- k6 load-test script
- Rollback plan (`ROLLBACK.md`) and security policy (`SECURITY.md`)
- 69 unit/integration/contract/injection tests — all passing
- Eval suite: 30 cases (23 offline) — 100% pass rate

### Fixed
- Calendar provisioning for Dr. أحمد سمير (was missing)
- Calendar event migration for approved bookings
- Calendar async wrappers bounded with `asyncio.wait_for`
- 429 typed LLM error handling
- Dashboard XSS escaping
- Per-session shape of booking state with 45-minute durations
