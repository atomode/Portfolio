from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import audit
from app.db import get_db
from app.deps import CurrentUser, require
from app.models import Employer, Member, Plan
from app.routers._common import Paging, commit_or_409, flush_or_409, get_or_404, snapshot
from app.schemas import EmployerCreate, EmployerOut, EmployerUpdate, Page
from app.security.rbac import Perm

router = APIRouter(prefix="/employers", tags=["employers"])

FIELDS = ["name", "group_number", "ein", "industry", "state", "is_active"]


def _with_counts(db: Session, employers: list[Employer]) -> list[EmployerOut]:
    ids = [e.id for e in employers]
    members = dict(
        db.execute(
            select(Member.employer_id, func.count())
            .where(Member.employer_id.in_(ids))
            .group_by(Member.employer_id)
        ).all()
    )
    plans = dict(
        db.execute(
            select(Plan.employer_id, func.count())
            .where(Plan.employer_id.in_(ids))
            .group_by(Plan.employer_id)
        ).all()
    )
    out = []
    for e in employers:
        o = EmployerOut.model_validate(e)
        o.member_count, o.plan_count = members.get(e.id, 0), plans.get(e.id, 0)
        out.append(o)
    return out


@router.get("", response_model=Page[EmployerOut])
def list_employers(
    q: str | None = Query(None, max_length=100),
    paging: Paging = Depends(),
    current: CurrentUser = Depends(require(Perm.EMPLOYERS_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(Employer)
    if current.employer_scope:
        stmt = stmt.where(Employer.id == current.employer_scope)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Employer.name.ilike(like), Employer.group_number.ilike(like)))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        db.execute(stmt.order_by(Employer.name).limit(paging.limit).offset(paging.offset))
        .scalars()
        .all()
    )
    return Page(
        items=_with_counts(db, list(rows)), total=total, limit=paging.limit, offset=paging.offset
    )


@router.post("", response_model=EmployerOut, status_code=status.HTTP_201_CREATED)
def create_employer(
    body: EmployerCreate,
    _: CurrentUser = Depends(require(Perm.EMPLOYERS_WRITE)),
    db: Session = Depends(get_db),
):
    employer = Employer(**body.model_dump())
    db.add(employer)
    flush_or_409(db, "Group number or EIN already exists")
    audit.record(
        db,
        "employer.create",
        entity_type="employer",
        entity_id=employer.id,
        details={"after": snapshot(employer, FIELDS)},
    )
    commit_or_409(db, "Group number or EIN already exists")
    return _with_counts(db, [employer])[0]


@router.get("/{employer_id}", response_model=EmployerOut)
def get_employer(
    employer_id: uuid.UUID,
    current: CurrentUser = Depends(require(Perm.EMPLOYERS_READ)),
    db: Session = Depends(get_db),
):
    current.check_employer(employer_id)
    return _with_counts(db, [get_or_404(db, Employer, employer_id)])[0]


@router.patch("/{employer_id}", response_model=EmployerOut)
def update_employer(
    employer_id: uuid.UUID,
    body: EmployerUpdate,
    _: CurrentUser = Depends(require(Perm.EMPLOYERS_WRITE)),
    db: Session = Depends(get_db),
):
    employer = get_or_404(db, Employer, employer_id)
    before = snapshot(employer, FIELDS)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(employer, k, v)
    changes = audit.diff(before, snapshot(employer, FIELDS))
    if changes:
        audit.record(
            db,
            "employer.update",
            entity_type="employer",
            entity_id=employer.id,
            details={"changes": changes},
        )
    db.commit()
    return _with_counts(db, [employer])[0]
