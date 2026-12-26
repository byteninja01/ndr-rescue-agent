"""Encryption, key hashing, and PII masking helpers."""

import base64
import hashlib
import hmac
import json
from typing import Any

from cryptography.fernet import Fernet


def _derive_fernet_key(secret: str) -> bytes:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt_text(plaintext: str, secret: str) -> str:
    """Encrypt plaintext string with Fernet using the configured secret."""
    f = Fernet(_derive_fernet_key(secret))
    return f.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_text(token: str, secret: str) -> str:
    """Decrypt ciphertext token with Fernet."""
    f = Fernet(_derive_fernet_key(secret))
    return f.decrypt(token.encode("utf-8")).decode("utf-8")


def encrypt_json(data: Any, secret: str) -> str:
    """Serialize JSON and encrypt it."""
    return encrypt_text(json.dumps(data, ensure_ascii=False, sort_keys=True), secret)


def hash_api_key(api_key: str) -> str:
    """Return deterministic SHA-256 hex digest of a TMS API key."""
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def hash_phone(phone: str, secret: str) -> str:
    """Return HMAC-SHA256 hex digest of a normalized phone number."""
    digits = "".join(ch for ch in phone if ch.isdigit())[-10:]
    return hmac.new(secret.encode("utf-8"), digits.encode("utf-8"), hashlib.sha256).hexdigest()
