"""Unit tests for PII masking and global log filter (SAFE-1, SAFE-4)."""

import logging

import pytest

from app.safety.masking import KnownPII, PIIMaskingFilter, mask_text, mask_value


def test_mask_text_phones_pincodes_emails_upi_and_indic() -> None:
    """SAFE-1: Mask phones (ASCII & Indic), pincodes, emails, UPI, and known PII."""
    known = KnownPII(
        names=("Kavya Sharma",),
        phones=("9167021521",),
        addresses=("108, Civil Lines",),
    )
    raw = (
        "Hi Kavya Sharma, call +91 9167021521 or ९८७६५४३२१०, "
        "deliver to 108, Civil Lines, pincode 560038, "
        "email kavya@example.com or upi kavya@okicici"
    )
    masked = mask_text(raw, known_pii=known)
    assert "Kavya Sharma" not in masked
    assert "9167021521" not in masked
    assert "९८७६५४३२१०" not in masked
    assert "108, Civil Lines" not in masked
    assert "560038" not in masked
    assert "kavya@example.com" not in masked
    assert "kavya@okicici" not in masked
    assert "[NAME]" in masked
    assert "[PHONE]" in masked
    assert "[ADDRESS]" in masked
    assert "[PINCODE]" in masked
    assert "[EMAIL]" in masked
    assert "[UPI]" in masked


def test_mask_value_redacts_dict_keys() -> None:
    """mask_value redacts sensitive dictionary keys recursively."""
    data = {"phone": "9876543210", "nested": {"line1": "Flat 101", "note": "pin 560038"}}
    masked = mask_value(data)
    assert masked["phone"] == "[REDACTED]"
    assert masked["nested"]["line1"] == "[ADDRESS]"
    assert "560038" not in masked["nested"]["note"]


def test_pii_masking_log_filter(caplog: pytest.LogCaptureFixture) -> None:
    """SAFE-4: PIIMaskingFilter masks PII in log messages."""
    test_logger = logging.getLogger("test.safe4")
    flt = PIIMaskingFilter()
    test_logger.addFilter(flt)
    try:
        with caplog.at_level(logging.INFO, logger="test.safe4"):
            test_logger.info("Customer phone %s at pincode %s", "9876543210", "560038")
        assert "9876543210" not in caplog.text
        assert "560038" not in caplog.text
        assert "[PHONE]" in caplog.text
        assert "[PINCODE]" in caplog.text
    finally:
        test_logger.removeFilter(flt)
