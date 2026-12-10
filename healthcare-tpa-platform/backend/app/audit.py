"""Immutable, hash-chained audit log.

``record()`` stages an audit row in the caller's transaction, so the audit event and the change
it describes commit (or roll back) together. A transaction-scoped advisory lock serializes
writers so the hash chain has no forks.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.context import get_context
from app.models import AuditEvent

GENESIS_HASH = "0" * 64
_AUDIT_LOCK_KEY = 0x7A5D_A0D1  # arbitrary constant for pg_advisory_xact_lock

# Never copied into audit details, even if a caller passes them.
PHI_FIELDS = frozenset({"ssn", "date_of_birth", "email", "phone", "address", "password"})


def redact(values: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in values.items():
        if k in PHI_FIELDS:
            out[k] = "[REDACTED]"
        elif isinstance(v, dict):
            out[k] = redact(v)
        else:
            out[k] = v
    return out


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Field-level change set; PHI field names are kept, values are redacted."""
    changes = {}
    for k in sorted(set(before) | set(after)):
        if before.get(k) != after.get(k):
            if k in PHI_FIELDS:
                changes[k] = "[REDACTED]"  # field changed; value withheld
            else:
                changes[k] = {"from": before.get(k), "to": after.get(k)}
    return changes


def _canonical(e: AuditEvent) -> bytes:
    body = {
        "occurred_at": e.occurred_at.isoformat(),
        "actor_user_id": str(e.actor_user_id) if e.actor_user_id else None,
        "actor_email": e.actor_email,
        "actor_role": e.actor_role,
        "action": e.action,
        "entity_type": e.entity_type,
        "entity_id": e.entity_id,
        "request_id": e.request_id,
        "ip_address": e.ip_address,
        "details": e.details,
        "prev_hash": e.prev_hash,
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()


def compute_hash(e: AuditEvent) -> str:
    return hashlib.sha256(_canonical(e)).hexdigest()


def record(
    db: Session,
    action: str,
    *,
    entity_type: str | None = None,
    entity_id: Any = None,
    details: dict[str, Any] | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_email: str | None = None,
    actor_role: str | None = None,
) -> AuditEvent:
    ctx = get_context()
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _AUDIT_LOCK_KEY})
    prev = db.execute(
        select(AuditEvent.hash).order_by(AuditEvent.id.desc()).limit(1)
    ).scalar_one_or_none()
    event = AuditEvent(
        # Microsecond precision survives the Postgres round trip, so hashes re-verify exactly.
        occurred_at=datetime.now(UTC),
        actor_user_id=actor_user_id or (ctx.user_id if ctx else None),
        actor_email=actor_email or (ctx.email if ctx else None),
        actor_role=actor_role or (ctx.role if ctx else None),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        request_id=ctx.request_id if ctx else None,
        ip_address=ctx.ip_address if ctx else None,
        details=json.loads(json.dumps(redact(details or {}), default=str)),
        prev_hash=prev or GENESIS_HASH,
    )
    event.hash = compute_hash(event)
    db.add(event)
    db.flush()
    return event


def verify_chain(db: Session, batch: int = 5000) -> dict[str, Any]:
    """Walk the whole chain; report the first broken link, if any."""
    expected_prev = GENESIS_HASH
    checked = 0
    last_id = 0
    while True:
        rows = (
            db.execute(
                select(AuditEvent)
                .where(AuditEvent.id > last_id)
                .order_by(AuditEvent.id)
                .limit(batch)
            )
            .scalars()
            .all()
        )
        if not rows:
            break
        for e in rows:
            if e.prev_hash != expected_prev or compute_hash(e) != e.hash:
                return {"valid": False, "checked": checked, "first_invalid_id": e.id}
            expected_prev = e.hash
            checked += 1
            last_id = e.id
    return {"valid": True, "checked": checked, "first_invalid_id": None}
