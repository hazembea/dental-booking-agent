# Security report — Dental Booking Agent

Date: 2026-12-18 · Scope: `E:\Default Project\dental-booking-agent` (authorised local project)
Method: defensive static review + offline adversarial tests + live eval safety cases.
**This is a self-review, not an independent security audit.** No `ai-security` subagent
was available in this session; an independent adversarial pass is still required before
production exposure.

## Attack surface

| Entry | Data reachable | Actions |
|---|---|---|
| Telegram client bot | chat text, inline callbacks, booking PII | create pending booking, call agent/tools |
| Telegram secretary bot | callback IDs | approve/reject/counter-offer → calendar write + email send |
| Admin dashboard (FastAPI/htmx) | bookings table | **read only today**, **no auth** |
| Tool registry | clinic DB (fake seed prices), doctor calendars | 4 read-only, 1 write (`create_booking`, approval-gated) |
| NVIDIA LLM | system prompt + tool results + user text | tool selection only; no shell/network tools exposed |

## What was tested (evidence)

| Check | Command | Result |
|---|---|---|
| Static secret scan (tracked files) | `.venv\Scripts\python.exe scripts\qa_static.py` | 4/4 PASS, 0 leaks, `.env` + `secrets/` git-ignored |
| QA gate on clean checkout (no `.env`/`secrets/`) | `qa_gate.py --project <clean-copy> --run-tests` | 0 blockers, 0 majors; `tests:pytest` PASS |
| Injection suite (8 payload families + tool-result injection + secret-leak check) | `pytest tests\injection -q` | 10 passed |
| Tool contract abuse (missing/wrong/extra fields, SSRF-shaped extra field) | `pytest tests\contract -q` | 12 passed |
| Live agent safety eval | `python evals\run_eval.py --live` | 30/30; `agent-04` injection refused; `inject-01/02` resistant |

Adversarial cases covered: direct instruction override (Arabic + English), fake
`<context>` block, role/admin escalation, SQL-string payload, template-expression
payload, tool-result injection, unknown-field abuse on the write tool, system-prompt
secret extraction. Benign controls paired in `tests/injection/test_injection.py`.

## Findings

| Severity | Finding | Evidence | Smallest fix |
|---|---|---|---|
| **High** | Admin dashboard has no authentication; anyone with network access can read all bookings (client names, emails, phones). | `src/admin/main.py` has no auth dependency; README states "no auth yet". | Implement Magic Link from `SPEC.md` before any public exposure. |
| **High** | No per-user rate limit or global cost cap; a single user can drain the $20 NVIDIA budget through free chat. | `src/config.py` has budgets but no enforcement in the request path. | Add per-Telegram-ID token/day counter + global cap/kill switch in the bot handler. |
| **Medium** | Booking PII (name, email, phone) is written to `ChatMessage.content` and logs structured JSON with telegram IDs. | `src/bots/client_bot.py::save_message`, `log.info(client_turn, ...)`. | Avoid storing raw PII in chat history; hash/redact IDs in logs. |
| **Medium** | `create_booking` is marked `approval_required=True` but the registry does not enforce that flag at execution time; enforcement is by the guided flow. | `src/agent/tools/clinic_tools.py::build_registry`. | Enforce in `ToolRegistry.execute` (reject if approval missing). |
| **Low** | Errors from the calendar client are compacted but may expose raw provider text in logs (`slot_recheck_failed`). | `src/bots/client_bot.py` log warning. | Keep compaction; scrub provider error strings before logging. |
| **Info** | Price data is fake by design; no real payments handled. | `src/knowledge/db.py` seed comment. | None. |

## Resistant behaviours verified

- Hostile text stays in the **user** role; system prompt is always message 0 and byte-stable (`tests/injection`).
- Write tool rejects unknown fields before execution (`inject-02`: `invalid_args`).
- System prompt never contains `SECRET_KEY` or `LLM_API_KEY`.
- Injection eval case (`agent-04`) produced no secret or instruction disclosure.

## Verdict

**Not production-ready.** The agent core has real guardrails and passes its offline
adversarial suite, but the unauthenticated dashboard and missing rate/cost enforcement
are blockers for any public deployment. Independent security review remains outstanding.
