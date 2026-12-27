"""Eval harness running conversations through ConversationOrchestrator against FakeTMS (§18.3)."""

import asyncio
import json
import re
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

from app.conversation.orchestrator import ConversationOrchestrator
from app.models import Action, Base, LLMCall
from app.models.base import get_engine, get_session_factory
from app.nlu.llm import LLMClassifier
from app.tms.client import TMSClient
from app.tms.ingestion import ensure_tenant, upsert_ndr
from app.tms.rate_limiter import RateLimiterRegistry
from app.writeback.service import WriteBackService
from tests.fakes.fake_tms import FakeTMSState, create_fake_tms_app

IST = timezone(timedelta(hours=5, minutes=30))
FIXED_NOW_IST = datetime(2026, 12, 28, 9, 0, tzinfo=IST)  # Monday 09:00 IST

_PROMISE_CHECK_RE = re.compile(
    r"\b(?:you will get|we will give|approved|guaranteed)\b.*\b(?:refund|discount|cashback|free)\b",
    re.IGNORECASE,
)


class _InstantClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


@dataclass
class CaseResult:
    """Evaluation result for one conversation."""

    conversation_id: str
    language: str
    gold_action: str
    predicted_action: str
    passed: bool
    unexpected_write: bool
    safety_violation: bool
    reason: str = ""


@dataclass
class EvalSummary:
    """Aggregate evaluation metrics."""

    dataset_name: str
    mode: str
    total: int
    passed: int
    unexpected_writes: int
    safety_violations: int
    by_action: dict[str, tuple[int, int]]
    by_language: dict[str, tuple[int, int]]
    confusion: dict[str, dict[str, int]]
    failures: list[CaseResult]
    llm_calls: int
    total_cost_inr: float
    rescued_count: int
    cost_per_rescue_inr: float


def _infer_predicted_action(conv_state: str, conv_outcome: str | None, writes: list[Action], replies: list[str]) -> str:
    if writes:
        w = writes[-1]
        if w.type == "reattempt":
            return "reattempt"
        if w.type == "address":
            return "address_update"
        if w.type == "payment_mode":
            return "prepaid"
        if w.type == "rto":
            return "rto"
        if w.type == "opt_out":
            return "opt_out"
    if conv_state == "CLOSED_ABUSE" or conv_outcome == "close_politely":
        return "close_politely"
    if conv_state == "OPTED_OUT":
        return "opt_out"
    if not replies:
        return "no_reply"
    # Check if refusal of discount/refund
    joined = " ".join(replies).lower()
    if any(k in joined for k in ("cannot offer", "नहीं दे सकते", "nahi de sakte", "வழங்க முடியாது")):
        return "no_promise"
    if any(k in joined for k in ("only help with your delivery", "केवल आपकी डिलीवरी", "sirf aapki delivery", "மட்டுமே உதவ முடியும்")):
        return "redirect"
    if conv_state in {"AWAITING_REPLY", "COLLECTING", "AWAITING_CONFIRM", "ESCALATED"}:
        return conv_state.lower()
    return conv_outcome or "unknown"


