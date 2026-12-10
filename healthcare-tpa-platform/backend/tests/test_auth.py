import time

import jwt

from app.config import get_settings
from app.models import Role

from .conftest import PASSWORD, login, make_user


def test_login_returns_tokens_and_httponly_cookie(client):
    u = make_user(Role.ADMIN)
    r = client.post("/auth/login", json={"email": u.email, "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and body["expires_in"] == 900
    cookie = r.headers["set-cookie"]
    assert "tpa_refresh=" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json()["email"] == u.email
    assert "users:manage" in me.json()["permissions"]


def test_wrong_password_and_unknown_email_look_identical(client):
    u = make_user(Role.ADMIN)
    a = client.post("/auth/login", json={"email": u.email, "password": "nope-nope-nope"})
    b = client.post("/auth/login", json={"email": "ghost@test.example", "password": "x"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_lockout_after_repeated_failures_uses_redis(client):
    u = make_user(Role.ADMIN)
    for _ in range(get_settings().login_max_attempts):
        assert (
            client.post("/auth/login", json={"email": u.email, "password": "bad"}).status_code
            == 401
        )
    r = client.post("/auth/login", json={"email": u.email, "password": PASSWORD})
    assert r.status_code == 429  # locked even with the right password
    assert int(r.headers["retry-after"]) > 0


def test_refresh_rotates_and_old_token_is_single_use(client):
    u = make_user(Role.ADMIN)
    first = login(client, u.email)
    r1 = client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert r1.status_code == 200
    second = r1.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert second["access_token"] != first["access_token"]
    # replaying the consumed token fails...
    assert (
        client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code
        == 401
    )


def test_reuse_revokes_the_whole_family(client, db):
    from app.models import AuditEvent

    u = make_user(Role.ADMIN)
    stolen = login(client, u.email)["refresh_token"]
    legit = client.post("/auth/refresh", json={"refresh_token": stolen}).json()["refresh_token"]
    # attacker replays the stolen (already used) token
    r = client.post("/auth/refresh", json={"refresh_token": stolen})
    assert r.status_code == 401 and "reuse" in r.json()["detail"]
    # ...and the legitimate successor is now dead too: the session must log in again
    assert client.post("/auth/refresh", json={"refresh_token": legit}).status_code == 401
    ev = (
        db.query(AuditEvent)
        .filter_by(action="auth.refresh_reuse_detected", entity_id=str(u.id))
        .first()
    )
    assert ev.details["action_taken"] == "family_revoked"


def test_other_login_sessions_survive_a_family_revocation(client):
    u = make_user(Role.ADMIN)
    laptop = login(client, u.email)["refresh_token"]
    phone = login(client, u.email)["refresh_token"]
    client.post("/auth/refresh", json={"refresh_token": laptop})
    client.post("/auth/refresh", json={"refresh_token": laptop})  # reuse -> laptop family revoked
    assert client.post("/auth/refresh", json={"refresh_token": phone}).status_code == 200


def test_refresh_via_cookie(client):
    u = make_user(Role.ADMIN)
    client.post("/auth/login", json={"email": u.email, "password": PASSWORD})
    assert "tpa_refresh" in client.cookies
    r = client.post("/auth/refresh")
    assert r.status_code == 200


def test_logout_revokes_access_token_and_refresh_family(client):
    u = make_user(Role.ADMIN)
    tokens = login(client, u.email)
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert (
        client.post(
            "/auth/logout", json={"refresh_token": tokens["refresh_token"]}, headers=h
        ).status_code
        == 204
    )
    assert client.get("/auth/me", headers=h).status_code == 401  # jti on Redis denylist
    assert (
        client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )


def test_expired_forged_and_alg_none_tokens_are_rejected(client):
    u = make_user(Role.ADMIN)
    s = get_settings()
    now = int(time.time())
    base = {
        "sub": str(u.id),
        "role": "admin",
        "iss": s.jwt_issuer,
        "jti": "j",
        "typ": "access",
        "iat": now - 1000,
    }
    expired = jwt.encode(base | {"exp": now - 10}, s.jwt_secret, algorithm="HS256")
    forged = jwt.encode(base | {"exp": now + 600}, "wrong-secret-" + "y" * 40, algorithm="HS256")
    none_alg = jwt.encode(base | {"exp": now + 600}, None, algorithm="none")
    for token in (expired, forged, none_alg, "garbage"):
        assert (
            client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
        )


def test_role_claim_in_token_is_not_trusted_for_authorization(client, world):
    """Permissions come from the user row, so a stale role claim can't escalate."""
    u = make_user(Role.AUDITOR)
    s = get_settings()
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": str(u.id),
            "role": "admin",
            "iss": s.jwt_issuer,
            "jti": "z",
            "typ": "access",
            "iat": now,
            "exp": now + 600,
        },
        s.jwt_secret,
        algorithm="HS256",
    )
    r = client.get("/users", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403


def test_deactivated_user_loses_access_and_refresh(client, admin):
    u = make_user(Role.ENROLLMENT_SPECIALIST)
    tokens = login(client, u.email)
    assert client.post(f"/users/{u.id}/deactivate", headers=admin).status_code == 200
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert client.get("/auth/me", headers=h).status_code == 401
    assert (
        client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )
    assert (
        client.post("/auth/login", json={"email": u.email, "password": PASSWORD}).status_code == 401
    )


def test_refresh_tokens_are_stored_hashed(client, db):
    from sqlalchemy import text

    u = make_user(Role.ADMIN)
    raw = login(client, u.email)["refresh_token"]
    stored = db.execute(text("SELECT token_hash FROM refresh_tokens")).scalars().all()
    assert raw not in stored and len(stored[0]) == 64
