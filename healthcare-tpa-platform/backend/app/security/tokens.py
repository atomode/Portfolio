"""JWT access tokens + rotating opaque refresh tokens.

Access token: HS256 JWT, 15 min, carries sub/role/employer_id/jti. Revocable before expiry
through a Redis denylist keyed by jti (used by logout).

Refresh token: 256-bit random string, stored as SHA-256 only. One-time use. Every refresh issues
a successor in the same family; replaying a used token is treated as theft and revokes the
entire family (all sessions descended from that login).
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import RefreshToken, User
from app.redis_client import get_redis

DENYLIST_PREFIX = "tpa:jwt:denylist:"


class TokenError(Exception):
    pass


class RefreshReuseDetected(TokenError):
    def __init__(self, user_id: uuid.UUID, family_id: uuid.UUID):
        super().__init__("refresh token reuse detected")
        self.user_id = user_id
        self.family_id = family_id


@dataclass
class AccessClaims:
    user_id: uuid.UUID
    role: str
    employer_id: uuid.UUID | None
    jti: str
    exp: int


def _now() -> datetime:
    return datetime.now(UTC)


def create_access_token(user: User) -> tuple[str, int]:
    s = get_settings()
    now = _now()
    payload = {
        "sub": str(user.id),
        "role": user.role.value,
        "emp": str(user.employer_id) if user.employer_id else None,
        "iss": s.jwt_issuer,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=s.access_token_ttl_seconds)).timestamp()),
        "jti": uuid.uuid4().hex,
        "typ": "access",
    }
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256"), s.access_token_ttl_seconds


def decode_access_token(token: str) -> AccessClaims:
    s = get_settings()
    try:
        p = jwt.decode(
            token,
            s.jwt_secret,
            algorithms=["HS256"],  # pinned: never trust the header's alg
            issuer=s.jwt_issuer,
            options={"require": ["exp", "iat", "sub", "jti", "iss"]},
        )
    except jwt.PyJWTError as exc:
        raise TokenError(str(exc)) from exc
    if p.get("typ") != "access":
        raise TokenError("wrong token type")
    if get_redis().exists(DENYLIST_PREFIX + p["jti"]):
        raise TokenError("token revoked")
    return AccessClaims(
        user_id=uuid.UUID(p["sub"]),
        role=p["role"],
        employer_id=uuid.UUID(p["emp"]) if p.get("emp") else None,
        jti=p["jti"],
        exp=p["exp"],
    )


def revoke_access_token(claims: AccessClaims) -> None:
    ttl = max(1, claims.exp - int(_now().timestamp()))
    get_redis().set(DENYLIST_PREFIX + claims.jti, "1", ex=ttl)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_refresh_token(
    db: Session, user_id: uuid.UUID, family_id: uuid.UUID | None = None
) -> tuple[str, RefreshToken]:
    raw = secrets.token_urlsafe(32)
    now = _now()
    row = RefreshToken(
        id=uuid.uuid4(),
        user_id=user_id,
        family_id=family_id or uuid.uuid4(),
        token_hash=_hash(raw),
        issued_at=now,
        expires_at=now + timedelta(seconds=get_settings().refresh_token_ttl_seconds),
    )
    db.add(row)
    db.flush()
    return raw, row


def revoke_family(db: Session, family_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


def rotate_refresh_token(db: Session, raw: str) -> tuple[str, RefreshToken]:
    """Consume ``raw`` and return its successor. Row-locked so two concurrent refreshes with the
    same token cannot both succeed."""
    row = db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == _hash(raw)).with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise TokenError("unknown refresh token")
    if row.used_at is not None or row.revoked_at is not None:
        revoke_family(db, row.family_id)
        raise RefreshReuseDetected(row.user_id, row.family_id)
    if row.expires_at <= _now():
        raise TokenError("refresh token expired")
    new_raw, new_row = issue_refresh_token(db, row.user_id, row.family_id)
    row.used_at = _now()
    row.replaced_by_id = new_row.id
    return new_raw, new_row


def find_refresh_family(db: Session, raw: str) -> RefreshToken | None:
    return db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == _hash(raw))
    ).scalar_one_or_none()
