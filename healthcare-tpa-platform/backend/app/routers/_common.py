from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


def snapshot(obj: Any, fields: list[str]) -> dict[str, Any]:
    out = {}
    for f in fields:
        v = getattr(obj, f)
        out[f] = v.value if hasattr(v, "value") else v
    return out


def get_or_404(db: Session, model: type, id_: Any):
    obj = db.get(model, id_)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return obj


def flush_or_409(db: Session, message: str = "Conflicts with an existing record") -> None:
    """Flush pending inserts so unique-constraint violations surface as 409, not 500."""
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, message) from None


def commit_or_409(db: Session, message: str = "Conflicts with an existing record") -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, message) from None


class Paging:
    def __init__(
        self,
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ):
        self.limit = limit
        self.offset = offset
