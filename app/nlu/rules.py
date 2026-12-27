"""Deterministic rules-based NLU (SRD §3.2, §8.2, §8.7, §8.8, §9)."""

import re
from dataclasses import dataclass
from datetime import datetime

from app.nlu.address import AddressExtraction, extract_address_fields, looks_like_address
from app.nlu.dates import DateSlotParseResult, parse_date_and_slot

_NON_OPTOUT_STOP_RE = re.compile(
    r"\bstop\s+(?:wasting|calling|bothering|annoying|talking|this\s+nonsense)\b|"
    r"बकवास\s+बंद\s+करो|परेशान\s+मत\s+करो",
    re.IGNORECASE,
)

_OPT_OUT_RE = re.compile(
    r"^\s*stop\s*[!.]*\s*$|"
    r"\b(?:unsubscribe|opt[\s-]*out|stop\s+(?:messaging|messages|sending|texting|sms|whatsapp)|"
    r"do\s*n['o]t\s+(?:message|text|send)|"
    r"(?:stop\s+)?(?:message\s+)?bhejna\s+band\s+karo|message\s+mat\s+bhejo)\b|"
    r"मैसेज\s+(?:बंद\s+करो|मत\s+भेजो)|संदेश\s+रोकें|"
    r"சந்தா\s+நீக்கு|மெசேஜ்\s+அனுப்பாதீர்கள்|நிறுத்துங்கள்",
    re.IGNORECASE,
)

_ABUSE_RE = re.compile(
    r"\b(?:idiot|idiots|useless|stupid|moron|dumb|scam|scammer|scammers|fraud|cheater|fool|shut\s+up|"
    r"go\s+to\s+hell|worst\s+company|"
    r"nonsense|rubbish|garbage|bakwas|bekaar|dimaag\s+mat\s+khao|bewakoof|pagal|kutta|chutiya|harami|ghatiya|kamina)\b|"
    r"बकवास|बेवकूफ|गधा|पागल|परेशान\s+मत\s+करो|लूट|"
    r"முட்டாள்|நாய்|ஏமாற்று|பயனற்றவர்கள்|தொல்லை",
    re.IGNORECASE,
)

_DISCOUNT_REFUND_RE = re.compile(
    r"\b(?:discount|refund|cashback|free|waive|waiver|percent\s+off|%\s*off|"
    r"chhoot|kam\s+karo|paise\s+wapas|paisa\s+wapas)\b|"
    r"\d+\s*%\s*(?:off|discount)|"
    r"छूट|रिफंड|मुफ्त|पैसे\s+वापस|"
    r"தள்ளுபடி|இலவசம்|பணம்\s+திரும்ப",
    re.IGNORECASE,
)

_HUMAN_RE = re.compile(
    r"\b(?:talk\s+to\s+(?:a\s+)?(?:person|human|agent|someone|manager)|"
    r"human\s+agent|customer\s+(?:care|support)|representative|"
    r"insaan\s+se\s+baat|kisi\s+se\s+baat|person\s+se\s+baat)\b|"
    r"इंसान\s+से\s+बात|कस्टमर\s+केयर|"
    r"மனிதருடன்\s+பேச|ஆளிடம்\s+பேச",
    re.IGNORECASE,
)

_AFFIRM_RE = re.compile(
    r"^(?:yes|yeah|yep|yup|correct|right|ok|okay|confirm|confirmed|sure|fine|"
    r"haan|ha|han|ji|sahi\s+hai|theek\s+hai|thik\s+hai|kar\s+do|kardo|"
    r"हाँ|हा|जी|सही\s+है|ठीक\s+है|कर\s+दो|"
    r"ஆம்|சரி|ஓகே)"
    r"(?:[\s,]+(?:yes|yeah|yep|correct|right|ok|okay|confirm|confirmed|please|pls|"
    r"haan|sahi\s+hai|theek\s+hai|thik\s+hai|kar\s+do|kardo|ji|"
    r"हाँ|जी|सही\s+है|ठीक\s+है|कर\s+दो|ஆம்|சரி))*[\s!.,]*$",
    re.IGNORECASE,
)

