from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.db import get_db
from app.deps import CurrentUser, get_current_user
from app.models import User
from app.redis_client import get_redis
from app.schemas import LoginRequest, RefreshRequest, TokenResponse, UserOut
from app.security.passwords import verify_password
from app.security.rbac import ROLE_PERMISSIONS
from app.security.tokens import (
    RefreshReuseDetected,
    TokenError,
    create_access_token,
    find_refresh_family,
    issue_refresh_token,
    revoke_access_token,
    revoke_family,
    rotate_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "tpa_refresh"
FAIL_PREFIX = "tpa:login:fail:"


def _set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=s.refresh_token_ttl_seconds,
        httponly=True,
        secure=s.refresh_cookie_secure,
        samesite="strict",
        path="/",
    )


def user_out(user: User) -> UserOut:
    out = UserOut.model_validate(user)
    out.permissions = sorted(p.value for p in ROLE_PERMISSIONS[user.role])
    return out


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    email = body.email.lower()
    r = get_redis()
    fail_key = FAIL_PREFIX + email
    attempts = int(r.get(fail_key) or 0)
    if attempts >= s.login_max_attempts:
        audit.record(db, "auth.login_locked", details={"email": email}, actor_email=email)
        db.commit()
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many failed attempts. Try again later.",
            headers={"Retry-After": str(r.ttl(fail_key))},
        )

    user = db.execute(select(User).where(func.lower(User.email) == email)).scalar_one_or_none()
    ok = verify_password(user.password_hash if user else None, body.password)
    if not ok or user is None or not user.is_active:
        pipe = r.pipeline()
        pipe.incr(fail_key)
        pipe.expire(fail_key, s.login_lockout_seconds)
        pipe.execute()
        audit.record(db, "auth.login_failed", details={"email": email}, actor_email=email)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")

    r.delete(fail_key)
    access, ttl = create_access_token(user)
    refresh, row = issue_refresh_token(db, user.id)
    audit.record(
        db,
        "auth.login",
        entity_type="user",
        entity_id=user.id,
        details={"family_id": str(row.family_id)},
        actor_user_id=user.id,
        actor_email=user.email,
        actor_role=user.role.value,
    )
    db.commit()
    _set_refresh_cookie(response, refresh)
    return TokenResponse(access_token=access, expires_in=ttl, refresh_token=refresh)


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    response: Response,
    body: RefreshRequest | None = None,
    cookie_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    db: Session = Depends(get_db),
):
    raw = (body.refresh_token if body else None) or cookie_token
    if not raw:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing refresh token")
    try:
        new_raw, row = rotate_refresh_token(db, raw)
    except RefreshReuseDetected as exc:
        audit.record(
            db,
            "auth.refresh_reuse_detected",
            entity_type="user",
            entity_id=exc.user_id,
            details={"family_id": str(exc.family_id), "action_taken": "family_revoked"},
            actor_user_id=exc.user_id,
        )
        db.commit()  # persist the family revocation even though the request fails
        response.delete_cookie(REFRESH_COOKIE, path="/")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token reuse detected") from None
    except TokenError:
        db.rollback()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token") from None

    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        revoke_family(db, row.family_id)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account disabled")
    access, ttl = create_access_token(user)
    audit.record(
        db,
        "auth.refresh",
        entity_type="user",
        entity_id=user.id,
        details={"family_id": str(row.family_id)},
        actor_user_id=user.id,
        actor_email=user.email,
        actor_role=user.role.value,
    )
    db.commit()
    _set_refresh_cookie(response, new_raw)
    return TokenResponse(access_token=access, expires_in=ttl, refresh_token=new_raw)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    body: RefreshRequest | None = None,
    cookie_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    revoke_access_token(current.claims)
    raw = (body.refresh_token if body else None) or cookie_token
    if raw:
        row = find_refresh_family(db, raw)
        if row is not None and row.user_id == current.user.id:
            revoke_family(db, row.family_id)
    audit.record(db, "auth.logout", entity_type="user", entity_id=current.user.id)
    db.commit()
    response.delete_cookie(REFRESH_COOKIE, path="/")


@router.get("/me", response_model=UserOut)
def me(current: CurrentUser = Depends(get_current_user)):
    return user_out(current.user)
