"""Relational data model.

Columns typed ``EncryptedString`` hold AES-GCM ciphertext in Postgres; see app/security/crypto.py.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.security.crypto import EncryptedString


def _enum(cls: type[enum.Enum], name: str) -> Enum:
    return Enum(cls, name=name, values_callable=lambda e: [m.value for m in e])


class Role(str, enum.Enum):
    ADMIN = "admin"
    ENROLLMENT_SPECIALIST = "enrollment_specialist"
    EMPLOYER_HR = "employer_hr"
    AUDITOR = "auditor"


class PlanType(str, enum.Enum):
    MEDICAL = "medical"
    DENTAL = "dental"
    VISION = "vision"


class CoverageTier(str, enum.Enum):
    EMPLOYEE = "employee_only"
    EMPLOYEE_SPOUSE = "employee_spouse"
    EMPLOYEE_CHILDREN = "employee_children"
    FAMILY = "family"


class Relationship(str, enum.Enum):
    SELF = "self"
    SPOUSE = "spouse"
    CHILD = "child"
    DOMESTIC_PARTNER = "domestic_partner"


class EnrollmentStatus(str, enum.Enum):
    ACTIVE = "active"
    TERMINATED = "terminated"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[Role] = mapped_column(_enum(Role, "user_role"), nullable=False)
    # employer_hr users are scoped to exactly one employer
    employer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("employers.id", ondelete="RESTRICT"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "(role = 'employer_hr') = (employer_id IS NOT NULL)",
            name="employer_hr_requires_employer",
        ),
    )


class RefreshToken(Base):
    """Opaque refresh tokens, stored only as SHA-256 hashes.

    Tokens issued from one login share a ``family_id``. Each refresh marks the presented token
    used and issues a successor; presenting an already-used token revokes the whole family.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class Employer(TimestampMixin, Base):
    __tablename__ = "employers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    group_number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    ein: Mapped[str] = mapped_column(String(10), unique=True, nullable=False)
    industry: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(2), nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)

    plans: Mapped[list[Plan]] = relationship(back_populates="employer")


class Plan(TimestampMixin, Base):
    __tablename__ = "plans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    employer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    plan_type: Mapped[PlanType] = mapped_column(_enum(PlanType, "plan_type"), nullable=False)
    carrier: Mapped[str] = mapped_column(String(200), nullable=False)
    plan_year_start: Mapped[date] = mapped_column(Date, nullable=False)
    plan_year_end: Mapped[date] = mapped_column(Date, nullable=False)
    # Monthly premium per coverage tier, e.g. {"employee_only": "450.00", "family": "1320.00"}
    rates: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False)
    employer_contribution_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)

    employer: Mapped[Employer] = relationship(back_populates="plans")

    __table_args__ = (
        CheckConstraint("plan_year_end > plan_year_start", name="plan_year_order"),
        CheckConstraint(
            "employer_contribution_pct BETWEEN 0 AND 100", name="contribution_pct_range"
        ),
        UniqueConstraint("employer_id", "name", "plan_year_start", name="uq_plan_per_year"),
    )


class Member(TimestampMixin, Base):
    """Employees (relationship='self') and their dependents."""

    __tablename__ = "members"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    employer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    subscriber_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("members.id", ondelete="RESTRICT"), index=True
    )
    relationship_to_subscriber: Mapped[Relationship] = mapped_column(
        _enum(Relationship, "relationship"), nullable=False
    )
    employee_number: Mapped[str | None] = mapped_column(String(40))
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    hire_date: Mapped[date | None] = mapped_column(Date)

    # --- PHI / PII: ciphertext at rest -------------------------------------------------------
    ssn: Mapped[str] = mapped_column(EncryptedString("members.ssn"), nullable=False)
    date_of_birth: Mapped[str] = mapped_column(
        EncryptedString("members.date_of_birth"), nullable=False
    )
    email: Mapped[str | None] = mapped_column(EncryptedString("members.email"))
    phone: Mapped[str | None] = mapped_column(EncryptedString("members.phone"))
    address: Mapped[str | None] = mapped_column(EncryptedString("members.address"))
    # Non-sensitive derivatives used for display and lookup
    ssn_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    ssn_blind_index: Mapped[str] = mapped_column(String(64), nullable=False)

    dependents: Mapped[list[Member]] = relationship(back_populates="subscriber")
    subscriber: Mapped[Member | None] = relationship(
        back_populates="dependents", remote_side="Member.id"
    )

    __table_args__ = (
        CheckConstraint(
            "(relationship_to_subscriber = 'self') = (subscriber_id IS NULL)",
            name="dependent_has_subscriber",
        ),
        UniqueConstraint("employer_id", "ssn_blind_index", name="uq_member_ssn_per_employer"),
        Index(
            "uq_employee_number",
            "employer_id",
            "employee_number",
            unique=True,
            postgresql_where="employee_number IS NOT NULL",
        ),
        Index("ix_members_name", "employer_id", "last_name", "first_name"),
    )


class Enrollment(TimestampMixin, Base):
    __tablename__ = "enrollments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("members.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("plans.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    coverage_tier: Mapped[CoverageTier] = mapped_column(
        _enum(CoverageTier, "coverage_tier"), nullable=False
    )
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    termination_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[EnrollmentStatus] = mapped_column(
        _enum(EnrollmentStatus, "enrollment_status"), nullable=False
    )
    termination_reason: Mapped[str | None] = mapped_column(String(200))

    member: Mapped[Member] = relationship()
    plan: Mapped[Plan] = relationship()

    __table_args__ = (
        CheckConstraint(
            "termination_date IS NULL OR termination_date >= effective_date",
            name="termination_after_effective",
        ),
    )


class MemberDocument(Base):
    """Metadata for files stored in object storage (MinIO). The bytes never touch Postgres."""

    __tablename__ = "member_documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("members.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    document_type: Mapped[str] = mapped_column(String(50), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    object_key: Mapped[str] = mapped_column(String(300), unique=True, nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AuditEvent(Base):
    """Append-only audit trail.

    Immutability is enforced in the database, not just the app: a trigger rejects UPDATE,
    DELETE and TRUNCATE (see migration 0001). Each row also carries a SHA-256 hash chained to
    the previous row, so tampering by a superuser who bypasses the trigger is detectable via
    ``GET /audit/verify``.
    """

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Deliberately not a foreign key: audit history must outlive users.
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    actor_email: Mapped[str | None] = mapped_column(String(254))
    actor_role: Mapped[str | None] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    __table_args__ = (Index("ix_audit_entity", "entity_type", "entity_id"),)
