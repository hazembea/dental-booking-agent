# SPEC — Dental Booking Agent

## 1. Goal

An Arabic-first Telegram booking agent for a dental clinic in Cairo, Egypt:

1. Client chats with a **Telegram bot** — asks about services/prices/doctors, then books an appointment.
2. Booking goes to **pending_secretary** state.
3. Secretary (web dashboard + Telegram bot) **approves / rejects / counter-offers**, and can chat with the client to confirm.
4. On approval → client receives **SendGrid confirmation email** → **Google Calendar** event created on the clinic calendar (+ manager calendar view).

## 2. Decisions (locked)

| Decision | Value |
|---|---|
| Agent pattern | ReAct loop (conversational, tool-calling) |
| Client UI | Telegram bot (polling; webhook-ready) |
| Secretary UI | Hybrid: FastAPI+htmx dashboard + Telegram bot |
| Google Calendar | Single Service Account for the clinic |
| Bots | Two separate Telegram bots |
| Secretary auth | Magic Link email |
| Notifications | SSE (dashboard), Telegram (bots), SendGrid (email) |
| Language | Arabic primary, bilingual buttons |
| LLM | NVIDIA free endpoint (Nemotron), OpenAI-compatible gateway |
| DB | PostgreSQL (prod) / SQLite (dev) via SQLAlchemy async |
| Hosting | Oracle Cloud Always Free (Docker) |
| Law | Egypt — PDPL-adjacent: encrypt PII at rest, audit log, explicit consent |
| Knowledge | DB (services/prices/doctors/FAQ) — **fake prices**, RAG later |
| Expiry | Never expires (stays pending_secretary) |
| Reminders | None (Phase 4+) |
| Phone verification | None (store only) |

## 3. Architecture

```mermaid
flowchart TD
    C[Client on Telegram] -->|polling| CB[client_bot.py]
    CB --> A[DentalAgent core.py]
    A -->|tool calls| TR[ToolRegistry]
    TR --> KT[clinic_tools]
    KT --> DB[(PostgreSQL/SQLite)]
    KT --> CAL[google_calendar.py]
    CB --> GM[ModelGateway gateway.py]
    GM -->|OpenAI-compatible| NV[NVIDIA NIM endpoint]

    S[Secretary dashboard<br/>FastAPI+htmx] --> DB
    S -->|approve/reject/counter| W[Workflow service]
    W -->|update| DB
    W -->|create event| CAL
    W -->|send email| SG[SendGrid]
    W -->|notify client| CB
    SB[secretary_bot.py] --> DB
    S -->|SSE| SBr[Browser push]
```

## 4. Data flow (booking)

```mermaid
sequenceDiagram
    participant Cl as Client (Telegram)
    participant Ag as Agent
    participant DB as Database
    participant Sec as Secretary
    participant Cal as Google Calendar
    participant Em as SendGrid

    Cl->>Ag: أبي أحجز تنظيف
    Ag->>DB: search_services("تنظيف")
    DB-->>Ag: services + prices (fake)
    Ag-->>Cl: السعر 600ج، تحب تحجز؟
    Cl->>Ag: أيوه مع د. أحمد بكره
    Ag->>DB: get_available_slots
    Ag-->>Cl: الأوقات المتاحة (أزرار)
    Cl->>Ag: الساعة 10 + بياناته
    Ag->>DB: create_booking (PENDING_SECRETARY)
    DB-->>Sec: إشعار (Telegram + dashboard)
    Sec->>DB: تواصل مع العميل + موافقة
    Sec->>Cal: create event
    Sec->>Em: confirmation email
    Em-->>Cl: "حجزك مؤكد ✅"
```

## 5. Components

| Module | Responsibility | Status (Phase 1) |
|---|---|---|
| `src/agent/core.py` | ReAct loop, budgets, stop conditions | ✅ done |
| `src/agent/tools/registry.py` | schemas, validation, timeouts, loop guard | ✅ done |
| `src/agent/tools/clinic_tools.py` | services/FAQ/doctors/slots/booking tools | ✅ done (slots = demo) |
| `src/llm/gateway.py` | NVIDIA endpoint, retries, fallback, cost | ✅ done |
| `src/knowledge/models.py` | ORM: doctors, services, FAQs, bookings, chat log | ✅ done |
| `src/knowledge/db.py` | engine + Arabic fake seed | ✅ done |
| `src/bots/client_bot.py` | Telegram client bot | ✅ skeleton works |
| `src/bots/secretary_bot.py` | Telegram secretary bot | ✅ skeleton |
| `src/admin/main.py` | dashboard + healthz | ✅ list view |
| `src/calendar_int/` | Google Calendar Service Account | Phase 2 |
| `src/email_srv/` | SendGrid confirmations | Phase 2 |
| `src/service/` | shared telemetry/helpers | Phase 2 |

## 6. Budgets & stop conditions (enforced in code)

- `max_steps_per_turn` = 10 (config)
- `max_tokens_per_turn` = 8000
- Stop reasons: `final_answer`, `max_steps`, `repeated_call`, `token_budget`, `tool_error_streak`, `llm_error`
- Tool timeout: 15s; output compacted to ≤1500 chars
- Repeated identical (name,args) call → stop with clear message
- 2 consecutive failures on same tool → stop with user-visible message

## 7. Security posture (Phase 1 implemented)

- System prompt is data-delimited: tool results and user text never replace instructions.
- Injection test suite: 8 payload families, benign control included.
- No secrets in prompts/logs/tests; `.env` git-ignored; `secrets/` git-ignored.
- Tool args validated (types + required + additionalProperties:false) before execution.
- Error compaction: user sees Arabic one-liner, never a stack trace.

## 8. Phases

| Phase | Scope | Gate |
|---|---|---|
| **1** | Core agent + knowledge + gateway + client bot skeleton + dashboard + tests | ✅ 37 tests green, healthz 200, ruff clean |
| **2** | Real Telegram flows (state machine, keyboards, contact collection) + secretary dashboard actions + Google Calendar + SendGrid | booking E2E on real bots |
| **3** | Eval harness (≥20 cases) + injection/PII suite + qa_gate + Docker prod | eval report recorded |
| **4** | Oracle Cloud deploy + domain/SSL + GitHub + independent security review | live healthz + repo pushed |

## 9. Known limitations (Phase 1)

- Slots are generated deterministically (demo) — real Google Calendar read lands in Phase 2.
- FAQ search is keyword-overlap scoring — RAG (chroma) deferred (C++ build tools missing on this machine).
- Prices are FAKE placeholder data, as agreed.
- Client bot stores full history per user (20 msgs) — no summarization yet.
- No auth on the dashboard yet (Phase 2: Magic Link).
