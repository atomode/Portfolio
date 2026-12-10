from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models import CoverageTier, EnrollmentStatus, PlanType, Relationship, Role

T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


# --- auth -------------------------------------------------------------------------------------
class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class RefreshRequest(BaseModel):
    # Optional: browsers send the httpOnly cookie instead.
    refresh_token: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int
    refresh_token: str


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    employer_id: uuid.UUID | None
    is_active: bool
    permissions: list[str] = []


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=200)
    role: Role
    employer_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _scope(self):
        if (self.role == Role.EMPLOYER_HR) != (self.employer_id is not None):
            raise ValueError("employer_id is required for employer_hr and only for employer_hr")
        return self


# --- employers --------------------------------------------------------------------------------
class EmployerBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    group_number: str = Field(pattern=r"^[A-Z0-9-]{3,20}$")
    ein: str = Field(pattern=r"^\d{2}-\d{7}$")
    industry: str | None = Field(default=None, max_length=100)
    state: str = Field(pattern=r"^[A-Z]{2}$")


class EmployerCreate(EmployerBase):
    pass


class EmployerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    is_active: bool | None = None


class EmployerOut(EmployerBase, ORM):
    id: uuid.UUID
    is_active: bool
    created_at: datetime
    member_count: int | None = None
    plan_count: int | None = None


# --- plans ------------------------------------------------------------------------------------
class PlanBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    plan_type: PlanType
    carrier: str = Field(min_length=1, max_length=200)
    plan_year_start: date
    plan_year_end: date
    rates: dict[CoverageTier, Decimal]
    employer_contribution_pct: Decimal = Field(ge=0, le=100)

    @field_validator("rates")
    @classmethod
    def _rates(cls, v: dict[CoverageTier, Decimal]):
        if CoverageTier.EMPLOYEE not in v:
            raise ValueError("rates must include employee_only")
        for tier, amount in v.items():
            if amount < 0 or amount.as_tuple().exponent < -2:
                raise ValueError(f"invalid rate for {tier.value}")
        return v

    @model_validator(mode="after")
    def _year(self):
        if self.plan_year_end <= self.plan_year_start:
            raise ValueError("plan_year_end must be after plan_year_start")
        return self


class PlanCreate(PlanBase):
    employer_id: uuid.UUID


class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    carrier: str | None = Field(default=None, min_length=1, max_length=200)
    rates: dict[CoverageTier, Decimal] | None = None
    employer_contribution_pct: Decimal | None = Field(default=None, ge=0, le=100)


class PlanOut(ORM):
    id: uuid.UUID
    employer_id: uuid.UUID
    name: str
    plan_type: PlanType
    carrier: str
    plan_year_start: date
    plan_year_end: date
    rates: dict[str, Decimal]
    employer_contribution_pct: Decimal
    created_at: datetime


# --- members ----------------------------------------------------------------------------------
_PHONE = re.compile(r"^\+?[0-9 ()-]{7,20}$")


def _validate_phone(v: str | None) -> str | None:
    if v is not None and not _PHONE.match(v):
        raise ValueError("invalid phone number")
    return v


class MemberCreate(BaseModel):
    employer_id: uuid.UUID
    subscriber_id: uuid.UUID | None = None
    relationship_to_subscriber: Relationship = Relationship.SELF
    employee_number: str | None = Field(default=None, max_length=40)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    hire_date: date | None = None
    ssn: str = Field(description="9 digits, dashes optional")
    date_of_birth: date
    email: EmailStr | None = None
    phone: str | None = None
    address: str | None = Field(default=None, max_length=300)

    @field_validator("ssn")
    @classmethod
    def _ssn(cls, v: str) -> str:
        digits = re.sub(r"\D", "", v)
        if len(digits) != 9 or digits.startswith(("000", "666", "9")) or digits[3:5] == "00":
            raise ValueError("invalid SSN")
        return digits

    _phone = field_validator("phone")(classmethod(lambda cls, v: _validate_phone(v)))

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: date) -> date:
        if v > date.today() or v.year < 1900:
            raise ValueError("date_of_birth out of range")
        return v

    @model_validator(mode="after")
    def _relationship(self):
        is_self = self.relationship_to_subscriber == Relationship.SELF
        if is_self == (self.subscriber_id is not None):
            raise ValueError("dependents need subscriber_id; subscribers (self) must not have one")
        return self


class MemberUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    email: EmailStr | None = None
    phone: str | None = None
    address: str | None = Field(default=None, max_length=300)

    _phone = field_validator("phone")(classmethod(lambda cls, v: _validate_phone(v)))


class MemberOut(ORM):
    """Default representation: PHI masked."""

    id: uuid.UUID
    employer_id: uuid.UUID
    subscriber_id: uuid.UUID | None
    relationship_to_subscriber: Relationship
    employee_number: str | None
    first_name: str
    last_name: str
    hire_date: date | None
    ssn_masked: str
    created_at: datetime


class MemberPHI(BaseModel):
    """Unmasked PHI: only returned by the audited /phi endpoint."""

    id: uuid.UUID
    ssn: str
    date_of_birth: date
    email: str | None
    phone: str | None
    address: str | None


class MemberSearch(BaseModel):
    """POST body so the SSN never lands in URLs, proxy logs or browser history."""

    ssn: str


# --- enrollments ------------------------------------------------------------------------------
class EnrollmentCreate(BaseModel):
    member_id: uuid.UUID
    plan_id: uuid.UUID
    coverage_tier: CoverageTier
    effective_date: date


class EnrollmentTerminate(BaseModel):
    termination_date: date
    reason: str = Field(min_length=1, max_length=200)


class EnrollmentOut(ORM):
    id: uuid.UUID
    member_id: uuid.UUID
    plan_id: uuid.UUID
    coverage_tier: CoverageTier
    effective_date: date
    termination_date: date | None
    status: EnrollmentStatus
    termination_reason: str | None
    created_at: datetime
    member_name: str | None = None
    plan_name: str | None = None
    plan_type: PlanType | None = None
    monthly_premium: Decimal | None = None
    employer_monthly: Decimal | None = None
    employee_monthly: Decimal | None = None


# --- documents & audit ------------------------------------------------------------------------
class DocumentOut(ORM):
    id: uuid.UUID
    member_id: uuid.UUID
    document_type: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_at: datetime


class AuditEventOut(ORM):
    id: int
    occurred_at: datetime
    actor_user_id: uuid.UUID | None
    actor_email: str | None
    actor_role: str | None
    action: str
    entity_type: str | None
    entity_id: str | None
    request_id: str | None
    ip_address: str | None
    details: dict
    prev_hash: str
    hash: str


class AuditVerifyOut(BaseModel):
    valid: bool
    checked: int
    first_invalid_id: int | None


class DashboardOut(BaseModel):
    employers: int
    plans: int
    members: int
    subscribers: int
    active_enrollments: int
    enrollments_by_plan_type: dict[str, int]
    monthly_premium_total: Decimal
    recent_audit_events: int
