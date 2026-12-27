# Dellivery NDR Rescue — Operations Runbook

## 1. Wrong-Reschedule Incident Procedure (SRD §21)

If a customer or ops agent reports that a shipment was rescheduled to the wrong date or slot:

1. **Take over immediately:** Open the conversation in the Ops Console (`/ops`) and click **Takeover** so the automated agent stays silent (`state=HUMAN`).
2. **Read the full timeline:** Inspect the masked **Timeline** and **Actions & Idempotency** panels. Verify:
   - Customer's masked words (`message_in`)
   - Parsed intent/slot (`intent_detected`)
   - Resolved IST date & confirmation (`confirmation_requested`, `confirmed`)
   - TMS `idempotency_key`, `attempts`, and response (`write_attempted`, `write_succeeded` / `write_rejected` / `write_unknown`).
3. **Classify the root cause:**
   - Customer changed mind after confirmation (WB-10)
   - Date/slot parse error (e.g. relative date or negated slot)
   - Timezone (`Asia/Kolkata`) or Sunday boundary error
   - Duplicate write / lost-response mismatch
   - Manual ops error.
4. **Correct via reviewed manual step:** Coordinate with the TMS team (`Karan`); **do not blindly send a second reschedule** because `actions` enforces one non-rejected write per `(tenant, ndr_id, type)`.
5. **Report to Ops Head (`Ritu`):** Summarize what happened, affected AWB(s), root cause classification, and the remediation.
6. **Add a regression test:** Add the exact failing utterance/scenario to `tests/unit/test_nlu_and_templates.py` or `tests/integration/test_writeback.py` before deploying the fix.

---

## 2. Capacity Limit & Rate-Limit Operations (SRD §17)

- The TMS enforces **30 requests/minute per API key**. Our `KeyRateLimiter` budgets **28 req/min** across all tasks in the single app process.
- Each rescue takes **2–4 TMS calls** (read/refresh, pincode check, write, and verification read on failure), capping throughput at **7–14 resolutions/minute per key** (less while initial 40-page polling runs).
- **Mitigations active:** Priority lanes (`WRITE > CONVERSATION > POLL`), 24h pincode cache, per-turn shipment cache, webhook AWB hints, and polling-only circuit breaker.
- **Production action:** Request a higher per-key limit from TMS engineering before onboarding additional brands.

---

## 3. Week-1 Rollout Measures & Kill Switch (SRD §22)

- **Kill switch:** Set `OUTBOUND_ENABLED=false` (default) to immediately halt automated outbound conversation starts while keeping inbound chat and eval hooks working.
- **Week-1 metrics to monitor daily:**
  - Reach time (p95 < 30 min)
  - Reply rate by language (`en`, `hi`, `hinglish`, `ta`)
  - Confirmation-to-write success rate
  - `unknown` and `rejected` write counts
  - Escalation rate & reasons
  - Opt-out rate (`opt_outs` table) & complaint count
  - Duplicate re-attempts (target: **0**)
  - Re-attempt delivery success & cost per rescue (target: **≤ ₹10**).
- **Rollout plan:** Enable `OUTBOUND_ENABLED=true` for 1–2 pilot brands first with daily manual review of a sample of masked transcripts.
