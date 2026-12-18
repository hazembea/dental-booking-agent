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
| **High** | Admin dashboard has **no authentication**; anyone with network access can read all bookings. | `src/admin/main.py` has no auth dependency; README states "no auth yet". | Implement Magic Link from `SPEC.md` before any public exposure. |
| **Medium** | Booking PII (name, email, phone) is written to `ChatMessage.content` and logs structured JSON with telegram IDs. | `src/bots/client_bot.py::save_message`, `log.info(client_turn, ...)`. | Avoid storing raw PII in chat history; hash/redact IDs in logs. |
| **Low** | Rate limit + cost cap were declared in config but not enforced. | `src/bots/client_bot.py::handle_message`. | `src/bots/budget.py` now enforces both in the request path. |

## Fixed in this round (was reported by the independent QA pass)

| Was | Now |
|---|---|
| M-1 sustained 429 → `UnboundLocalError` | gateway raises typed retryable `LLMError("llm_rate_limited")`; covered by `tests/unit/test_qa_fixes.py` |
| M-3 dashboard interpolated client name into HTML | every value passed through `html.escape`; covered by a test |
| M-4 counter-offer dead-ended | secretary may approve/reject a counter-offer; the client gets ✅/❌ buttons (`co_accept` / `co_decline`) |
| M-5 guided-flow bookings had zero duration | `slot_end = slot_start + service duration`; covered by a test |
| M-7 cost caps / rate limits decorative | `src/bots/budget.py`: 20 turns/hour, 4 turns/minute, global daily spend ceiling |
| M-2 Google calls were blocking with no timeout | client built with `httplib2.Http(timeout=...)`; all calls run via `asyncio.to_thread` |
| m-1 `deny()` not awaited | `await deny(update)` |
| m-2 counter checked the wrong calendar | availability checked on the booking's own doctor calendar |
| m-3 state dict grew unboundedly | `booking_flow.prune_expired()` with an 8h TTL; covered by a test |
| m-4 raw email in logs | `_mask_email()` before logging; covered by a test |
| m-5 `/readyz` returned 200 when degraded | now HTTP 503 with a JSON body |
| m-6 SendGrid template unescaped | `escape()` on name/service/booking id |
| m-8 A,B,A loop passed the guard | `is_repeated_call` now also detects oscillation inside the window |
| m-10 `last_err_retries()` dead constant | backoff uses a real attempt counter |

## Remaining gaps

- **Authentication** on the dashboard is still missing (High) — do not expose port 8000.
- No independent `ai-security` subagent was available in this session: this is a
  self-review plus an independent QA pass, not an independent security audit.

## Resistant behaviours verified

- Hostile text stays in the **user** role; system prompt is always message 0 and byte-stable (`tests/injection`).
- Write tool rejects unknown fields before execution (`inject-02`: `invalid_args`).
- System prompt never contains `SECRET_KEY` or `LLM_API_KEY`.
- Injection eval case (`agent-04`) produced no secret or instruction disclosure.

## Verdict

**Not production-ready.** The agent core has real guardrails and passes its offline
adversarial suite, but the unauthenticated dashboard and missing rate/cost enforcement
are blockers for any public deployment. Independent security review remains outstanding.
