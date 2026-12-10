from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.db import get_db
from app.deps import CurrentUser, require
from app.models import Employer, Enrollment, EnrollmentStatus, Plan, PlanType
from app.routers._common import Paging, commit_or_409, flush_or_409, get_or_404, snapshot
from app.schemas import Page, PlanCreate, PlanOut, PlanUpdate
from app.security.rbac import Perm

router = APIRouter(prefix="/plans", tags=["plans"])

FIELDS = [
    "name",
    "plan_type",
    "carrier",
    "plan_year_start",
    "plan_year_end",
    "rates",
    "employer_contribution_pct",
]


def _rates_json(rates) -> dict[str, str]:
    return {tier.value: f"{amount:.2f}" for tier, amount in rates.items()}


@router.get("", response_model=Page[PlanOut])
def list_plans(
    employer_id: uuid.UUID | None = None,
    plan_type: PlanType | None = None,
    paging: Paging = Depends(),
    current: CurrentUser = Depends(require(Perm.PLANS_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(Plan)
    if current.employer_scope:
        stmt = stmt.where(Plan.employer_id == current.employer_scope)
    if employer_id:
        stmt = stmt.where(Plan.employer_id == employer_id)
    if plan_type:
        stmt = stmt.where(Plan.plan_type == plan_type)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        db.execute(
            stmt.order_by(Plan.plan_type, Plan.name).limit(paging.limit).offset(paging.offset)
        )
        .scalars()
        .all()
    )
    return Page(items=rows, total=total, limit=paging.limit, offset=paging.offset)


@router.post("", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def create_plan(
    body: PlanCreate,
    _: CurrentUser = Depends(require(Perm.PLANS_WRITE)),
    db: Session = Depends(get_db),
):
    get_or_404(db, Employer, body.employer_id)
    data = body.model_dump()
    data["rates"] = _rates_json(body.rates)
    plan = Plan(**data)
    db.add(plan)
    flush_or_409(db, "A plan with this name already exists for that plan year")
    audit.record(
        db,
        "plan.create",
        entity_type="plan",
        entity_id=plan.id,
        details={"employer_id": str(plan.employer_id), "after": snapshot(plan, FIELDS)},
    )
    commit_or_409(db, "A plan with this name already exists for that plan year")
    return plan


@router.get("/{plan_id}", response_model=PlanOut)
def get_plan(
    plan_id: uuid.UUID,
    current: CurrentUser = Depends(require(Perm.PLANS_READ)),
    db: Session = Depends(get_db),
):
    plan = get_or_404(db, Plan, plan_id)
    current.check_employer(plan.employer_id)
    return plan


@router.patch("/{plan_id}", response_model=PlanOut)
def update_plan(
    plan_id: uuid.UUID,
    body: PlanUpdate,
    _: CurrentUser = Depends(require(Perm.PLANS_WRITE)),
    db: Session = Depends(get_db),
):
    plan = get_or_404(db, Plan, plan_id)
    before = snapshot(plan, FIELDS)
    data = body.model_dump(exclude_unset=True)
    if "rates" in data:
        new_rates = _rates_json(body.rates)
        # Removing a tier that active enrollments are priced on would orphan them.
        in_use = set(
            db.execute(
                select(Enrollment.coverage_tier).where(
                    Enrollment.plan_id == plan.id, Enrollment.status == EnrollmentStatus.ACTIVE
                )
            ).scalars()
        )
        missing = sorted(t.value for t in in_use if t.value not in new_rates)
        if missing:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Active enrollments use tiers missing from new rates: {', '.join(missing)}",
            )
        data["rates"] = new_rates
    for k, v in data.items():
        setattr(plan, k, v)
    changes = audit.diff(before, snapshot(plan, FIELDS))
    if changes:
        audit.record(
            db, "plan.update", entity_type="plan", entity_id=plan.id, details={"changes": changes}
        )
    db.commit()
    return plan
