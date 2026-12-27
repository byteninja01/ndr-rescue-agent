"""Date and slot parser in Asia/Kolkata (SRD §8.5)."""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from app.writeback.validators import SLOT_CUTOFF_HOUR_IST

IST = timezone(timedelta(hours=5, minutes=30))
_INDIC_DIGITS = str.maketrans("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯", "01234567890123456789")

_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

_WEEKDAYS = {
    "monday": 0,
    "mon": 0,
    "somvar": 0,
    "सोमवार": 0,
    "திங்கள்": 0,
    "tuesday": 1,
    "tue": 1,
    "mangalvar": 1,
    "मंगलवार": 1,
    "செவ்வாய்": 1,
    "wednesday": 2,
    "wed": 2,
    "budhvar": 2,
    "बुधवार": 2,
    "புதன்": 2,
    "thursday": 3,
    "thu": 3,
    "guruvar": 3,
    "गुरुवार": 3,
    "வியாழன்": 3,
    "friday": 4,
    "fri": 4,
    "shukravar": 4,
    "शुक्रवार": 4,
    "வெள்ளி": 4,
    "saturday": 5,
    "sat": 5,
    "shanivar": 5,
    "शनिवार": 5,
    "சனி": 5,
    "sunday": 6,
    "sun": 6,
    "ravivar": 6,
    "रविवार": 6,
    "ஞாயிறு": 6,
}

_SLOT_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("morning", ("morning", "mrng", "subah", "सुबह", "காலை", "kaalai", "kalai", "am")),
    ("afternoon", ("afternoon", "aftn", "dopahar", "दोपहर", "மதியம்", "madhiyam", "madiyam", "noon")),
    ("evening", ("evening", "evng", "shaam", "sham", "शाम", "மாலை", "maalai", "malai", "night", "raat", "pm")),
]


@dataclass
class DateSlotParseResult:
    """Result of parsing date and slot from customer text."""

    date_str: str | None = None
    date_display: str | None = None
    slot: str | None = None
    invalid_reason: str | None = None
    day_offset: int | None = None


def _format_display(d: date) -> str:
    return d.strftime("%A, %d %b %Y")


def parse_slot(text: str) -> str | None:
    """Extract delivery slot (morning|afternoon|evening) from text, ignoring negated slots."""
    lower = text.lower()
    # Pass 1: strip "not [in the] <slot>" first so "evening not morning" keeps "evening"
    cleaned = re.sub(
        r"\bnot\s+(?:in\s+(?:the\s+)?)?(?:morning|mrng|afternoon|aftn|evening|evng|subah|dopahar|shaam)\b",
        " ",
        lower,
    )
    # Pass 2: strip "<slot> nahi/nhi/na/mat/नहीं"
    cleaned = re.sub(
        r"(?:\b(?:morning|mrng|afternoon|aftn|evening|evng|subah|dopahar|shaam)\s+(?:nahi|nhi|na|mat)\b|"
        r"(?:सुबह|दोपहर|शाम)\s+नहीं)",
        " ",
        cleaned,
    )
    for slot_name, keywords in _SLOT_PATTERNS:
        for kw in keywords:
            if kw.isascii():
                if re.search(rf"\b{re.escape(kw)}\b", cleaned):
                    return slot_name
            elif kw in cleaned:
                return slot_name
    return None


def _parse_raw_date(text: str, today: date) -> date | None:
    norm = text.translate(_INDIC_DIGITS)
    lower = norm.lower()

    # Check longer phrases FIRST (§8.5)
    if (
        "day after tomorrow" in lower
        or "நாளை மறுநாள்" in norm
        or re.search(r"\b(?:parso|parson)\b", lower)
        or "परसों" in norm
    ):
        return today + timedelta(days=2)

    if (
        re.search(r"\b(?:tomorrow|tomorow|tmrw|tommorow|kal)\b", lower)
        or "कल" in norm
        or "நாளை" in norm
        or re.search(r"\b(?:naalai|nalai)\b", lower)
    ):
        return today + timedelta(days=1)

    if (
        re.search(r"\b(?:today|aaj)\b", lower)
        or "आज" in norm
        or "இன்று" in norm
    ):
        return today

    # "in N days"
    m_in = re.search(r"\bin\s+(\d+)\s+days?\b", lower)
    if m_in:
        return today + timedelta(days=int(m_in.group(1)))

    # ISO YYYY-MM-DD
    m_iso = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", norm)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            pass

    # "28 Dec" or "28th Dec" or "Dec 28"
    m_dmy = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3,9})\b",
        lower,
    )
    if m_dmy and m_dmy.group(2) in _MONTHS:
        day_num = int(m_dmy.group(1))
        mon_num = _MONTHS[m_dmy.group(2)]
        year = today.year
        try:
            cand = date(year, mon_num, day_num)
            if cand < today - timedelta(days=30):
                cand = date(year + 1, mon_num, day_num)
            return cand
        except ValueError:
            pass

    # Weekday names (nearest upcoming weekday, including today if today matches? Usually next 0..6 days)
    for wd_name, wd_idx in _WEEKDAYS.items():
        matched = (
            bool(re.search(rf"\b{re.escape(wd_name)}\b", lower))
            if wd_name.isascii()
            else wd_name in norm
        )
        if matched:
            delta = (wd_idx - today.weekday()) % 7
            if delta == 0 and "next" in lower:
                delta = 7
            return today + timedelta(days=delta)

    # Bare ordinal like "28th"
    m_ord = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)\b", lower)
    if m_ord:
        day_num = int(m_ord.group(1))
        try:
            cand = date(today.year, today.month, day_num)
            if cand < today:
                # Try next month
                next_m = today.month + 1
                next_y = today.year + (1 if next_m > 12 else 0)
                next_m = 1 if next_m > 12 else next_m
                cand = date(next_y, next_m, day_num)
            return cand
        except ValueError:
            pass

    return None


def parse_date_and_slot(
    text: str,
    *,
    now_ist: datetime | None = None,
) -> DateSlotParseResult:
    """Parse and validate date and slot against IST rules (§8.5)."""
    now = now_ist or datetime.now(IST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=IST)
    else:
        now = now.astimezone(IST)
    today = now.date()

    slot = parse_slot(text)
    parsed_date = _parse_raw_date(text, today)

    if parsed_date is None:
        return DateSlotParseResult(slot=slot)

    offset = (parsed_date - today).days
    if parsed_date < today or parsed_date > today + timedelta(days=3):
        return DateSlotParseResult(
            date_str=parsed_date.isoformat(),
            date_display=_format_display(parsed_date),
            slot=slot,
            invalid_reason=f"{_format_display(parsed_date)} is outside the allowed window (today to 3 days ahead).",
            day_offset=offset,
        )

    if parsed_date.weekday() == 6:
        return DateSlotParseResult(
            date_str=parsed_date.isoformat(),
            date_display=_format_display(parsed_date),
            slot=slot,
            invalid_reason=f"{_format_display(parsed_date)} is a Sunday, and we do not deliver on Sundays.",
            day_offset=offset,
        )

    if parsed_date == today and slot is not None and now.hour >= SLOT_CUTOFF_HOUR_IST[slot]:
        return DateSlotParseResult(
            date_str=parsed_date.isoformat(),
            date_display=_format_display(parsed_date),
            slot=None,
            invalid_reason=f"The {slot} slot is already over for today.",
            day_offset=offset,
        )

    return DateSlotParseResult(
        date_str=parsed_date.isoformat(),
        date_display=_format_display(parsed_date),
        slot=slot,
        invalid_reason=None,
        day_offset=offset,
    )
