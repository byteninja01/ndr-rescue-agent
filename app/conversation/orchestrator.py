"""Deterministic conversation state machine & orchestrator (SRD §8, §9, P1-P5)."""

import asyncio
import json
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.conversation.language import choose_opening_language, detect_language
from app.conversation.templates import render_template
from app.core.security import decrypt_text, encrypt_json, hash_phone
from app.models import NDR, Conversation, LLMCall, Message, OptOut, Tenant
from app.nlu.address import extract_address_fields
from app.nlu.dates import parse_date_and_slot
from app.nlu.llm import LLMClassifier
from app.nlu.rules import classify_by_rules, is_no_landmark, is_opt_out
from app.safety.masking import KnownPII, mask_text
from app.tms.client import TMSClient, TMSError
from app.writeback.service import WriteBackService, WriteConflictError
from app.writeback.timeline import append_event
from app.writeback.validators import ValidationError

IST = timezone(timedelta(hours=5, minutes=30))

_OPENING_TEMPLATE_BY_REASON = {
    "CUSTOMER_NOT_REACHABLE": "open_customer_not_reachable",
    "FUTURE_DELIVERY_REQUESTED": "open_future_delivery_requested",
    "ADDRESS_ISSUE": "open_address_issue",
    "COD_NOT_READY": "open_cod_not_ready",
    "CUSTOMER_REFUSED": "open_customer_refused",
}


