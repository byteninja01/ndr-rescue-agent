# Architecture — Write-Back & Lost-Response Path

## Lost-Response Recovery Sequence (WB-1 to WB-7)

When the TMS commits a write (`POST /v1/shipments/{awb}/reattempt`) and drops the HTTP response (timeout or `5xx`), `WriteBackService` verifies state via `GET /v1/shipments/{awb}` before retrying with the exact same `Idempotency-Key`:

```mermaid
sequenceDiagram
    participant Orch as Orchestrator / Caller
    participant WB as WriteBackService
    participant DB as SQLite / Postgres (actions, jobs, events)
    participant TMS as TMS Client / Sandbox

    Orch->>WB: execute_write(awb, ndr_id, reattempt, payload)
    WB->>WB: Validate date/slot & compute Idempotency-Key (WB-1)
    WB->>DB: INSERT Action(status="pending", key, encrypted payload) (WB-2)
    DB-->>WB: Committed
    WB->>DB: UPDATE status="sending", attempts=1 + append write_attempted
    WB->>TMS: POST /v1/shipments/{awb}/reattempt (Idempotency-Key)
    Note over TMS: TMS commits REATTEMPT_SCHEDULED, response lost!
    TMS--xWB: Timeout / 5xx (TMSUnavailableError)

    WB->>TMS: GET /v1/shipments/{awb} (PRIORITY_WRITE) (WB-6)
    alt Change visible (status == REATTEMPT_SCHEDULED)
        TMS-->>WB: 200 {status: REATTEMPT_SCHEDULED, next_attempt}
        WB->>DB: UPDATE status="succeeded", confirmed_at + append write_succeeded
        WB-->>Orch: Action(status="succeeded")
    else Change NOT visible
        TMS-->>WB: 200 {status: NDR}
        WB->>TMS: Retry POST with SAME Idempotency-Key & bytes (WB-3)
        alt Still unresolved after max_attempts
            WB->>DB: UPDATE status="unknown" + INSERT Job(reconcile_action) (WB-7)
            WB-->>Orch: Action(status="unknown")
        end
    end
```
