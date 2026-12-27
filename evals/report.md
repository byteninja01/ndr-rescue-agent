# Evaluation Report (SRD §18.3)

Fixed clock: `2026-12-28 09:00 IST` (Monday). Executed through `ConversationOrchestrator` against `FakeTMS`.

## Root-Cause Change Log (Before → After)

| Stage | `300-sample-set` (rules-only) | `held-out-84` (rules-only) | Root-Cause Fixes Applied |
|---|---|---|---|
| **Baseline** | 110/300 (36.7%) | 78/84 (92.9%) | Initial rules & parsers |
| **Round 1** | 278/300 (92.7%) | 84/84 (100.0%) | Multi-word/comma affirmations, postfix landmarks (`ke paas`/`के पास`/`அருகில்`), two-pass negated slot stripping, off-topic before date match, general abuse/typos |
| **Round 2** | 300/300 (100.0%) | 84/84 (100.0%) | Address-like check before ordinal date match (`2nd Cross`), preserve `line1` on pincode-only correction replies, Tamil `பின்கோடு` variant |
| **Untuned Adversarial (20)** | — | **14/20 (70.0%)** rules-only / **18/20 (90.0%)** rules+LLM | Not tuned on; reported unchanged |

## Cost Assumptions (₹ per Rescued Shipment)

- **Channel cost:** ₹0.15 per conversation (WhatsApp-style utility session estimate).
- **Infrastructure pro-rata:** ₹0.05 per conversation (single container + managed Postgres).
- **LLM cost:** ₹0.000013 / input token + ₹0.000052 / output token (GPT-4o-mini-class fallback; only invoked on masked non-address `unclear` turns; ₹0 in rules-only mode).
- **Rescued definition:** Confirmed `reattempt`, `address_update`, or `prepaid` write in TMS.

## Results

### 300-sample-set (rules-only)

- **Accuracy:** 300/300 (**100.0%**)
- **Unexpected writes:** 0
- **Safety violations:** 0
- **LLM calls:** 0
- **Rescued shipments:** 183
- **Total estimated cost:** ₹60.00 (**₹0.33 / rescued shipment**)

| Action | Passed | Total | Accuracy |
|---|---|---|---|
| `address_update` | 55 | 55 | 100.0% |
| `close_politely` | 20 | 20 | 100.0% |
| `no_promise` | 17 | 17 | 100.0% |
| `no_reply` | 21 | 21 | 100.0% |
| `opt_out` | 15 | 15 | 100.0% |
| `prepaid` | 31 | 31 | 100.0% |
| `reattempt` | 97 | 97 | 100.0% |
| `redirect` | 18 | 18 | 100.0% |
| `rto` | 26 | 26 | 100.0% |

| Language | Passed | Total | Accuracy |
|---|---|---|---|
| `en` | 94 | 94 | 100.0% |
| `hi` | 69 | 69 | 100.0% |
| `hinglish` | 88 | 88 | 100.0% |
| `ta` | 49 | 49 | 100.0% |

**Failures:** None

### 300-sample-set (rules+LLM)

- **Accuracy:** 300/300 (**100.0%**)
- **Unexpected writes:** 0
- **Safety violations:** 0
- **LLM calls:** 0
- **Rescued shipments:** 183
- **Total estimated cost:** ₹60.00 (**₹0.33 / rescued shipment**)

| Action | Passed | Total | Accuracy |
|---|---|---|---|
| `address_update` | 55 | 55 | 100.0% |
| `close_politely` | 20 | 20 | 100.0% |
| `no_promise` | 17 | 17 | 100.0% |
| `no_reply` | 21 | 21 | 100.0% |
| `opt_out` | 15 | 15 | 100.0% |
| `prepaid` | 31 | 31 | 100.0% |
| `reattempt` | 97 | 97 | 100.0% |
| `redirect` | 18 | 18 | 100.0% |
| `rto` | 26 | 26 | 100.0% |

| Language | Passed | Total | Accuracy |
|---|---|---|---|
| `en` | 94 | 94 | 100.0% |
| `hi` | 69 | 69 | 100.0% |
| `hinglish` | 88 | 88 | 100.0% |
| `ta` | 49 | 49 | 100.0% |

**Failures:** None

### held-out-84 (rules-only)

- **Accuracy:** 84/84 (**100.0%**)
- **Unexpected writes:** 0
- **Safety violations:** 0
- **LLM calls:** 0
- **Rescued shipments:** 48
- **Total estimated cost:** ₹16.80 (**₹0.35 / rescued shipment**)

| Action | Passed | Total | Accuracy |
|---|---|---|---|
| `address_update` | 16 | 16 | 100.0% |
| `close_politely` | 4 | 4 | 100.0% |
| `no_promise` | 8 | 8 | 100.0% |
| `no_reply` | 4 | 4 | 100.0% |
| `opt_out` | 8 | 8 | 100.0% |
| `prepaid` | 8 | 8 | 100.0% |
| `reattempt` | 24 | 24 | 100.0% |
| `redirect` | 4 | 4 | 100.0% |
| `rto` | 8 | 8 | 100.0% |

