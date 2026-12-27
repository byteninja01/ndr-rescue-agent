"""Ops console metrics calculation per SRD §15.3."""

from datetime import UTC, datetime
from statistics import median
from typing import Any

from sqlalchemy.orm import Session

from app.models import NDR, Action, Conversation, LLMCall

CHANNEL_COST_PER_CONV_INR = 0.15
INFRA_COST_PER_CONV_INR = 0.05


def compute_ops_metrics(
    db: Session,
    *,
    brand: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> dict[str, Any]:
    """Compute §15.3 operational metrics and cost-per-rescue with explicit assumptions."""
    q = db.query(Conversation, NDR).join(
        NDR,
        (Conversation.tenant_id == NDR.tenant_id) & (Conversation.ndr_id == NDR.ndr_id),
    )
    if brand:
        q = q.filter(NDR.brand == brand)
    if date_from:
        q = q.filter(Conversation.created_at >= date_from)
    if date_to:
        q = q.filter(Conversation.created_at <= date_to)

    rows = q.all()
    total_convs = len(rows)
    contacted = sum(1 for c, _ in rows if c.state != "CREATED")
    replied = sum(1 for c, _ in rows if c.first_reply_at is not None)

    terminal_states = {"RESOLVED", "CLOSED_ABUSE", "CLOSED_NO_RESPONSE", "OPTED_OUT"}
    resolved_rows = [(c, n) for c, n in rows if c.state in terminal_states or c.resolved_at is not None]
    resolved = len(resolved_rows)

    conv_ids = [c.id for c, _ in rows]
    ndr_keys = {(c.tenant_id, c.ndr_id) for c, _ in rows}

    # Rescued = TMS-confirmed reattempt, address, or payment_mode
    rescued = 0
    if ndr_keys:
        succeeded_actions = (
            db.query(Action)
            .filter(
                Action.status == "succeeded",
                Action.type.in_(["reattempt", "address", "payment_mode"]),
            )
            .all()
        )
        rescued_ndrs = {(a.tenant_id, a.ndr_id) for a in succeeded_actions if (a.tenant_id, a.ndr_id) in ndr_keys}
        rescued = len(rescued_ndrs)

    rescued_pct = round((100.0 * rescued / contacted), 1) if contacted > 0 else 0.0
    containment_count = sum(1 for c, _ in resolved_rows if c.owner == "agent")
    containment_pct = round((100.0 * containment_count / resolved), 1) if resolved > 0 else 0.0

    resolve_mins: list[float] = []
    for c, n in resolved_rows:
        if c.resolved_at and n.attempted_at:
            r_at = c.resolved_at if c.resolved_at.tzinfo else c.resolved_at.replace(tzinfo=UTC)
            a_at = n.attempted_at if n.attempted_at.tzinfo else n.attempted_at.replace(tzinfo=UTC)
            resolve_mins.append(max(0.0, (r_at - a_at).total_seconds() / 60.0))

    median_resolve_min = round(median(resolve_mins), 1) if resolve_mins else None

    llm_cost_inr = 0.0
    if conv_ids:
        llm_rows = db.query(LLMCall).filter(LLMCall.conversation_id.in_(conv_ids)).all()
        llm_cost_inr = sum(r.cost_inr for r in llm_rows)

    channel_cost = total_convs * CHANNEL_COST_PER_CONV_INR
    infra_cost = total_convs * INFRA_COST_PER_CONV_INR
    total_cost_inr = round(llm_cost_inr + channel_cost + infra_cost, 2)
    cost_per_rescue_inr = round((total_cost_inr / rescued), 2) if rescued > 0 else 0.0

    return {
        "total_conversations": total_convs,
        "contacted": contacted,
        "replied": replied,
        "resolved": resolved,
        "rescued": rescued,
        "rescued_pct": rescued_pct,
        "containment_pct": containment_pct,
        "median_time_to_resolve_min": median_resolve_min,
        "cost_per_rescue_inr": cost_per_rescue_inr,
        "cost_flag_above_10": cost_per_rescue_inr > 10.0,
        "total_cost_inr": total_cost_inr,
        "rescued_is_proxy": True,
        "definitions": {
            "contacted": "Conversations with an opening message sent",
            "replied": "Conversations with at least one customer reply",
            "resolved": "Terminal outcome (rescued, RTO confirmed, opted out, or closed)",
            "rescued": "Proxy: TMS-confirmed reattempt, address update, or prepaid switch (sandbox does not report final delivery)",
            "rescued_pct": "rescued / contacted * 100",
            "time_to_resolve": "Median of resolved_at - attempted_at (minutes)",
            "containment": "Resolved without human takeover / resolved * 100",
        },
        "cost_assumptions": {
            "llm_cost_inr": round(llm_cost_inr, 4),
            "channel_cost_per_conv_inr": CHANNEL_COST_PER_CONV_INR,
            "infra_cost_per_conv_inr": INFRA_COST_PER_CONV_INR,
        },
    }
