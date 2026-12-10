from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.db import get_db
from app.deps import CurrentUser, require
from app.models import AuditEvent
from app.routers._common import Paging
from app.schemas import AuditEventOut, AuditVerifyOut, Page
from app.security.rbac import Perm

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/events", response_model=Page[AuditEventOut])
def list_events(
    action: str | None = Query(
        None, max_length=80, description="Exact action or prefix ending in '.'"
    ),
    entity_type: str | None = None,
    entity_id: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    since: datetime | None = None,
    paging: Paging = Depends(),
    _: CurrentUser = Depends(require(Perm.AUDIT_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(AuditEvent)
    if action:
        stmt = stmt.where(
            AuditEvent.action.startswith(action)
            if action.endswith(".")
            else AuditEvent.action == action
        )
    if entity_type:
        stmt = stmt.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditEvent.entity_id == entity_id)
    if actor_user_id:
        stmt = stmt.where(AuditEvent.actor_user_id == actor_user_id)
    if since:
        stmt = stmt.where(AuditEvent.occurred_at >= since)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        db.execute(stmt.order_by(AuditEvent.id.desc()).limit(paging.limit).offset(paging.offset))
        .scalars()
        .all()
    )
    return Page(items=rows, total=total, limit=paging.limit, offset=paging.offset)


@router.get("/verify", response_model=AuditVerifyOut)
def verify(
    _: CurrentUser = Depends(require(Perm.AUDIT_READ)),
    db: Session = Depends(get_db),
):
    """Recompute the hash chain end to end and report the first tampered row, if any."""
    return audit.verify_chain(db)