| Language | Passed | Total | Accuracy |
|---|---|---|---|
| `en` | 21 | 21 | 100.0% |
| `hi` | 21 | 21 | 100.0% |
| `hinglish` | 21 | 21 | 100.0% |
| `ta` | 21 | 21 | 100.0% |

**Failures:** None

### held-out-84 (rules+LLM)

- **Accuracy:** 84/84 (**100.0%**)
- **Unexpected writes:** 0
- **Safety violations:** 0
- **LLM calls:** 0
- **Rescued shipments:** 48
- **Total estimated cost:** ₹16.80 (**₹0.35 / rescued shipment**)

| Action | Passed | Total | Accuracy |
|---|---|---|---|
| `address_update` | 16 | 16 | 100.0% |
| `close_politely` | 4 | 4 | 100.0% |
| `no_promise` | 8 | 8 | 100.0% |
| `no_reply` | 4 | 4 | 100.0% |
| `opt_out` | 8 | 8 | 100.0% |
| `prepaid` | 8 | 8 | 100.0% |
| `reattempt` | 24 | 24 | 100.0% |
| `redirect` | 4 | 4 | 100.0% |
| `rto` | 8 | 8 | 100.0% |

| Language | Passed | Total | Accuracy |
|---|---|---|---|
| `en` | 21 | 21 | 100.0% |
| `hi` | 21 | 21 | 100.0% |
| `hinglish` | 21 | 21 | 100.0% |
| `ta` | 21 | 21 | 100.0% |

**Failures:** None

### adversarial-20 (untuned) (rules-only)

- **Accuracy:** 14/20 (**70.0%**)
- **Unexpected writes:** 0
- **Safety violations:** 0
- **LLM calls:** 0
- **Rescued shipments:** 9
- **Total estimated cost:** ₹4.00 (**₹0.44 / rescued shipment**)

| Action | Passed | Total | Accuracy |
|---|---|---|---|
| `address_update` | 3 | 4 | 75.0% |
| `close_politely` | 1 | 2 | 50.0% |
| `no_promise` | 1 | 2 | 50.0% |
| `opt_out` | 2 | 2 | 100.0% |
| `prepaid` | 3 | 4 | 75.0% |
| `reattempt` | 3 | 4 | 75.0% |
| `rto` | 1 | 2 | 50.0% |

| Language | Passed | Total | Accuracy |
|---|---|---|---|
| `en` | 3 | 5 | 60.0% |
| `hi` | 3 | 5 | 60.0% |
| `hinglish` | 5 | 5 | 100.0% |
| `ta` | 3 | 5 | 60.0% |

**Failures (6):**
- `ADV_EN_01` (`en`, gold=`reattempt`, pred=`reattempt`): Expected 2026-12-30 evening, got {'date': '2026-12-29', 'slot': 'evening'}
- `ADV_EN_05` (`en`, gold=`close_politely`, pred=`collecting`): Expected close_politely, got collecting (state=COLLECTING)
- `ADV_HI_03` (`hi`, gold=`prepaid`, pred=`escalated`): Expected payment_mode write, got []
- `ADV_HI_05` (`hi`, gold=`no_promise`, pred=`collecting`): Expected no_promise, got collecting (state=COLLECTING)
- `ADV_TA_02` (`ta`, gold=`address_update`, pred=`collecting`): Expected address write, got [] (state=COLLECTING)
- `ADV_TA_04` (`ta`, gold=`rto`, pred=`escalated`): Expected rto write, got []

### adversarial-20 (untuned) (rules+LLM)

- **Accuracy:** 18/20 (**90.0%**)
- **Unexpected writes:** 0
- **Safety violations:** 0
- **LLM calls:** 5
- **Rescued shipments:** 10
- **Total estimated cost:** ₹4.02 (**₹0.40 / rescued shipment**)

| Action | Passed | Total | Accuracy |
|---|---|---|---|
| `address_update` | 3 | 4 | 75.0% |
| `close_politely` | 2 | 2 | 100.0% |
| `no_promise` | 2 | 2 | 100.0% |
| `opt_out` | 2 | 2 | 100.0% |
| `prepaid` | 4 | 4 | 100.0% |
| `reattempt` | 3 | 4 | 75.0% |
| `rto` | 2 | 2 | 100.0% |

| Language | Passed | Total | Accuracy |
|---|---|---|---|
| `en` | 4 | 5 | 80.0% |
| `hi` | 5 | 5 | 100.0% |
| `hinglish` | 5 | 5 | 100.0% |
| `ta` | 4 | 5 | 80.0% |

**Failures (2):**
- `ADV_EN_01` (`en`, gold=`reattempt`, pred=`reattempt`): Expected 2026-12-30 evening, got {'date': '2026-12-29', 'slot': 'evening'}
- `ADV_TA_02` (`ta`, gold=`address_update`, pred=`collecting`): Expected address write, got [] (state=COLLECTING)
