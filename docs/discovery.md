# Dellivery NDR Rescue — Discovery Note

**Pilot Scope:** 4-week pilot for Dellivery's D2C brands  
**Prepared for:** Ritu Malhotra (Head of Last-Mile Ops), Fatima (NDR Desk Lead), Karan (TMS Engineering)

---

## 1. The Problem & Today's Process

About 18% of Dellivery's Cash-on-Delivery (COD) shipments fail on the first delivery attempt, generating a Non-Delivery Report (NDR) for reasons such as customer unreachable, wrong address, future delivery request, COD not ready, or customer refusal. Each failed order that turns into a Return-to-Origin (RTO) costs the brand ₹150–₹200 in two-way freight, causing brand churn.

Today, a 40-person NDR desk in Gurugram manually calls customers from spreadsheets. They reach only ~35% of customers—often after the courier has already marked the shipment for return.

## 2. Users

- **Customer:** Receives a WhatsApp-style chat link after a failed attempt. Replies in English, Hindi (Devanagari), Hinglish (Roman), or Tamil; may be rushed, confused, or upset.
- **NDR Desk Agent:** Monitors live chats in the Ops Console, handles escalations (e.g., silent customers, repeated errors), and can take over any conversation.
- **Ops Head (Ritu):** Tracks RTO reduction, rescue rate, time to resolve, cost per rescued shipment, and audit trails for any incident.
- **TMS Engineer (Karan):** Needs strict rate-limit compliance (no 429 storms), zero duplicate reschedules, and clean idempotency.
- **Courier (Indirect):** Receives updated slot, address, or prepaid status on the next delivery run.

## 3. Success Metrics (4-Week Pilot Targets)

| Metric | Definition | Baseline | 4-Week Target |
|---|---|---|---|
| **RTO rate** | RTO shipments / total NDR shipments (pilot brands) | 31% | Below 24% |
| **Re-attempt success** | Delivered re-attempts / scheduled re-attempts | — | Above 70% |
| **Median time to resolve** | `resolved_at - attempted_at` (NDR to terminal outcome) | — | Under 2 hours |
| **Reach time (p95)** | `first_message_sent_at - attempted_at` | Hours / missed | Under 30 minutes |
| **Contact rate** | Conversations with ≥1 customer reply / started | ~35% | Report & improve |
| **Cost per rescue** | (LLM + channel + infra estimate) / rescued shipments | — | At or below ₹10 |

*Note:* The TMS sandbox does not report final delivery completion. Until production delivery data is connected, **"rescued"** is a proxy (TMS-confirmed reattempt, address update, or switch to prepaid).

## 4. Scope & Non-Scope

### In Scope (Pilot)
- Automated NDR ingestion (paginated polling + webhook hints) and WhatsApp-style web chat within 30 minutes (subject to 21:00–09:00 IST quiet hours).
- Multilingual chat (`en`, `hi`, `hinglish`, `ta`) with deterministic state machine, rules-first NLU (LLM fallback on masked text only), and template replies.
- Confirmed TMS write-backs (reattempt slot, address with pincode check, prepaid switch, RTO, opt-out) with idempotency and full event timeline.
- Ops Console with live list, filters, conversation view, human takeover, and metrics/cost tracking.
- Safety controls: PII masking in LLM prompts/logs, encryption at rest, `STOP` opt-out, zero refund/discount promises.

### Out of Scope
- Official WhatsApp Business API onboarding, real payment collection (handled by TMS payment link), refunds, discounts, order cancellation beyond RTO, courier mobile app changes, multi-desk RBAC, and native mobile apps.

## 5. Capacity Limit & Mitigations

The legacy TMS enforces **30 requests/minute per API key** (our client budgets **28/min** for safety). A single rescue typically takes **2–4 TMS calls** (read/refresh, pincode check, write, and verification read on failure). At 28 req/min, throughput is capped at **7–14 resolutions per minute per key**—and less while initial 40-page polling is running.

**Mitigations:**
1. **Priority lanes:** Writes and verification reads take priority over live chat reads, which take priority over background polling.
2. **Caching:** 24-hour cache on pincode serviceability and per-turn cache on shipment reads (invalidated on write).
3. **Webhook hints:** Use `/v1/webhooks` to fetch single AWBs instead of frequent full-list polling.
4. **Production ask:** Request a higher per-key rate limit from Karan's TMS team before scaling beyond pilot brands.

## 6. Key Risks & Mitigations

| Risk | Mitigation |
|---|---|
| **Double reschedule (courier penalty)** | Commit action row before HTTP call; deterministic `Idempotency-Key`; verify via `GET /shipments/{awb}` on lost response. |
| **Wrong date or address written** | Explicit customer confirmation required; strict IST date validation (today..+3, no Sundays); pincode check before address write. |
| **Messaging after `STOP`** | Deterministic opt-out check at the single send gate; HMAC phone hash blocks future shipments. |
| **PII leak to third-party LLM** | Mask phone/PII before LLM calls; never send address-like text to LLM; global log masking filter. |
| **False promises (refunds/discounts)** | Replies are templates only; LLM never generates free-form customer text. |
| **Accidental mass outbound** | `OUTBOUND_ENABLED=false` by default until tested; quiet hours (21:00–09:00 IST) defer night sends. |
