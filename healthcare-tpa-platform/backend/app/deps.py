from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.context import get_context
from app.db import get_db
from app.models import Role, User
from app.security.rbac import Perm, has_permission
from app.security.tokens import AccessClaims, TokenError, decode_access_token

_bearer = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    user: User
    claims: AccessClaims

    @property
    def role(self) -> Role:
        return self.user.role

    @property
    def employer_scope(self) -> uuid.UUID | None:
        """None = all employers; otherwise the only employer this user may touch."""
        return self.user.employer_id if self.user.role == Role.EMPLOYER_HR else None

    def check_employer(self, employer_id: uuid.UUID) -> None:
        scope = self.employer_scope
        if scope is not None and scope != employer_id:
            # 404 rather than 403: don't confirm that another employer's record exists.
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if creds is None:
        raise unauthorized
    try:
        claims = decode_access_token(creds.credentials)
    except TokenError:
        raise unauthorized from None
    user = db.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise unauthorized
    ctx = get_context()
    if ctx:
        ctx.user_id, ctx.email, ctx.role = user.id, user.email, user.role.value
    return CurrentUser(user=user, claims=claims)


def require(perm: Perm) -> Callable[..., CurrentUser]:
    def dependency(current: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not has_permission(current.role, perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {perm.value}")
        return current

    dependency.__name__ = f"require_{perm.name.lower()}"
    return dependency
