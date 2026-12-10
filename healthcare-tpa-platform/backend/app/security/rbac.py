"""Role-based access control: roles map to permissions; endpoints require permissions.

employer_hr users additionally get row-level scoping to their own employer (see deps.py).
"""

from enum import StrEnum

from app.models import Role


class Perm(StrEnum):
    EMPLOYERS_READ = "employers:read"
    EMPLOYERS_WRITE = "employers:write"
    PLANS_READ = "plans:read"
    PLANS_WRITE = "plans:write"
    MEMBERS_READ = "members:read"
    MEMBERS_WRITE = "members:write"
    PHI_REVEAL = "phi:reveal"
    ENROLLMENTS_READ = "enrollments:read"
    ENROLLMENTS_WRITE = "enrollments:write"
    DOCUMENTS_READ = "documents:read"
    DOCUMENTS_WRITE = "documents:write"
    AUDIT_READ = "audit:read"
    USERS_MANAGE = "users:manage"


_READ_ALL = {
    Perm.EMPLOYERS_READ,
    Perm.PLANS_READ,
    Perm.MEMBERS_READ,
    Perm.ENROLLMENTS_READ,
}

ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    Role.ADMIN: frozenset(Perm),
    Role.ENROLLMENT_SPECIALIST: frozenset(
        _READ_ALL
        | {
            Perm.MEMBERS_WRITE,
            Perm.ENROLLMENTS_WRITE,
            Perm.PHI_REVEAL,
            Perm.DOCUMENTS_READ,
            Perm.DOCUMENTS_WRITE,
        }
    ),
    # Scoped to one employer. Can maintain their own census and elections, but cannot
    # unmask SSNs or edit plan design.
    Role.EMPLOYER_HR: frozenset(
        _READ_ALL | {Perm.MEMBERS_WRITE, Perm.ENROLLMENTS_WRITE, Perm.DOCUMENTS_WRITE}
    ),
    # Read-only oversight, including the audit trail; no PHI unmasking, no documents.
    Role.AUDITOR: frozenset(_READ_ALL | {Perm.AUDIT_READ}),
}


def has_permission(role: Role | str, perm: Perm) -> bool:
    return perm in ROLE_PERMISSIONS[Role(role)]