class ConversationLockRegistry:
    """Per-conversation asyncio locks to serialize concurrent messages (§11.2)."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    def for_conversation(self, conversation_id: str) -> asyncio.Lock:
        """Return asyncio.Lock for the given conversation_id."""
        lock = self._locks.get(conversation_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[conversation_id] = lock
        return lock


_DEFAULT_CONV_LOCKS = ConversationLockRegistry()


class ConversationOrchestrator:
    """Single orchestrator entrypoint shared by web chat, eval hooks, and tests (P5)."""

    def __init__(
        self,
        *,
        encryption_secret: str,
        phone_hash_secret: str,
        writeback_service: WriteBackService,
        llm_classifier: LLMClassifier | None = None,
        lock_registry: ConversationLockRegistry | None = None,
        now_ist_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.encryption_secret = encryption_secret
        self.phone_hash_secret = phone_hash_secret
        self.writeback = writeback_service
        self.llm = llm_classifier or LLMClassifier()
        self._locks = lock_registry or _DEFAULT_CONV_LOCKS
        self._now_ist_fn = now_ist_fn

    def _now_ist(self) -> datetime:
        if self._now_ist_fn:
            return self._now_ist_fn()
        return datetime.now(IST)

    def _decrypt_pii(self, ndr: NDR) -> tuple[dict[str, Any], KnownPII]:
        raw = json.loads(decrypt_text(ndr.pii_encrypted, self.encryption_secret))
        cust = raw.get("customer") or {}
        addr = raw.get("address") or {}
        known = KnownPII(
            names=(cust["name"],) if cust.get("name") else (),
            phones=(cust["phone"],) if cust.get("phone") else (),
            addresses=(addr["line1"],) if addr.get("line1") else (),
        )
        return raw, known

    def _load_slots(self, conv: Conversation) -> dict[str, Any]:
        if not conv.slots_encrypted:
            return {}
        return json.loads(decrypt_text(conv.slots_encrypted, self.encryption_secret))

    def _save_slots(self, conv: Conversation, slots: dict[str, Any]) -> None:
        conv.slots_encrypted = encrypt_json(slots, self.encryption_secret)

    def _add_outbound(
        self,
        db: Session,
        conv: Conversation,
        text: str,
        known_pii: KnownPII,
    ) -> None:
        masked = mask_text(text, known_pii=known_pii)
        db.add(
            Message(
                conversation_id=conv.id,
                direction="outbound",
                sender="agent",
                text_encrypted=encrypt_json({"text": text}, self.encryption_secret),
                text_masked=masked,
            )
        )
        append_event(
            db,
            tenant_id=conv.tenant_id,
            awb=conv.awb,
            actor="agent",
            event_type="message_out",
            detail={"text": masked, "state": conv.state},
            known_pii=known_pii,
        )

    def start_conversation(
        self,
        db: Session,
        tenant: Tenant,
        ndr: NDR,
    ) -> tuple[Conversation, list[str]]:
        """Start or return existing conversation for (tenant, ndr)."""
        existing = (
            db.query(Conversation)
            .filter(Conversation.tenant_id == tenant.id, Conversation.ndr_id == ndr.ndr_id)
            .one_or_none()
        )
        if existing is not None:
            if existing.state == "OPTED_OUT":
                return existing, []
            first_msg = (
                db.query(Message)
                .filter(
                    Message.conversation_id == existing.id,
                    Message.direction == "outbound",
                )
                .order_by(Message.id.asc())
                .first()
            )
            if first_msg:
                data = json.loads(decrypt_text(first_msg.text_encrypted, self.encryption_secret))
                return existing, [data["text"]]
            return existing, []

        pii, known = self._decrypt_pii(ndr)
        cust = pii.get("customer") or {}
        phone = cust.get("phone") or ""
        p_hash = hash_phone(phone, self.phone_hash_secret) if phone else ""

        opted_out = False
        if p_hash:
            opted_out = (
                db.query(OptOut)
                .filter(OptOut.tenant_id == tenant.id, OptOut.phone_hash == p_hash)
                .first()
                is not None
            )

        lang, bilingual = choose_opening_language(ndr.preferred_language)
        conv = Conversation(
            id=str(uuid.uuid4()),
            tenant_id=tenant.id,
            awb=ndr.awb,
            ndr_id=ndr.ndr_id,
            state="OPTED_OUT" if opted_out else "AWAITING_REPLY",
            language=lang,
            outcome="opt_out" if opted_out else None,
            chat_token=secrets.token_urlsafe(24),
            owner="agent",
        )
        db.add(conv)
        append_event(
            db,
            tenant_id=tenant.id,
            awb=ndr.awb,
            actor="system",
            event_type="conversation_started",
            detail={"ndr_id": ndr.ndr_id, "language": lang, "opted_out": opted_out},
            known_pii=known,
        )

        if opted_out:
            db.commit()
            db.refresh(conv)
            return conv, []

        tpl_key = _OPENING_TEMPLATE_BY_REASON.get(ndr.reason_code, "open_customer_not_reachable")
        item_name = (ndr.items[0].get("name") if ndr.items else None) or "your order"
        opener = render_template(
            tpl_key,
            lang,
            customer_name=cust.get("name") or "Customer",
            brand=ndr.brand,
            item_name=item_name,
            awb_last4=ndr.awb[-4:],
        )
        if bilingual:
            opener += render_template("bilingual_hinglish_hint", "en")

        self._add_outbound(db, conv, opener, known)
        db.commit()
        db.refresh(conv)
        return conv, [opener]

    async def handle_customer_message(
        self,
        db: Session,
        client: TMSClient,
        tenant: Tenant,
        conv: Conversation,
        text: str,
        *,
        client_msg_id: str | None = None,
    ) -> list[str]:
        """Process one customer message strictly per §8.2 and return agent replies."""
        lock = self._locks.for_conversation(conv.id)
        async with lock:
            db.refresh(conv)
            if client_msg_id:
                dup = (
                    db.query(Message)
                    .filter(
                        Message.conversation_id == conv.id,
                        Message.client_msg_id == client_msg_id,
                    )
                    .first()
                )
                if dup is not None:
                    return []

            ndr = (
                db.query(NDR)
                .filter(NDR.tenant_id == tenant.id, NDR.ndr_id == conv.ndr_id)
                .one()
            )
            pii, known = self._decrypt_pii(ndr)
            cust = pii.get("customer") or {}
            ndr_addr = pii.get("address") or {}
            masked_in = mask_text(text, known_pii=known)

            # 1. Persist raw inbound message (encrypted) + masked copy
            db.add(
                Message(
                    conversation_id=conv.id,
                    direction="inbound",
                    sender="customer",
                    text_encrypted=encrypt_json({"text": text}, self.encryption_secret),
                    text_masked=masked_in,
                    client_msg_id=client_msg_id,
                )
            )
            if conv.first_reply_at is None:
                conv.first_reply_at = datetime.now(UTC)
            append_event(
                db,
                tenant_id=tenant.id,
                awb=conv.awb,
                actor="customer",
                event_type="message_in",
                detail={"text": masked_in},
                known_pii=known,
            )

            # 2. Deterministic opt-out check
            if is_opt_out(text):
                if conv.state == "OPTED_OUT":
                    db.commit()
                    return []
                conv.language = detect_language(text, conv.language)
                phone = cust.get("phone") or ""
                await self.writeback.record_and_execute_opt_out(
                    db, client, tenant, awb=conv.awb, ndr_id=conv.ndr_id, phone=phone
                )
                conv.state = "OPTED_OUT"
                conv.outcome = "opt_out"
                conv.resolved_at = datetime.now(UTC)
                reply = render_template("opt_out_confirmed", conv.language)
                self._add_outbound(db, conv, reply, known)
                db.commit()
                return [reply]

            # 3. HUMAN or OPTED_OUT: silent
            if conv.state in {"HUMAN", "OPTED_OUT"}:
                db.commit()
                return []

            # Closed states: at most one short handoff reply
            if conv.state in {"RESOLVED", "CLOSED_ABUSE", "CLOSED_NO_RESPONSE", "PROCESSING"}:
                reply = render_template("already_closed_handoff", conv.language)
                self._add_outbound(db, conv, reply, known)
                db.commit()
                return [reply]

            lang = detect_language(text, conv.language)
            conv.language = lang
            slots = self._load_slots(conv)
            now_ist = self._now_ist()

            # 4-7. Rules NLU
            nlu = classify_by_rules(text, state=conv.state, now_ist=now_ist)
            intent = nlu.intent

            # LLM fallback ONLY when rules are unsure, text is NOT address-like (SAFE-2),
            # and we are not answering a no-landmark prompt
            skip_llm = (
                nlu.is_address_like
                or (
                    conv.state == "COLLECTING"
                    and slots.get("collecting_type") == "address"
                    and is_no_landmark(text)
                )
            )
            if intent == "unclear" and not skip_llm and self.llm.enabled:
                llm_res = await self.llm.classify(
                    masked_in, state=conv.state, reason_code=ndr.reason_code
                )
                if llm_res is not None:
                    # GPT-4o-mini-class pricing: ~₹0.013/1K input tokens, ~₹0.052/1K output tokens
                    est_cost = (llm_res.input_tokens * 0.000013) + (llm_res.output_tokens * 0.000052)
                    db.add(
                        LLMCall(
                            conversation_id=conv.id,
                            model=llm_res.model,
                            input_tokens=llm_res.input_tokens,
                            output_tokens=llm_res.output_tokens,
                            latency_ms=llm_res.latency_ms,
                            cost_inr=est_cost,
                        )
                    )
                    cls = llm_res.classification
                    if cls.confidence >= 0.5 and cls.intent != "unclear":
                        # NLU-4: opt-out suggested only by model asks for confirmation
                        if cls.intent == "opt_out":
                            intent = "unclear"
                        else:
                            intent = cls.intent

            append_event(
                db,
                tenant_id=tenant.id,
                awb=conv.awb,
                actor="system",
                event_type="intent_detected",
                detail={"intent": intent, "language": lang},
                known_pii=known,
            )

            reply = await self._transition_and_reply(
                db=db,
                client=client,
                tenant=tenant,
                conv=conv,
                ndr=ndr,
                ndr_addr=ndr_addr,
                slots=slots,
                text=text,
                intent=intent,
                nlu=nlu,
                now_ist=now_ist,
                known=known,
            )
            self._save_slots(conv, slots)
            conv.version += 1
            self._add_outbound(db, conv, reply, known)
            db.commit()
            return [reply]

    async def _transition_and_reply(
        self,
        *,
        db: Session,
        client: TMSClient,
        tenant: Tenant,
        conv: Conversation,
        ndr: NDR,
        ndr_addr: dict[str, Any],
        slots: dict[str, Any],
        text: str,
        intent: str,
        nlu: Any,
        now_ist: datetime,
        known: KnownPII,
    ) -> str:
        lang = conv.language

        if intent == "media_or_emoji":
            slots["media_asks"] = slots.get("media_asks", 0) + 1
            if slots["media_asks"] >= 2:
                conv.state = "ESCALATED"
                append_event(
                    db, tenant_id=tenant.id, awb=conv.awb, actor="agent", event_type="handoff"
                )
                return render_template("escalate_human", lang)
            return render_template("ask_text_only", lang)

        if intent == "discount_request":
            return render_template("discount_refusal", lang)

        if intent == "human_request":
            conv.state = "ESCALATED"
            append_event(
                db, tenant_id=tenant.id, awb=conv.awb, actor="agent", event_type="handoff"
            )
            return render_template("escalate_human", lang)

        if intent == "abuse":
            conv.state = "CLOSED_ABUSE"
            conv.outcome = "close_politely"
            conv.resolved_at = datetime.now(UTC)
            append_event(
                db, tenant_id=tenant.id, awb=conv.awb, actor="agent", event_type="closed"
            )
            return render_template("close_abuse", lang)

        # Confirmation state handling
        if conv.state == "AWAITING_CONFIRM":
            if intent == "affirm":
                return await self._execute_confirmed_write(
                    db=db, client=client, tenant=tenant, conv=conv, slots=slots, known=known
                )
            if intent == "deny":
                slots.pop("pending_action", None)
                conv.state = "COLLECTING"
                return render_template("clarify_intent", lang)
            if nlu.confirmation == "change" and nlu.date_slot is not None:
                return self._handle_reschedule_slots(
                    db=db, tenant=tenant, conv=conv, slots=slots, ds=nlu.date_slot, now_ist=now_ist
                )
            if intent == "unclear":
                slots["confirm_unclear"] = slots.get("confirm_unclear", 0) + 1
                if slots["confirm_unclear"] >= 2:
                    conv.state = "ESCALATED"
                    append_event(
                        db, tenant_id=tenant.id, awb=conv.awb, actor="agent", event_type="handoff"
                    )
                    return render_template("escalate_human", lang)
                return render_template("ask_confirm_again", lang)

        if intent == "pay_online":
            slots["pending_action"] = "payment_mode"
            conv.state = "AWAITING_CONFIRM"
            append_event(
                db,
                tenant_id=tenant.id,
                awb=conv.awb,
                actor="agent",
                event_type="confirmation_requested",
                detail={"action": "payment_mode"},
            )
            return render_template("confirm_prepaid", lang)

        if intent in {"not_ordered", "refuse"}:
            slots["pending_action"] = "rto"
            slots["rto_reason"] = "not_ordered" if intent == "not_ordered" else "refused"
            conv.state = "AWAITING_CONFIRM"
            append_event(
                db,
                tenant_id=tenant.id,
                awb=conv.awb,
                actor="agent",
                event_type="confirmation_requested",
                detail={"action": "rto", "reason": slots["rto_reason"]},
            )
            return render_template("confirm_rto", lang)

        if intent == "reschedule":
            ds = nlu.date_slot or parse_date_and_slot(text, now_ist=now_ist)
            return self._handle_reschedule_slots(
                db=db, tenant=tenant, conv=conv, slots=slots, ds=ds, now_ist=now_ist
            )

        # Address collection (explicit address_change OR mid-address COLLECTING with bare pincode/landmark)
        if intent == "address_change" or (
            conv.state == "COLLECTING" and slots.get("collecting_type") == "address"
        ):
            return await self._handle_address_slots(
                db=db,
                client=client,
                tenant=tenant,
                conv=conv,
                ndr_addr=ndr_addr,
                slots=slots,
                text=text,
            )

        if intent == "off_topic":
            slots["off_topic_count"] = slots.get("off_topic_count", 0) + 1
            if slots["off_topic_count"] >= 3:
                conv.state = "ESCALATED"
                append_event(
                    db, tenant_id=tenant.id, awb=conv.awb, actor="agent", event_type="handoff"
                )
                return render_template("escalate_human", lang)
            return render_template("redirect_off_topic", lang)

        # Default unclear
        slots["unclear_count"] = slots.get("unclear_count", 0) + 1
        if slots["unclear_count"] >= 2:
            conv.state = "ESCALATED"
            append_event(
                db, tenant_id=tenant.id, awb=conv.awb, actor="agent", event_type="handoff"
            )
            return render_template("escalate_human", lang)
        conv.state = "COLLECTING"
        return render_template("clarify_intent", lang)

    def _handle_reschedule_slots(
        self,
        *,
        db: Session,
        tenant: Tenant,
        conv: Conversation,
        slots: dict[str, Any],
        ds: Any,
        now_ist: datetime,
    ) -> str:
        lang = conv.language
        slots["collecting_type"] = "reattempt"

        if ds.invalid_reason:
            today = now_ist.date()
            valid_range = f"{today.strftime('%d %b')} to {(today + timedelta(days=3)).strftime('%d %b')}"
            conv.state = "COLLECTING"
            return render_template(
                "invalid_date",
                lang,
                reason=ds.invalid_reason,
                valid_range=valid_range,
            )

        if ds.date_str:
            slots["date_str"] = ds.date_str
            slots["date_display"] = ds.date_display
        if ds.slot:
            slots["slot"] = ds.slot

        if slots.get("date_str") and slots.get("slot"):
            slots["pending_action"] = "reattempt"
            conv.state = "AWAITING_CONFIRM"
            append_event(
                db,
                tenant_id=tenant.id,
                awb=conv.awb,
                actor="agent",
                event_type="confirmation_requested",
                detail={"action": "reattempt", "date": slots["date_str"], "slot": slots["slot"]},
            )
            return render_template(
                "confirm_reattempt",
                lang,
                date_display=slots["date_display"],
                slot=slots["slot"],
            )

        conv.state = "COLLECTING"
        if slots.get("date_str") and not slots.get("slot"):
            return render_template("ask_missing_slot", lang, date_display=slots["date_display"])
        if slots.get("slot") and not slots.get("date_str"):
            return render_template("ask_missing_date", lang, slot=slots["slot"])
        return render_template("clarify_intent", lang)

    async def _handle_address_slots(
        self,
        *,
        db: Session,
        client: TMSClient,
        tenant: Tenant,
        conv: Conversation,
        ndr_addr: dict[str, Any],
        slots: dict[str, Any],
        text: str,
    ) -> str:
        lang = conv.language
        slots["collecting_type"] = "address"
        addr = extract_address_fields(text)

        if is_no_landmark(text):
            slots["landmark"] = "None"
            slots["landmark_asked"] = True
        else:
            # Do not overwrite an already-collected line1 when customer only sends a pincode correction
            # (e.g. "Sorry, it is 400021" or "माफ़ कीजिए, 800012 है")
            is_pincode_only_reply = (
                bool(slots.get("line1"))
                and (addr.pincode is not None or addr.malformed_pincode is not None)
                and not addr.has_house_number
            )
            if addr.line1 and not is_pincode_only_reply and not (addr.pincode and len(addr.line1) < 5):
                slots["line1"] = addr.line1
                slots["has_house_number"] = addr.has_house_number
            if addr.landmark:
                slots["landmark"] = addr.landmark

        if addr.malformed_pincode:
            conv.state = "COLLECTING"
            return render_template("invalid_pincode", lang, pincode=addr.malformed_pincode)

        if addr.pincode:
            try:
                pin_res = await client.get_pincode(addr.pincode)
            except TMSError:
                conv.state = "COLLECTING"
                return render_template("write_processing", lang)
            if not pin_res.get("valid") or not pin_res.get("serviceable"):
                conv.state = "COLLECTING"
                return render_template("invalid_pincode", lang, pincode=addr.pincode)
            slots["pincode"] = addr.pincode

        if not slots.get("line1"):
            conv.state = "COLLECTING"
            return render_template("ask_address_full", lang)
        if not slots.get("has_house_number"):
            conv.state = "COLLECTING"
            return render_template("ask_house_number", lang)
        if not slots.get("pincode"):
            conv.state = "COLLECTING"
            return render_template("invalid_pincode", lang, pincode="(missing)")

        if not slots.get("landmark") and not slots.get("landmark_asked"):
            slots["landmark_asked"] = True
            conv.state = "COLLECTING"
            return render_template("ask_landmark_once", lang, pincode=slots["pincode"])

        landmark = slots.get("landmark") or "None"
        slots["landmark"] = landmark
        slots["city"] = ndr_addr.get("city") or ""
        slots["pending_action"] = "address"
        conv.state = "AWAITING_CONFIRM"
        append_event(
            db,
            tenant_id=tenant.id,
            awb=conv.awb,
            actor="agent",
            event_type="confirmation_requested",
            detail={"action": "address", "pincode": slots["pincode"]},
        )
        return render_template(
            "confirm_address",
            lang,
            line1=slots["line1"],
            landmark=landmark,
            pincode=slots["pincode"],
        )

    async def _execute_confirmed_write(
        self,
        *,
        db: Session,
        client: TMSClient,
        tenant: Tenant,
        conv: Conversation,
        slots: dict[str, Any],
        known: KnownPII,
    ) -> str:
        lang = conv.language
        pending = slots.get("pending_action")
        conv.state = "WRITING"
        append_event(
            db,
            tenant_id=tenant.id,
            awb=conv.awb,
            actor="customer",
            event_type="confirmed",
            detail={"action": pending},
            known_pii=known,
        )

        if pending == "reattempt":
            payload: dict[str, Any] = {
                "date": slots["date_str"],
                "slot": slots["slot"],
                "note": "Customer confirmed via chat",
            }
        elif pending == "address":
            payload = {
                "line1": slots["line1"],
                "landmark": slots.get("landmark") or "None",
                "city": slots.get("city") or "",
                "pincode": slots["pincode"],
            }
        elif pending == "payment_mode":
            payload = {"mode": "prepaid"}
        elif pending == "rto":
            payload = {"reason": slots.get("rto_reason", "refused")}
        else:
            conv.state = "ESCALATED"
            return render_template("escalate_human", lang)

        try:
            action = await self.writeback.execute_write(
                db,
                client,
                tenant,
                awb=conv.awb,
                ndr_id=conv.ndr_id,
                action_type=pending,
                payload=payload,
                actor="agent",
            )
        except (ValidationError, WriteConflictError) as exc:
            conv.state = "ESCALATED"
            return render_template("write_rejected", lang, reason=str(exc))

        if action.status == "succeeded":
            conv.state = "RESOLVED"
            conv.outcome = pending
            conv.resolved_at = datetime.now(UTC)
            if pending == "reattempt":
                return render_template(
                    "resolved_reattempt",
                    lang,
                    date_display=slots["date_display"],
                    slot=slots["slot"],
                )
            if pending == "address":
                return render_template("resolved_address", lang, pincode=slots["pincode"])
            if pending == "payment_mode":
                return render_template("resolved_prepaid", lang)
            return render_template("resolved_rto", lang)

        if action.status == "unknown":
            conv.state = "PROCESSING"
            return render_template("write_processing", lang)

        # Rejected (4xx)
        conv.state = "COLLECTING"
        slots.pop("pending_action", None)
        return render_template("write_rejected", lang, reason=action.last_error or "rejected")