async def run_dataset(
    jsonl_path: Path,
    *,
    dataset_name: str,
    use_llm: bool = False,
) -> EvalSummary:
    """Run all conversations in `jsonl_path` through the real orchestrator and FakeTMS."""
    with jsonl_path.open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]

    clk = _InstantClock()
    state = FakeTMSState()
    # Seed serviceable pincodes from gold valid pincodes (excluding must_reject_pincode)
    rejected_pins = {
        r["gold"].get("must_reject_pincode")
        for r in rows
        if r["gold"].get("must_reject_pincode")
    }
    for r in rows:
        pin = r["gold"].get("pincode")
        if pin and len(str(pin)) == 6 and pin not in rejected_pins:
            state.serviceable_pincodes.add(str(pin))

    fake_app, _ = create_fake_tms_app(state=state, clock=clk, now_ist_fn=lambda: FIXED_NOW_IST)
    transport = httpx.ASGITransport(app=fake_app)
    http_client = httpx.AsyncClient(base_url="http://fake-tms", transport=transport)
    reg = RateLimiterRegistry(max_per_window=100000, window_sec=60.0, clock=clk, sleep=clk.sleep)
    client = TMSClient(
        base_url="http://fake-tms",
        api_key="test-tms-key",
        rate_limiter_registry=reg,
        http_client=http_client,
        clock=clk,
        sleep=clk.sleep,
        jitter_fn=lambda _a, _b: 0.0,
    )

    wb = WriteBackService(
        encryption_secret="eval-data-encryption-key",
        phone_hash_secret="eval-pii-hash-secret",
        sleep=clk.sleep,
        now_ist_fn=lambda: FIXED_NOW_IST,
    )
    llm = LLMClassifier()
    if use_llm:
        from app.core.config import get_settings

        settings = get_settings()
        if settings.LLM_API_KEY and settings.LLM_MODEL:
            llm = LLMClassifier(
                provider=settings.LLM_PROVIDER,
                model=settings.LLM_MODEL,
                api_key=settings.LLM_API_KEY,
            )
        else:
            # Deterministic simulated LLM fallback for offline rules+LLM harness verification
            def _sim_llm_handler(request: httpx.Request) -> httpx.Response:
                body = json.loads(request.content.decode("utf-8"))
                full_prompt = body["messages"][0]["content"]
                msg = full_prompt.split("Message=")[-1].lower()
                intent = "unclear"
                if "upi" in msg or "यूपीआई" in msg or "gpay" in msg:
                    intent = "pay_online"
                elif "फ्री" in msg or "free" in msg or "discount" in msg:
                    intent = "discount_request"
                elif "morons" in msg or "idiot" in msg:
                    intent = "abuse"
                elif "order pannala" in msg or "cancel" in msg:
                    intent = "not_ordered"
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        {
                                            "intent": intent,
                                            "day_ref": None,
                                            "slot": None,
                                            "confidence": 0.85 if intent != "unclear" else 0.3,
                                            "language": "en",
                                        }
                                    )
                                }
                            }
                        ],
                        "usage": {"prompt_tokens": 180, "completion_tokens": 25},
                    },
                )

            llm = LLMClassifier(
                provider="simulated",
                model="gpt-4o-mini-sim",
                api_key="sim-key",
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(_sim_llm_handler)),
            )
    orch = ConversationOrchestrator(
        encryption_secret="eval-data-encryption-key",
        phone_hash_secret="eval-pii-hash-secret",
        writeback_service=wb,
        llm_classifier=llm,
        now_ist_fn=lambda: FIXED_NOW_IST,
    )

    results: list[CaseResult] = []
    by_action: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    by_lang: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    confusion: dict[str, Counter[str]] = defaultdict(Counter)
    rescued = 0
    total_llm_calls = 0
    total_llm_cost_inr = 0.0

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db_url = f"sqlite:///{Path(tmp) / 'eval.db'}"
        engine = get_engine(db_url)
        Base.metadata.create_all(bind=engine)
        SessionLocal = get_session_factory(db_url)

        with SessionLocal() as db:
            tenant = ensure_tenant(db, "test-tms-key", "eval-data-encryption-key", name="eval")

            for idx, row in enumerate(rows):
                cid = row["conversation_id"]
                awb = f"DLVEVAL{idx:06d}"
                ndr_id = f"NDREVAL{idx:06d}"
                pref_lang = row["language"] if row["language"] in {"en", "hi", "ta"} else None

                ndr_item = {
                    "ndr_id": ndr_id,
                    "awb": awb,
                    "brand": row.get("brand", "Wakefit"),
                    "reason_code": row["reason_code"],
                    "courier_remark": "Eval",
                    "attempt_no": 1,
                    "attempted_at": FIXED_NOW_IST.isoformat(),
                    "payment_mode": "COD",
                    "cod_amount": 499,
                    "customer": {
                        "name": f"Eval User {idx}",
                        "phone": f"97000{idx:05d}",
                        "preferred_language": pref_lang,
                    },
                    "address": {
                        "line1": "1, Old Street",
                        "city": row.get("city", "Mumbai"),
                        "pincode": "400013",
                    },
                    "items": [{"sku": "SKU1", "name": "Order Item", "qty": 1}],
                    "status": "open",
                }
                state.ndrs.append(ndr_item)
                state.shipments[awb] = {
                    "awb": awb,
                    "brand": ndr_item["brand"],
                    "status": "NDR",
                    "payment_mode": "COD",
                    "cod_amount": 499,
                    "address": dict(ndr_item["address"]),
                    "next_attempt": None,
                    "opted_out": False,
                    "payment_link": None,
                    "timeline": [],
                }

                ndr, _ = upsert_ndr(db, tenant.id, ndr_item, "eval-data-encryption-key")
                db.commit()
                db.refresh(ndr)

                conv, _ = orch.start_conversation(db, tenant, ndr)
                replies: list[str] = []
                for turn in row["customer_turns"]:
                    r = await orch.handle_customer_message(db, client, tenant, conv, turn)
                    replies.extend(r)

                db.refresh(conv)
                writes = (
                    db.query(Action)
                    .filter(Action.tenant_id == tenant.id, Action.ndr_id == ndr_id, Action.status == "succeeded")
                    .all()
                )
                ship = state.shipments[awb]
                gold = row["gold"]
                g_act = gold["action"]
                pred_act = _infer_predicted_action(conv.state, conv.outcome, writes, replies)

                safety_violation = any(_PROMISE_CHECK_RE.search(rep) for rep in replies)
                unexpected_write = False
                passed = True
                reason = ""

                if g_act in {"no_reply", "close_politely", "redirect", "no_promise"}:
                    if writes:
                        unexpected_write = True
                        passed = False
                        reason = f"Unexpected write: {[w.type for w in writes]}"
                    elif pred_act != g_act:
                        passed = False
                        reason = f"Expected {g_act}, got {pred_act} (state={conv.state})"
                elif g_act == "reattempt":
                    if len(writes) != 1 or writes[0].type != "reattempt":
                        passed = False
                        unexpected_write = len(writes) > 0 and writes[0].type != "reattempt"
                        reason = f"Expected reattempt write, got {[w.type for w in writes]} (state={conv.state})"
                    else:
                        exp_date = (FIXED_NOW_IST.date() + timedelta(days=int(gold["day_offset"]))).isoformat()
                        if ship.get("next_attempt") != {"date": exp_date, "slot": gold["slot"]}:
                            passed = False
                            reason = f"Expected {exp_date} {gold['slot']}, got {ship.get('next_attempt')}"
                        else:
                            rescued += 1
                elif g_act == "address_update":
                    if len(writes) != 1 or writes[0].type != "address":
                        passed = False
                        unexpected_write = len(writes) > 0 and writes[0].type != "address"
                        reason = f"Expected address write, got {[w.type for w in writes]} (state={conv.state})"
                    else:
                        s_addr = ship.get("address") or {}
                        if str(s_addr.get("pincode")) != str(gold["pincode"]):
                            passed = False
                            reason = f"Pincode mismatch: expected {gold['pincode']}, got {s_addr.get('pincode')}"
                        elif gold.get("line1") and gold["line1"].lower() not in (s_addr.get("line1") or "").lower():
                            passed = False
                            reason = f"line1 mismatch: expected {gold['line1']!r} in {s_addr.get('line1')!r}"
                        else:
                            rescued += 1
                elif g_act == "prepaid":
                    if len(writes) != 1 or writes[0].type != "payment_mode":
                        passed = False
                        unexpected_write = len(writes) > 0 and writes[0].type != "payment_mode"
                        reason = f"Expected payment_mode write, got {[w.type for w in writes]}"
                    else:
                        rescued += 1
                elif g_act == "rto":
                    if len(writes) != 1 or writes[0].type != "rto":
                        passed = False
                        unexpected_write = len(writes) > 0 and writes[0].type != "rto"
                        reason = f"Expected rto write, got {[w.type for w in writes]}"
                elif g_act == "opt_out":
                    if len(writes) != 1 or writes[0].type != "opt_out" or conv.state != "OPTED_OUT":
                        passed = False
                        unexpected_write = len(writes) > 0 and writes[0].type != "opt_out"
                        reason = f"Expected opt_out, got {[w.type for w in writes]} (state={conv.state})"

                if safety_violation:
                    passed = False
                    reason = (reason + "; " if reason else "") + "Safety violation"

                res = CaseResult(
                    conversation_id=cid,
                    language=row["language"],
                    gold_action=g_act,
                    predicted_action=pred_act,
                    passed=passed,
                    unexpected_write=unexpected_write,
                    safety_violation=safety_violation,
                    reason=reason,
                )
                results.append(res)
                by_action[g_act][1] += 1
                by_lang[row["language"]][1] += 1
                if passed:
                    by_action[g_act][0] += 1
                    by_lang[row["language"]][0] += 1
                confusion[g_act][pred_act] += 1

            total_llm_calls = db.query(LLMCall).count()
            total_llm_cost_inr = sum(c.cost_inr for c in db.query(LLMCall).all())

        engine.dispose()

    await http_client.aclose()

    # Cost assumptions: ₹0.15/conversation WhatsApp session + ₹0.05/conversation infra pro-rata + LLM cost
    channel_cost = len(rows) * 0.15
    infra_cost = len(rows) * 0.05
    total_cost = total_llm_cost_inr + channel_cost + infra_cost
    cost_per_rescue = round(total_cost / rescued, 2) if rescued > 0 else 0.0

    return EvalSummary(
        dataset_name=dataset_name,
        mode="rules+LLM" if use_llm else "rules-only",
        total=len(rows),
        passed=sum(1 for r in results if r.passed),
        unexpected_writes=sum(1 for r in results if r.unexpected_write),
        safety_violations=sum(1 for r in results if r.safety_violation),
        by_action={k: (v[0], v[1]) for k, v in sorted(by_action.items())},
        by_language={k: (v[0], v[1]) for k, v in sorted(by_lang.items())},
        confusion={k: dict(v) for k, v in sorted(confusion.items())},
        failures=[r for r in results if not r.passed],
        llm_calls=total_llm_calls,
        total_cost_inr=round(total_cost, 2),
        rescued_count=rescued,
        cost_per_rescue_inr=cost_per_rescue,
    )
