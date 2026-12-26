# TMS Sandbox Observed Behaviour

**Base URL:** `https://d2fx6o52qv8n2b.cloudfront.net`  
**Probe Date (IST):** 2026-12-27  
**Rate Limit:** Stayed under 20 req/min (~3.3 s between requests).  
**Redaction:** `Authorization: Bearer [REDACTED]`, customer names (`[REDACTED_NAME]`), phones (`[REDACTED_PHONE]`), and street addresses (`[REDACTED_ADDRESS]`) are redacted.

---

## Summary of Key Observations & Differences vs. SRD

1. **NDR list wrapper:** `GET /v1/ndr` returns `{"data": [...], "page": 1, "per_page": 2, "total": 2000, "next_page": 2}` (key is `data`, not `items`).
2. **Unknown AWB:** `GET /v1/ndr?awb=UNKNOWN_AWB_999999` returns `200` with `data: []`, whereas `GET /v1/shipments/UNKNOWN_AWB_999999` returns `404` (`{"error": {"code": "NOT_FOUND", "message": "No such shipment"}}`).
3. **Pincode endpoint (`GET /v1/pincodes/{pincode}`):**
   - Always returns `200` for valid, unserviceable, and malformed 5-digit pincodes, distinguished by `{"pincode", "valid", "serviceable"}`.
   - **Does NOT return `city`**. Per SRD §8.6, `city` must fall back to the existing shipment's `address.city` when not provided by the customer.
4. **Random 500s:** Observed a `500` on `GET /v1/pincodes/12345` (attempt 1), which succeeded (`200`) on retry (attempt 2).
5. **Reattempt validation errors:** Both Sunday dates and out-of-range/past dates return `422` with `{"error": {"code": "SUNDAY" | "BAD_DATE", "message": "..."}}`.
6. **Idempotency-Key behaviour:** Reusing the same `Idempotency-Key` with the **same** or a **different** request body returns `200` with the **original cached response** (no `409`/`422` conflict). Hashing the canonical payload into `idempotency_key` (WB-1) is essential to prevent accidental key reuse across different payloads.
7. **Address & Payment-Mode writes alone (§7.2 check):**
   - `POST /v1/shipments/{awb}/address` updates the shipment's `address` and appends `ADDRESS_UPDATED` to `timeline`, but shipment `status` remains `"NDR"`, `next_attempt` remains `null`, and `GET /v1/ndr?awb=...` remains `"status": "open"`.
   - `POST /v1/shipments/{awb}/payment-mode` sets `payment_mode: "PREPAID_PENDING"`, generates `payment_link`, and appends `PAYMENT_LINK_SENT` to `timeline`, but shipment `status` remains `"NDR"`, `next_attempt` remains `null`, and `GET /v1/ndr?awb=...` remains `"status": "open"`.
   - **Implication for [D6]:** Neither write triggers a new delivery attempt on its own in the sandbox. Keeping [D6] (single write per gold action) aligns with the eval dataset, but in production ops/desk should know that address/prepaid updates do not auto-schedule `next_attempt`.

---

## Recorded Requests & Responses

### 1. `POST /v1/sandbox/tenants`
**Request:** `{"name": "dellivery-ndr-phase1-probe"}`  
**Status:** `201`  
**Response:**
```json
{
  "tenant_id": "[REDACTED]",
  "api_key": "[REDACTED]",
  "ndr_events": 2000
}
```

### 2. `GET /v1/ndr?status=open&page=1&per_page=2`
**Status:** `200`  
**Response:**
```json
{
  "data": [
    {
      "ndr_id": "NDR7BA100001",
      "awb": "DLV7BA1100000",
      "brand": "Wakefit",
      "reason_code": "CUSTOMER_NOT_REACHABLE",
      "courier_remark": "Phone switched off, no answer at door",
      "attempt_no": 2,
      "attempted_at": "2026-12-23T12:22:42.839Z",
      "payment_mode": "COD",
      "cod_amount": 399,
      "customer": {
        "name": "[REDACTED_NAME]",
        "phone": "[REDACTED_PHONE]",
        "preferred_language": null
      },
      "address": {
        "line1": "[REDACTED_ADDRESS]",
        "city": "Mumbai",
        "pincode": "400013"
      },
      "items": [{"sku": "SKU8413", "name": "[REDACTED_NAME]", "qty": 1}]
    }
  ],
  "page": 1,
  "per_page": 2,
  "total": 2000,
  "next_page": 2
}
```

### 3. Unknown AWB (`GET /v1/ndr?awb=UNKNOWN_AWB_999999` & `GET /v1/shipments/UNKNOWN_AWB_999999`)
- `GET /v1/ndr?awb=UNKNOWN_AWB_999999` → **200**:
  ```json
  {"data": [], "page": 1, "per_page": 1, "total": 0, "next_page": null}
  ```
