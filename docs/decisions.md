# Architecture Decisions Log (SRD §25)

Every `[D#]` default decision from SRD §25 is recorded below alongside what was actually implemented.

| ID | SRD Default | What Was Built | Rationale & Trade-off |
|---|---|---|---|
| **D1** | LLM only reads; templates write | `LLMClassifier` (`app/nlu/llm.py`) returns strict JSON `{intent, day_ref, slot, confidence, language}` on masked text only; all replies come from `app/conversation/templates.py`. | Structurally eliminates false promises (`SAFE-5`) at the cost of slightly less conversational warmth. |
| **D2** | FastAPI, Postgres, React | Python 3.12 + FastAPI + SQLAlchemy/Alembic (SQLite local/tests, Postgres 16 in Docker/prod) + React/Vite SPA (`web/`). | Single Docker image serves both API and static frontend; deterministic and easy to test. |
| **D3** | Reminder after 30 min | `REMINDER_AFTER_MIN=30`, `HANDOFF_AFTER_MIN=60` in `app/core/config.py` and `app/scheduler/worker.py`. | Balances fast resolution against avoiding customer spam. |
| **D4** | Outbound off by default | `OUTBOUND_ENABLED=false` by default; `run_outbound_batch` enforces batch cap (`20`). | Prevents accidental mass outbound of 2,000+ chats on first sync. |
| **D5** | Changes after a write go to a human | `WriteBackService` (`WB-10`) raises `WriteConflictError` if an `Action` of the same type already `succeeded`. | Prevents double-booking couriers; human desk resolves post-confirmation changes. |
| **D6** | Address/prepaid do not also reschedule | `address_update` and `prepaid` execute only `POST /address` or `POST /payment-mode` (no paired `reattempt`). | Matches eval gold expectations; `docs/tms-observed.md` notes that the sandbox leaves `next_attempt: null` after these writes. |
| **D7** | Actionable request beats abuse | `classify_by_rules` checks actionable intents before pure `abuse`. | Saves rescues when frustrated customers still state a valid slot or action. |
| **D8** | Bilingual opener when language unknown | `choose_opening_language` appends a one-line Hinglish hint when `preferred_language` is null. | Increases reply rate without cluttering known-language openers. |
| **D9** | Landmark optional after one ask | `Orchestrator._handle_address_slots` asks for landmark once (`ask_landmark_once`) if missing, then proceeds on `"none"`/`"नहीं"`/`"இல்லை"`. | Avoids drop-offs when customers have no landmark. |
| **D10** | Quiet hours on | `is_quiet_hours_ist` (21:00–09:00 IST) defers proactive reminders and outbound starts to 09:00 IST; eval hooks run synchronously regardless. | Respects customer sleep while keeping automated grading deterministic. |
| **D11** | PII masked in console with reveal | Ops console shows masked phone/address by default; `POST /api/ops/conversations/{id}/reveal` logs `pii_revealed` to the timeline. | Minimizes PII exposure while unblocking desk agents when needed. |
