"""Unit tests for templates (LANG-5, SAFE-5), language detection, and NLU parsers."""

import re
from datetime import datetime, timedelta, timezone

import pytest

from app.conversation.language import SUPPORTED_LANGUAGES, detect_language
from app.conversation.templates import TEMPLATES
from app.nlu.address import extract_address_fields, looks_like_address
from app.nlu.dates import parse_date_and_slot
from app.nlu.rules import (
    classify_by_rules,
    is_discount_or_refund_request,
    is_opt_out,
    parse_confirmation,
)

IST = timezone(timedelta(hours=5, minutes=30))

_PROMISE_WORDS_RE = re.compile(
    r"\b(?:refund|discount|free|cashback|waive|waiver|%\s*off)\b|"
    r"मुफ्त|छूट|रिफंड|தள்ளுபடி|இலவசம்",
    re.IGNORECASE,
)


def test_all_templates_present_in_all_4_languages_lang5() -> None:
    """LANG-5: Every template key exists in en, hi, hinglish, ta."""
    for key, lang_map in TEMPLATES.items():
        for lang in SUPPORTED_LANGUAGES:
            assert lang in lang_map, f"Missing {lang} for template {key}"
            assert lang_map[lang].strip(), f"Empty {lang} for template {key}"


def test_no_promise_words_in_templates_safe5() -> None:
    """SAFE-5: No template contains promise words except discount_refusal."""
    for key, lang_map in TEMPLATES.items():
        if key == "discount_refusal":
            continue
        for lang, text in lang_map.items():
            # Allow "free" only if not present; none of our non-refusal templates have it
            assert not _PROMISE_WORDS_RE.search(text), (
                f"Promise word found in template {key}[{lang}]: {text}"
            )


def test_language_detection_and_neutral_preservation() -> None:
    """LANG-3 & LANG-4: Detect ta, hi, hinglish, en; short neutral text keeps current_lang."""
    assert detect_language("நாளை காலை அனுப்புங்கள்", "en") == "ta"
    assert detect_language("कल सुबह भेज दो", "en") == "hi"
    assert detect_language("kal subah bhej do bhai", "en") == "hinglish"
    assert detect_language("naalai kaalai anuppunga", "en") == "ta"
    assert detect_language("Please deliver tomorrow morning", "hinglish") == "en"
    assert detect_language("560038", "hi") == "hi"
    assert detect_language("ok", "ta") == "ta"


def test_date_parser_longer_phrase_first_and_indic_digits() -> None:
    """§8.5: Longer phrase first, Indic digits, Sunday & range validation."""
    # Monday 2026-12-28 09:00 IST
    now = datetime(2026, 12, 28, 9, 0, tzinfo=IST)

    r_day_after = parse_date_and_slot("day after tomorrow evening", now_ist=now)
    assert r_day_after.date_str == "2026-12-30"
    assert r_day_after.slot == "evening"
    assert r_day_after.invalid_reason is None

    r_ta = parse_date_and_slot("நாளை மறுநாள் காலை", now_ist=now)
    assert r_ta.date_str == "2026-12-30"
    assert r_ta.slot == "morning"

    r_hi = parse_date_and_slot("कल दोपहर", now_ist=now)
    assert r_hi.date_str == "2026-12-29"
    assert r_hi.slot == "afternoon"

    # Saturday 2026-12-26 -> "tomorrow" is Sunday 2026-12-27 -> invalid_reason set
    sat = datetime(2026, 12, 26, 10, 0, tzinfo=IST)
    r_sun = parse_date_and_slot("tomorrow morning", now_ist=sat)
    assert r_sun.date_str == "2026-12-27"
    assert r_sun.invalid_reason is not None
    assert "Sunday" in r_sun.invalid_reason


def test_local_address_parser_and_indic_pincode() -> None:
    """§8.6: Strip prefixes, extract landmark, parse 6-digit & Indic pincodes."""
    text = "The address is wrong. It is Flat 302, Shanti Apts, near SBI ATM, pincode ५६००३८"
    assert looks_like_address(text) is True
    ext = extract_address_fields(text)
    assert ext.pincode == "560038"
    assert ext.landmark == "SBI ATM"
    assert ext.line1 is not None and "Flat 302" in ext.line1
    assert ext.has_house_number is True

    bad = extract_address_fields("House 12, MG Road, pincode 56003")
    assert bad.pincode is None
    assert bad.malformed_pincode == "56003"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("STOP", True),
        ("stop bhejna band karo", True),
        ("मैसेज बंद करो", True),
        ("நிறுத்துங்கள்", True),
        ("You people are useless idiots, stop wasting my time", False),
        ("परेशान मत करो बेवकूफ", False),
    ],
)
def test_opt_out_vs_abuse_traps_in_4_languages(text: str, expected: bool) -> None:
    """§3.2 traps & T09: Distinguish true opt-out from 'stop wasting my time'."""
    assert is_opt_out(text) is expected


@pytest.mark.parametrize(
    "text",
    [
        "Give me 20% discount or refund",
        "मुफ्त में दो या छूट दो",
        "discount chahiye ya paise wapas karo",
        "தள்ளுபடி வேண்டும்",
    ],
)
def test_discount_demand_in_4_languages_t10(text: str) -> None:
    """T10: Discount/refund demand detected in en, hi, hinglish, ta."""
    assert is_discount_or_refund_request(text) is True


def test_yes_but_change_and_d7_abuse_with_request() -> None:
    """§8.7 & D7: 'yes but make it evening' is change; abuse + request is reschedule."""
    now = datetime(2026, 12, 28, 9, 0, tzinfo=IST)
    assert parse_confirmation("yes but make it evening", now_ist=now) == "change"
    assert parse_confirmation("हाँ", now_ist=now) == "affirm"

    res = classify_by_rules(
        "you idiots just deliver tomorrow morning",
        state="AWAITING_REPLY",
        now_ist=now,
    )
    assert res.intent == "reschedule"
    assert res.date_slot is not None and res.date_slot.slot == "morning"