- `GET /v1/shipments/UNKNOWN_AWB_999999` → **404**:
  ```json
  {"error": {"code": "NOT_FOUND", "message": "No such shipment"}}
  ```

### 4. Pincodes (`GET /v1/pincodes/{pincode}`)
- `560038` (valid, serviceable) → **200**:
  ```json
  {"pincode": "560038", "valid": true, "serviceable": true}
  ```
- `999999` (valid 6-digit, unserviceable) → **200**:
  ```json
  {"pincode": "999999", "valid": true, "serviceable": false}
  ```
- `12345` (malformed 5-digit; attempt 1 returned `500`, attempt 2 succeeded) → **200**:
  ```json
  {"pincode": "12345", "valid": false, "serviceable": false}
  ```

### 5. Webhooks (`POST /v1/webhooks`)
**Request:** `{"url": "https://example.com/api/webhooks/tms/test"}`  
**Status:** `200`  
**Response:** `{"url": "https://example.com/api/webhooks/tms/test"}`

### 6. Sandbox NDR Creation (`POST /v1/sandbox/ndr`)
**Request:** `{"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en", "customer_name": "[REDACTED_NAME]"}`  
**Status:** `201`  
**Response:** Returns full NDR object with generated `ndr_id` (`NDRSE629176D`) and `awb` (`DLVSB8B03224`).

### 7. Reattempt & Error Cases (`POST /v1/shipments/{awb}/reattempt`)
- **Sunday date** (`{"date": "2026-12-27", "slot": "morning", "note": "probe sunday"}`) → **422**:
  ```json
  {"error": {"code": "SUNDAY", "message": "No deliveries on Sunday"}}
  ```
- **Past date** (`{"date": "2026-12-25", "slot": "morning", "note": "probe past"}`) → **422**:
  ```json
  {"error": {"code": "BAD_DATE", "message": "date must be between 2026-12-27 and 2026-12-30"}}
  ```
- **Valid date** (`{"date": "2026-12-28", "slot": "morning", "note": "probe valid"}`, `Idempotency-Key: probe-idem-1`) → **200**:
  ```json
  {
    "awb": "DLVSB8B03224",
    "status": "REATTEMPT_SCHEDULED",
    "next_attempt": {"date": "2026-12-28", "slot": "morning"},
    "address": {"line1": "[REDACTED_ADDRESS]", "city": "Mumbai", "pincode": "400013"},
    "payment_mode": "COD",
    "payment_link": null,
    "opted_out": false
  }
  ```
- **Same `Idempotency-Key` + same body** → **200** (identical response).
- **Same `Idempotency-Key` + DIFFERENT body** (`slot: "evening"`) → **200** (still returns original `slot: "morning"` response).

### 8. Address Update & Status Check (`POST /v1/shipments/{awb}/address`)
- **Before (`GET /v1/shipments/DLVS4DDF5D3B`):** `status: "NDR"`, `next_attempt: null`, `timeline: [{"at": "...", "event": "DELIVERY_FAILED", "detail": "ADDRESS_ISSUE"}]`.
- **Write (`POST /v1/shipments/DLVS4DDF5D3B/address`):** `{"line1": "[REDACTED_ADDRESS]", "landmark": "Near City Park", "city": "Bengaluru", "pincode": "560038"}` → **200** (`status: "NDR"`, `next_attempt: null`, updated `address`).
- **After (`GET /v1/shipments/DLVS4DDF5D3B`):** `status: "NDR"`, `next_attempt: null`, `timeline` includes `ADDRESS_UPDATED`. `GET /v1/ndr?awb=DLVS4DDF5D3B` still has `status: "open"`.

### 9. Payment Mode Switch & Status Check (`POST /v1/shipments/{awb}/payment-mode`)
- **Write (`POST /v1/shipments/DLVS5D3CF46C/payment-mode`):** `{"mode": "prepaid"}` → **200**:
  ```json
  {
    "awb": "DLVS5D3CF46C",
    "status": "NDR",
    "next_attempt": null,
    "address": {"line1": "[REDACTED_ADDRESS]", "city": "Mumbai", "pincode": "400013"},
    "payment_mode": "PREPAID_PENDING",
    "payment_link": "https://pay.dellivery.example/DLVS5D3CF46C",
    "opted_out": false
  }
  ```
- **After (`GET /v1/shipments/DLVS5D3CF46C`):** `status: "NDR"`, `next_attempt: null`, `payment_mode: "PREPAID_PENDING"`, `timeline` includes `PAYMENT_LINK_SENT`. `GET /v1/ndr?awb=DLVS5D3CF46C` still has `status: "open"`.

### 10. RTO (`POST /v1/shipments/{awb}/rto`)
- **Request:** `{"reason": "refused"}` → **200**: `status: "RTO_CONFIRMED"`, `next_attempt: null`.

### 11. Opt-out (`POST /v1/shipments/{awb}/opt-out`)
- **Request:** `{}` → **200**: `status: "NDR"`, `opted_out: true`.
