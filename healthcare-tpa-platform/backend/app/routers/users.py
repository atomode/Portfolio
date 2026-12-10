from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.db import get_db
from app.deps import CurrentUser, require
from app.models import Employer, RefreshToken, User
from app.routers._common import commit_or_409, flush_or_409, get_or_404
from app.routers.auth import user_out
from app.schemas import UserCreate, UserOut
from app.security.passwords import hash_password
from app.security.rbac import Perm
from app.security.tokens import revoke_family

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(_: CurrentUser = Depends(require(Perm.USERS_MANAGE)), db: Session = Depends(get_db)):
    return [user_out(u) for u in db.execute(select(User).order_by(User.email)).scalars()]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreate,
    _: CurrentUser = Depends(require(Perm.USERS_MANAGE)),
    db: Session = Depends(get_db),
):
    if body.employer_id:
        get_or_404(db, Employer, body.employer_id)
    user = User(
        email=body.email.lower(),
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=body.role,
        employer_id=body.employer_id,
    )
    db.add(user)
    flush_or_409(db, "Email already registered")
    audit.record(
        db,
        "user.create",
        entity_type="user",
        entity_id=user.id,
        details={
            "email": user.email,
            "role": user.role.value,
            "employer_id": str(user.employer_id) if user.employer_id else None,
        },
    )
    commit_or_409(db, "Email already registered")
    return user_out(user)


@router.post("/{user_id}/deactivate", response_model=UserOut)
def deactivate_user(
    user_id: uuid.UUID,
    _: CurrentUser = Depends(require(Perm.USERS_MANAGE)),
    db: Session = Depends(get_db),
):
    user = get_or_404(db, User, user_id)
    user.is_active = False
    families = db.execute(
        select(func.distinct(RefreshToken.family_id)).where(RefreshToken.user_id == user.id)
    ).scalars()
    for fam in families:
        revoke_family(db, fam)
    audit.record(db, "user.deactivate", entity_type="user", entity_id=user.id)
    db.commit()
    return user_out(user)