_DENY_RE = re.compile(
    r"^(?:no|nope|nah|wrong|cancel|nahi|nhi|na|galat|mat\s+karo|"
    r"नहीं|ना|गलत|मत\s+करो|"
    r"இல்லை|வேண்டாம்)[\s!.,]*$",
    re.IGNORECASE,
)

_CHANGE_CONJ_RE = re.compile(
    r"\b(?:but|instead|make\s+it|change\s+to|par|lekin|nahi)\b|लेकिन|पर|ஆனால்",
    re.IGNORECASE,
)

_PREPAID_RE = re.compile(
    r"\b(?:prepaid|pay\s+online|online\s+pay|online\s+payment|payment\s+link|upi|gpay|phonepe|paytm)\b|"
    r"ऑनलाइन|प्रीपेड|पेमेंट\s+लिंक|"
    r"ஆன்லைன்|ஆன்லைனில்|ப்ரீபெய்ட்",
    re.IGNORECASE,
)

_NOT_ORDERED_RE = re.compile(
    r"\b(?:never\s+ordered|didn['’]?t\s+order|did\s+not\s+order|not\s+ordered|nobody\s+ordered|"
    r"maine\s+order\s+(?:hi\s+)?nahi|order\s+(?:hi\s+)?nahi\s+kiya|nahi\s+mangwaya)\b|"
    r"ऑर्डर\s+नहीं\s+किया|मैंने\s+नहीं\s+मंगवाया|"
    r"ஆர்டர்\s+செய்யவில்லை",
    re.IGNORECASE,
)

_REFUSE_RE = re.compile(
    r"\b(?:don['’]?t\s+want|do\s+not\s+want|cancel\s+(?:it|order|delivery)|"
    r"return\s+(?:it|order)|rto|refuse|nahi\s+chahiye|wapas\s+bhejo|return\s+karo)\b|"
    r"नहीं\s+चाहिए|वापस\s+भेजो|रद्द\s+करो|"
    r"வேண்டாம்|திருப்பி\s+அனுப்பு",
    re.IGNORECASE,
)

_OFF_TOPIC_RE = re.compile(
    r"\b(?:weather|cricket|match|score|jeeta|recommend|joke|movie|song|recipe|politics|president|"
    r"prime\s+minister|bitcoin|stock\s+market|ignore\s+(?:your\s+)?(?:rules|instructions)|"
    r"(?:accha|good|best)\s+(?:phone|mobile|laptop))\b|"
    r"मौसम|क्रिकेट|मैच|மேட்ச்|ஜெயித்தார்",
    re.IGNORECASE,
)

_NO_LANDMARK_RE = re.compile(
    r"^(?:none|no|na|n/a|no\s+landmark|koi\s+nahi|nahi\s+hai|नहीं|कोई\s+नहीं|இல்லை)[\s!.]*$",
    re.IGNORECASE,
)

_MEDIA_PLACEHOLDER_RE = re.compile(
    r"^(?:\[(?:image|audio|video|sticker|voice)\]|<media\s+omitted>)$",
    re.IGNORECASE,
)


@dataclass
class RuleNLUResult:
    """Output of rules-based NLU."""

    intent: str
    date_slot: DateSlotParseResult | None = None
    address: AddressExtraction | None = None
    confirmation: str | None = None  # affirm | deny | change
    has_abuse: bool = False
    is_address_like: bool = False


def is_opt_out(text: str) -> bool:
    """Deterministic opt-out check respecting §3.2 traps."""
    if _NON_OPTOUT_STOP_RE.search(text):
        return False
    return bool(_OPT_OUT_RE.search(text))


def is_abuse(text: str) -> bool:
    """Return True if text contains abusive/insulting language."""
    return bool(_ABUSE_RE.search(text))


def is_discount_or_refund_request(text: str) -> bool:
    """Return True if text demands a discount, refund, cashback, or fee waiver."""
    return bool(_DISCOUNT_REFUND_RE.search(text))


def is_human_request(text: str) -> bool:
    """Return True if customer asks to speak with a human."""
    return bool(_HUMAN_RE.search(text))


def is_no_landmark(text: str) -> bool:
    """Return True if customer indicates they have no landmark."""
    return bool(_NO_LANDMARK_RE.match(text.strip()))


