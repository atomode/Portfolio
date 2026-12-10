from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import Numeric, String, cast, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import CurrentUser, require
from app.models import (
    AuditEvent,
    Employer,
    Enrollment,
    EnrollmentStatus,
    Member,
    Plan,
    Relationship,
)
from app.schemas import DashboardOut
from app.security.rbac import Perm, has_permission

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardOut)
def dashboard(
    current: CurrentUser = Depends(require(Perm.ENROLLMENTS_READ)),
    db: Session = Depends(get_db),
):
    scope = current.employer_scope

    def scoped(stmt, col):
        return stmt.where(col == scope) if scope else stmt

    employers = db.execute(scoped(select(func.count(Employer.id)), Employer.id)).scalar_one()
    plans = db.execute(scoped(select(func.count(Plan.id)), Plan.employer_id)).scalar_one()
    members = db.execute(scoped(select(func.count(Member.id)), Member.employer_id)).scalar_one()
    subscribers = db.execute(
        scoped(select(func.count(Member.id)), Member.employer_id).where(
            Member.relationship_to_subscriber == Relationship.SELF
        )
    ).scalar_one()
    active_q = scoped(
        select(Plan.plan_type, func.count(Enrollment.id))
        .join(Member, Member.id == Enrollment.member_id)
        .join(Plan, Plan.id == Enrollment.plan_id)
        .where(Enrollment.status == EnrollmentStatus.ACTIVE),
        Member.employer_id,
    ).group_by(Plan.plan_type)
    by_type = {pt.value: n for pt, n in db.execute(active_q).all()}
    # Tier premium is billed on the subscriber's enrollment only.
    rate = Plan.rates[cast(Enrollment.coverage_tier, String)].astext.cast(Numeric(12, 2))
    premium = db.execute(
        scoped(
            select(func.coalesce(func.sum(rate), 0))
            .select_from(Enrollment)
            .join(Member, Member.id == Enrollment.member_id)
            .join(Plan, Plan.id == Enrollment.plan_id)
            .where(
                Enrollment.status == EnrollmentStatus.ACTIVE,
                Member.relationship_to_subscriber == Relationship.SELF,
            ),
            Member.employer_id,
        )
    ).scalar_one()
    recent = 0
    if has_permission(current.role, Perm.AUDIT_READ):
        recent = db.execute(
            select(func.count(AuditEvent.id)).where(
                AuditEvent.occurred_at >= datetime.now(UTC) - timedelta(days=1)
            )
        ).scalar_one()
    return DashboardOut(
        employers=employers,
        plans=plans,
        members=members,
        subscribers=subscribers,
        active_enrollments=sum(by_type.values()),
        enrollments_by_plan_type=by_type,
        monthly_premium_total=Decimal(premium),
        recent_audit_events=recent,
    )
