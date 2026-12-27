"""Local address and pincode extractor (SRD §8.6, SAFE-2). Never sent to LLM."""

import re
from dataclasses import dataclass

_INDIC_DIGITS = str.maketrans("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯", "01234567890123456789")

# Pincode patterns (6 digits with optional single space, or 5-digit malformed)
_PIN6_RE = re.compile(r"(?<!\d)([1-9]\d{2})\s?(\d{3})(?!\d)")
_PIN5_RE = re.compile(r"(?<!\d)(\d{5})(?!\d)")
_PIN_ZERO_6_RE = re.compile(r"(?<!\d)(0\d{5})(?!\d)")

_LANDMARK_RE = re.compile(
    r"(?:,?\s*(?:landmark\s*[:\-]?\s*|near\s+|opposite\s+|opp\.?\s+|behind\s+|beside\s+|"
    r"next\s+to\s+|ke\s+paas\s+|ke\s+samne\s+|ke\s+peeche\s+|"
    r"के\s+पास\s+|के\s+सामने\s+|அருகில்\s+|எதிரில்\s+))([^,\n]+)",
    re.IGNORECASE,
)

# Post-position landmark: e.g. ", Reliance Fresh ke paas," or ", मंदिर के पास,"
_POST_LANDMARK_RE = re.compile(
    r"(?:,\s*)([^,\n]+?)\s+(?:ke\s+paas|ke\s+samne|ke\s+peeche|के\s+पास|के\s+सामने|அருகில்|எதிரில்)(?=\s*(?:,|$|\b(?:pin|pincode)\b|\d{5,6}))",
    re.IGNORECASE,
)

_PREFIX_RE = re.compile(
    r"^(?:"
    r"the\s+address\s+is\s+wrong\.?\s*(?:it\s+is\s+|new\s+address\s*[:\-]?\s*)?|"
    r"address\s+is\s+wrong\.?\s*(?:it\s+is\s+)?|"
    r"house\s+no\.?\s+is\s+missing\.?\s*|"
    r"ghar\s+ka\s+number\s+missing\s+tha\.?\s*|"
    r"(?:full|new|updated|correct)\s+address\s*[:\-]?\s*|"
    r"address\s+galat\s+hai\.?\s*(?:naya\s+address\s*[:\-]?\s*)?|"
    r"mera\s+pata\s+hai\s*[:\-]?\s*|"
    r"मेरा\s+पता\s*(?:गलत\s+है\.?\s*)?|"
    r"नया\s+पता\s*[:\-]?\s*|"
    r"புதிய\s+முகவரி\s*[:\-]?\s*"
    r")",
    re.IGNORECASE,
)

_ADDRESS_HINT_RE = re.compile(
    r"\b(?:flat|house|door|plot|sector|block|phase|street|st\.?|road|rd\.?|lane|"
    r"nagar|colony|apartments?|apts?|tower|floor|gali|makaan|pincode|pin|landmark)\b|"
    r"पता|फ्लैट|मकान|पिनकोड|முகவரி|பின்கோட்|பின்கோடு",
    re.IGNORECASE,
)


@dataclass
class AddressExtraction:
    """Extracted address components."""

    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    malformed_pincode: str | None = None
    has_house_number: bool = False


def looks_like_address(text: str) -> bool:
    """SAFE-2: Return True if message appears to contain an address or pincode."""
    norm = text.translate(_INDIC_DIGITS)
    if _PIN6_RE.search(norm) or _PIN5_RE.search(norm):
        return True
    return bool(_ADDRESS_HINT_RE.search(norm))


def extract_address_fields(text: str) -> AddressExtraction:
    """Extract pincode, landmark, and line1 locally without an LLM (§8.6)."""
    norm = text.translate(_INDIC_DIGITS).strip()

    pincode: str | None = None
    malformed_pincode: str | None = None

    m6 = _PIN6_RE.search(norm)
    if m6:
        pincode = f"{m6.group(1)}{m6.group(2)}"
    else:
        m0 = _PIN_ZERO_6_RE.search(norm)
        if m0:
            malformed_pincode = m0.group(1)
        else:
            m5 = _PIN5_RE.search(norm)
            if m5:
                malformed_pincode = m5.group(1)

    # Extract landmark (post-position first, then prefix)
    landmark: str | None = None
    work = norm
    m_post = _POST_LANDMARK_RE.search(work)
    if m_post:
        raw_lm = m_post.group(1).strip()
        raw_lm = _PIN6_RE.sub("", raw_lm)
        raw_lm = _PIN5_RE.sub("", raw_lm)
        landmark = raw_lm.strip(" ,.-") or None
        work = work[: m_post.start()] + " " + work[m_post.end() :]
    else:
        m_lm = _LANDMARK_RE.search(work)
        if m_lm:
            raw_lm = m_lm.group(1).strip()
            # Strip trailing pincode from landmark if captured
            raw_lm = _PIN6_RE.sub("", raw_lm)
            raw_lm = _PIN5_RE.sub("", raw_lm)
            raw_lm = re.sub(r"(?:,?\s*(?:pincode|pin\s*code|pin)\s*[:\-]?\s*)$", "", raw_lm, flags=re.I)
            landmark = raw_lm.strip(" ,.-") or None
            work = work[: m_lm.start()] + " " + work[m_lm.end() :]

    # Remove pincode & 'pincode' label from line1 candidate
    work = _PIN6_RE.sub("", work)
    work = _PIN_ZERO_6_RE.sub("", work)
    work = _PIN5_RE.sub("", work)
    work = re.sub(
        r"(?:\b(?:pincode|pin\s*code|pin)\b|पिनकोड|पिन\s*कोड|பின்கோட்|பின்கோடு)\s*[:\-]?\s*",
        "",
        work,
        flags=re.I,
    )
    work = _PREFIX_RE.sub("", work.strip()).strip(" ,.-")
    work = re.sub(r"\s{2,}", " ", work)

    # If the message was ONLY a pincode (e.g. "560038" or "pin 560038"), line1 is None
    line1 = work if len(work) >= 3 else None
    has_house_number = bool(line1 and re.search(r"\d", line1))

    return AddressExtraction(
        line1=line1,
        landmark=landmark,
        pincode=pincode,
        malformed_pincode=malformed_pincode,
        has_house_number=has_house_number,
    )