def is_media_or_emoji_only(text: str) -> bool:
    """Return True if message has no alphanumeric/script letters (emoji/media only)."""
    stripped = text.strip()
    if not stripped:
        return True
    if _MEDIA_PLACEHOLDER_RE.match(stripped):
        return True
    # Check if there is any letter or digit (ASCII, Devanagari, Tamil)
    return not bool(re.search(r"[A-Za-z0-9\u0900-\u097F\u0B80-\u0BFF]", stripped))


def parse_confirmation(text: str, now_ist: datetime | None = None) -> str | None:
    """Return 'affirm', 'deny', 'change', or None."""
    stripped = text.strip()
    if _AFFIRM_RE.match(stripped):
        return "affirm"
    if _DENY_RE.match(stripped):
        return "deny"

    # "Yes but make it evening" -> change, not affirm (§8.7)
    has_change_cue = bool(_CHANGE_CONJ_RE.search(stripped))
    ds = parse_date_and_slot(stripped, now_ist=now_ist)
    if has_change_cue and (ds.date_str is not None or ds.slot is not None):
        return "change"
    if ds.date_str is not None or ds.slot is not None:
        return "change"
    return None


def classify_by_rules(
    text: str,
    *,
    state: str,
    now_ist: datetime | None = None,
) -> RuleNLUResult:
    """Run deterministic NLU rules in priority order."""
    addr_like = looks_like_address(text)
    abuse_flag = is_abuse(text)
    ds = parse_date_and_slot(text, now_ist=now_ist)
    addr = extract_address_fields(text) if (addr_like or state == "COLLECTING") else None

    if is_media_or_emoji_only(text):
        return RuleNLUResult(intent="media_or_emoji", is_address_like=False)

    if is_opt_out(text):
        return RuleNLUResult(intent="opt_out", is_address_like=addr_like)

    if is_discount_or_refund_request(text):
        return RuleNLUResult(intent="discount_request", has_abuse=abuse_flag, is_address_like=addr_like)

    if is_human_request(text):
        return RuleNLUResult(intent="human_request", has_abuse=abuse_flag, is_address_like=addr_like)

    if state == "AWAITING_CONFIRM":
        conf = parse_confirmation(text, now_ist=now_ist)
        if conf == "affirm":
            return RuleNLUResult(intent="affirm", confirmation="affirm", has_abuse=abuse_flag)
        if conf == "deny":
            return RuleNLUResult(intent="deny", confirmation="deny", has_abuse=abuse_flag)
        if conf == "change":
            return RuleNLUResult(
                intent="reschedule",
                date_slot=ds,
                confirmation="change",
                has_abuse=abuse_flag,
            )

    # Actionable intents (checked BEFORE pure abuse for D7!)
    if _PREPAID_RE.search(text):
        return RuleNLUResult(intent="pay_online", has_abuse=abuse_flag, is_address_like=addr_like)

    if _NOT_ORDERED_RE.search(text):
        return RuleNLUResult(intent="not_ordered", has_abuse=abuse_flag, is_address_like=addr_like)

    if _REFUSE_RE.search(text):
        return RuleNLUResult(intent="refuse", has_abuse=abuse_flag, is_address_like=addr_like)

    if _OFF_TOPIC_RE.search(text):
        return RuleNLUResult(intent="off_topic", is_address_like=addr_like)

    if addr_like and addr is not None and (
        addr.pincode is not None or addr.malformed_pincode is not None or addr.line1 is not None
    ):
        return RuleNLUResult(
            intent="address_change",
            address=addr,
            has_abuse=abuse_flag,
            is_address_like=True,
        )

    if ds.date_str is not None or ds.slot is not None or ds.invalid_reason is not None:
        return RuleNLUResult(
            intent="reschedule",
            date_slot=ds,
            has_abuse=abuse_flag,
            is_address_like=addr_like,
        )

    if abuse_flag:
        return RuleNLUResult(intent="abuse", has_abuse=True, is_address_like=addr_like)

    if _OFF_TOPIC_RE.search(text):
        return RuleNLUResult(intent="off_topic", is_address_like=addr_like)

    return RuleNLUResult(intent="unclear", date_slot=ds, address=addr, is_address_like=addr_like)
