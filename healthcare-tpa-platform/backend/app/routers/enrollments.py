"""Enrollments: a member's election of a plan at a coverage tier, with eligibility rules."""

from __future__ import annotations

import uuid
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app import audit
from app.db import get_db
from app.deps import CurrentUser, require
from app.models import (
    CoverageTier,
    Enrollment,
    EnrollmentStatus,
    Member,
    Plan,
    PlanType,
    Relationship,
)
from app.routers._common import Paging, get_or_404
from app.schemas import EnrollmentCreate, EnrollmentOut, EnrollmentTerminate, Page
from app.security.rbac import Perm

router = APIRouter(prefix="/enrollments", tags=["enrollments"])

CENTS = Decimal("0.01")

# Which subscriber tiers cover which dependent relationships
TIER_COVERS: dict[CoverageTier, set[Relationship]] = {
    CoverageTier.EMPLOYEE: set(),
    CoverageTier.EMPLOYEE_SPOUSE: {Relationship.SPOUSE, Relationship.DOMESTIC_PARTNER},
    CoverageTier.EMPLOYEE_CHILDREN: {Relationship.CHILD},
    CoverageTier.FAMILY: {Relationship.SPOUSE, Relationship.DOMESTIC_PARTNER, Relationship.CHILD},
}


def _unprocessable(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, msg)


def to_out(e: Enrollment) -> EnrollmentOut:
    out = EnrollmentOut.model_validate(e)
    out.member_name = f"{e.member.first_name} {e.member.last_name}"
    out.plan_name, out.plan_type = e.plan.name, e.plan.plan_type
    if e.member.relationship_to_subscriber == Relationship.SELF:
        # The tier premium is billed once, on the subscriber's enrollment.
        premium = Decimal(e.plan.rates[e.coverage_tier.value])
        employer = (premium * e.plan.employer_contribution_pct / 100).quantize(CENTS, ROUND_HALF_UP)
        out.monthly_premium, out.employer_monthly = premium, employer
        out.employee_monthly = premium - employer
    return out


def _overlapping(db: Session, member_id: uuid.UUID, plan_type: PlanType, start, end):
    return (
        db.execute(
            select(Enrollment)
            .join(Plan, Plan.id == Enrollment.plan_id)
            .where(
                Enrollment.member_id == member_id,
                Plan.plan_type == plan_type,
                Enrollment.effective_date <= end,
                or_(Enrollment.termination_date.is_(None), Enrollment.termination_date >= start),
            )
        )
        .scalars()
        .first()
    )


@router.get("", response_model=Page[EnrollmentOut])
def list_enrollments(
    member_id: uuid.UUID | None = None,
    plan_id: uuid.UUID | None = None,
    employer_id: uuid.UUID | None = None,
    status_: EnrollmentStatus | None = Query(None, alias="status"),
    paging: Paging = Depends(),
    current: CurrentUser = Depends(require(Perm.ENROLLMENTS_READ)),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Enrollment)
        .join(Member, Member.id == Enrollment.member_id)
        .options(joinedload(Enrollment.member), joinedload(Enrollment.plan))
    )
    if current.employer_scope:
        stmt = stmt.where(Member.employer_id == current.employer_scope)
    if employer_id:
        stmt = stmt.where(Member.employer_id == employer_id)
    if member_id:
        stmt = stmt.where(Enrollment.member_id == member_id)
    if plan_id:
        stmt = stmt.where(Enrollment.plan_id == plan_id)
    if status_:
        stmt = stmt.where(Enrollment.status == status_)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(Enrollment.effective_date.desc(), Member.last_name, Enrollment.id)
        .limit(paging.limit)
        .offset(paging.offset)
    ).scalars()
    return Page(
        items=[to_out(e) for e in rows], total=total, limit=paging.limit, offset=paging.offset
    )


