"""
Utilities for encrypting/decrypting sensitive payloads such as broker credentials.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from typing import Any, Tuple

from cryptography.fernet import Fernet, InvalidToken

from backend.core.config import settings

logger = logging.getLogger(__name__)


def _derive_fernet_key() -> bytes:
    """Derive a deterministic base64 key from the credentials seed."""
    key_source = (settings.CREDENTIALS_ENCRYPTION_KEY or settings.SECRET_KEY).strip()
    if not key_source:
        raise RuntimeError("Missing credentials encryption key (set CREDENTIALS_ENCRYPTION_KEY or strengthen SECRET_KEY)")
    digest = hashlib.sha256(key_source.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _get_fernet() -> Fernet:
    return Fernet(_derive_fernet_key())


def encrypt_credentials(payload: dict[str, Any]) -> str:
    """Serialize and encrypt a credentials payload."""
    serialized = json.dumps(payload or {}, separators=(",", ":"), ensure_ascii=False)
    token = _get_fernet().encrypt(serialized.encode("utf-8"))
    return token.decode("utf-8")


def decode_credentials_payload(value: str) -> Tuple[dict[str, Any], bool]:
    """Return decoded credentials along with a flag indicating whether the stored value was encrypted."""
    if not value:
        return {}, False

    try:
        plain = _get_fernet().decrypt(value.encode("utf-8"))
        data = json.loads(plain)
        if isinstance(data, dict):
            return data, True
        logger.warning("Decrypted credentials payload is not a dict, dropping content")
        return {}, True
    except InvalidToken:
        pass
    except Exception:
        logger.warning("Failed to decrypt credentials token; treating value as plaintext", exc_info=True)
        return {}, False

    try:
        data = json.loads(value)
        if isinstance(data, dict):
            return data, False
    except Exception:
        pass

    return {}, False
