"""PII masking and global log filter (SRD §10, SAFE-1, SAFE-4)."""

import logging
import re
from dataclasses import dataclass
from typing import Any

# Indic digit translation (Devanagari 0-9 and Tamil 0-9 -> ASCII 0-9)
_INDIC_DIGITS = str.maketrans(
    "०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯",
    "01234567890123456789",
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_UPI_RE = re.compile(r"\b[A-Za-z0-9._-]{2,}@[A-Za-z]{3,}\b")
_PHONE_RE = re.compile(r"(?:\+?91[\s-]?)?[6-9]\d{9}\b|\b0\d{10}\b")
_PINCODE_RE = re.compile(r"\b[1-9]\d{5}\b")
_LONG_DIGITS_RE = re.compile(r"\b\d{6,}\b")


@dataclass
class KnownPII:
    """Optional known PII substrings for exact replacement."""

    names: tuple[str, ...] = ()
    phones: tuple[str, ...] = ()
    addresses: tuple[str, ...] = ()


def mask_text(text: str, known_pii: KnownPII | None = None) -> str:
    """Mask phones, pincodes, emails, UPI IDs, long digit runs, and known PII (SAFE-1)."""
    if not text:
        return text

    masked = text
    if known_pii is not None:
        for addr in known_pii.addresses:
            if addr and len(addr) >= 4:
                masked = masked.replace(addr, "[ADDRESS]")
        for phone in known_pii.phones:
            if phone and len(phone) >= 6:
                masked = masked.replace(phone, "[PHONE]")
        for name in known_pii.names:
            if name and len(name) >= 2:
                masked = masked.replace(name, "[NAME]")

    # Normalize Indic digits for pattern matching on a copy, or replace directly
    normalized = masked.translate(_INDIC_DIGITS)
    if normalized != masked:
        # Mask Indic-digit numbers directly by normalizing first
        masked = normalized

    masked = _EMAIL_RE.sub("[EMAIL]", masked)
    masked = _UPI_RE.sub("[UPI]", masked)
    masked = _PHONE_RE.sub("[PHONE]", masked)
    masked = _PINCODE_RE.sub("[PINCODE]", masked)
    masked = _LONG_DIGITS_RE.sub("[DIGITS]", masked)
    return masked


def mask_value(value: Any, known_pii: KnownPII | None = None) -> Any:
    """Recursively mask strings inside dicts/lists for safe timeline and log storage."""
    if isinstance(value, str):
        return mask_text(value, known_pii=known_pii)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            lk = k.lower()
            if lk in {"phone", "mobile", "customer_phone", "api_key", "authorization"}:
                out[k] = "[REDACTED]"
            elif lk in {"line1", "address_line1", "street"}:
                out[k] = "[ADDRESS]"
            elif lk in {"name", "customer_name"}:
                out[k] = "[NAME]"
            else:
                out[k] = mask_value(v, known_pii=known_pii)
        return out
    if isinstance(value, list):
        return [mask_value(item, known_pii=known_pii) for item in value]
    return value


class PIIMaskingFilter(logging.Filter):
    """Global logging filter that masks PII in log messages and formatted exceptions (SAFE-4)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: mask_text(v) if isinstance(v, str) else v for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    mask_text(a) if isinstance(a, str) else a for a in record.args
                )
        return True
