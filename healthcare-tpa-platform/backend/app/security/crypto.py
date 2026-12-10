"""Field-level encryption for PHI/PII columns.

* AES-256-GCM, a fresh 96-bit nonce per value.
* Associated data binds each ciphertext to its column ("members.ssn"), so a ciphertext copied
  into another column (or another row's column of a different type) fails authentication.
* Stored format: ``v1:<key_id>:<base64url(nonce || ciphertext || tag)>``. The key id makes
  key rotation possible: new writes use the active key, old values still decrypt.
* Blind indexes (HMAC-SHA256 with a separate key) allow exact-match lookups such as
  "find member by SSN" without decrypting every row.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from dataclasses import dataclass
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.config import get_settings

FORMAT_VERSION = "v1"


class DecryptionError(Exception):
    pass


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


@dataclass(frozen=True)
class Keyring:
    active_key_id: str
    keys: dict[str, bytes]

    @classmethod
    def parse(cls, spec: str) -> Keyring:
        keys: dict[str, bytes] = {}
        order: list[str] = []
        for part in filter(None, (p.strip() for p in spec.split(","))):
            key_id, _, b64 = part.partition(":")
            raw = _b64decode(b64)
            if len(raw) != 32:
                raise ValueError(f"encryption key {key_id!r} must be 32 bytes (AES-256)")
            if ":" in key_id or not key_id:
                raise ValueError("key ids must be non-empty and contain no ':'")
            keys[key_id] = raw
            order.append(key_id)
        if not order:
            raise ValueError("TPA_ENCRYPTION_KEYS is empty")
        return cls(active_key_id=order[0], keys=keys)

    def encrypt(self, plaintext: str, context: str) -> str:
        nonce = os.urandom(12)
        ct = AESGCM(self.keys[self.active_key_id]).encrypt(
            nonce, plaintext.encode(), context.encode()
        )
        token = base64.urlsafe_b64encode(nonce + ct).decode().rstrip("=")
        return f"{FORMAT_VERSION}:{self.active_key_id}:{token}"

    def decrypt(self, stored: str, context: str) -> str:
        try:
            version, key_id, token = stored.split(":", 2)
        except ValueError as exc:
            raise DecryptionError("malformed ciphertext") from exc
        if version != FORMAT_VERSION:
            raise DecryptionError(f"unknown format {version!r}")
        key = self.keys.get(key_id)
        if key is None:
            raise DecryptionError(f"unknown key id {key_id!r}")
        blob = _b64decode(token)
        try:
            return AESGCM(key).decrypt(blob[:12], blob[12:], context.encode()).decode()
        except Exception as exc:  # cryptography raises InvalidTag
            raise DecryptionError("authentication failed") from exc

    def key_id_of(self, stored: str) -> str:
        return stored.split(":", 2)[1]


@lru_cache
def get_keyring() -> Keyring:
    return Keyring.parse(get_settings().encryption_keys)


def blind_index(value: str, purpose: str) -> str:
    """Deterministic keyed hash of a normalized value, for equality search only."""
    key = _b64decode(get_settings().blind_index_key)
    msg = f"{purpose}:{value}".encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def normalize_ssn(ssn: str) -> str:
    digits = "".join(ch for ch in ssn if ch.isdigit())
    if len(digits) != 9:
        raise ValueError("SSN must contain exactly 9 digits")
    return digits


class EncryptedString(TypeDecorator[str]):
    """SQLAlchemy column type: encrypts on write, decrypts on read.

    ``context`` is the column's identity ("table.column") and is used as AES-GCM associated data.
    The database only ever sees ciphertext.
    """

    impl = Text
    cache_ok = True

    def __init__(self, context: str, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.context = context

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return get_keyring().encrypt(str(value), self.context)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return get_keyring().decrypt(value, self.context)