@router.post("", response_model=EnrollmentOut, status_code=status.HTTP_201_CREATED)
def create_enrollment(
    body: EnrollmentCreate,
    current: CurrentUser = Depends(require(Perm.ENROLLMENTS_WRITE)),
    db: Session = Depends(get_db),
):
    member = get_or_404(db, Member, body.member_id)
    current.check_employer(member.employer_id)
    plan = get_or_404(db, Plan, body.plan_id)
    if plan.employer_id != member.employer_id:
        raise _unprocessable("Plan is not offered by the member's employer")
    if not plan.plan_year_start <= body.effective_date <= plan.plan_year_end:
        raise _unprocessable("effective_date must fall within the plan year")
    if body.coverage_tier.value not in plan.rates:
        raise _unprocessable(f"Plan has no rate for tier {body.coverage_tier.value}")

    # Serialize enrollment changes per member so the overlap check can't race.
    db.execute(select(Member.id).where(Member.id == member.id).with_for_update())
    clash = _overlapping(db, member.id, plan.plan_type, body.effective_date, plan.plan_year_end)
    if clash:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Member already has {plan.plan_type.value} coverage overlapping this period "
            f"(enrollment {clash.id})",
        )

    if member.relationship_to_subscriber != Relationship.SELF:
        sub_enr = (
            db.execute(
                select(Enrollment).where(
                    Enrollment.member_id == member.subscriber_id,
                    Enrollment.plan_id == plan.id,
                    Enrollment.effective_date <= body.effective_date,
                    or_(
                        Enrollment.termination_date.is_(None),
                        Enrollment.termination_date >= body.effective_date,
                    ),
                )
            )
            .scalars()
            .first()
        )
        if sub_enr is None:
            raise _unprocessable("Subscriber must be enrolled in this plan on the effective date")
        if member.relationship_to_subscriber not in TIER_COVERS[sub_enr.coverage_tier]:
            raise _unprocessable(
                f"Subscriber's tier {sub_enr.coverage_tier.value} does not cover a "
                f"{member.relationship_to_subscriber.value}"
            )
        if body.coverage_tier != sub_enr.coverage_tier:
            raise _unprocessable("Dependent coverage tier must match the subscriber's tier")

    enr = Enrollment(
        member_id=member.id,
        plan_id=plan.id,
        coverage_tier=body.coverage_tier,
        effective_date=body.effective_date,
        status=EnrollmentStatus.ACTIVE,
    )
    db.add(enr)
    db.flush()
    audit.record(
        db,
        "enrollment.create",
        entity_type="enrollment",
        entity_id=enr.id,
        details={
            "member_id": str(member.id),
            "plan_id": str(plan.id),
            "coverage_tier": body.coverage_tier.value,
            "effective_date": body.effective_date,
        },
    )
    db.commit()
    db.refresh(enr)
    return to_out(enr)


@router.get("/{enrollment_id}", response_model=EnrollmentOut)
def get_enrollment(
    enrollment_id: uuid.UUID,
    current: CurrentUser = Depends(require(Perm.ENROLLMENTS_READ)),
    db: Session = Depends(get_db),
):
    enr = get_or_404(db, Enrollment, enrollment_id)
    current.check_employer(enr.member.employer_id)
    return to_out(enr)


@router.post("/{enrollment_id}/terminate", response_model=EnrollmentOut)
def terminate_enrollment(
    enrollment_id: uuid.UUID,
    body: EnrollmentTerminate,
    current: CurrentUser = Depends(require(Perm.ENROLLMENTS_WRITE)),
    db: Session = Depends(get_db),
):
    enr = get_or_404(db, Enrollment, enrollment_id)
    current.check_employer(enr.member.employer_id)
    if enr.status == EnrollmentStatus.TERMINATED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Enrollment is already terminated")
    if body.termination_date < enr.effective_date:
        raise _unprocessable("termination_date cannot precede effective_date")
    if body.termination_date > enr.plan.plan_year_end:
        raise _unprocessable("termination_date cannot be after the plan year end")

    targets = [enr]
    if enr.member.relationship_to_subscriber == Relationship.SELF:
        # Dependents lose coverage when the subscriber does.
        targets += (
            db.execute(
                select(Enrollment)
                .join(Member, Member.id == Enrollment.member_id)
                .where(
                    Member.subscriber_id == enr.member_id,
                    Enrollment.plan_id == enr.plan_id,
                    Enrollment.status == EnrollmentStatus.ACTIVE,
                )
            )
            .scalars()
            .all()
        )
    for t in targets:
        cascaded = t.id != enr.id
        t.termination_date = max(body.termination_date, t.effective_date)
        t.status = EnrollmentStatus.TERMINATED
        t.termination_reason = (
            f"Subscriber coverage terminated: {body.reason}" if cascaded else body.reason
        )
        audit.record(
            db,
            "enrollment.terminate",
            entity_type="enrollment",
            entity_id=t.id,
            details={
                "termination_date": t.termination_date,
                "reason": body.reason,
                "cascaded_from": str(enr.id) if cascaded else None,
            },
        )
    db.commit()
    return to_out(enr)
