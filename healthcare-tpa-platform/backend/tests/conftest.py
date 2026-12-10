"""Integration test harness: real Postgres, Redis and MinIO (no mocks).

Defaults point at the services from docker-compose. A dedicated test database, Redis DB index
and bucket are used so tests never touch dev data.
"""

from __future__ import annotations

import base64
import os
import uuid
from datetime import date

import pytest

os.environ.setdefault("TPA_DATABASE_URL", "postgresql+psycopg://tpa:tpa@localhost:5432/tpa_test")
os.environ.setdefault("TPA_REDIS_URL", "redis://localhost:6379/15")
os.environ.setdefault("TPA_S3_BUCKET", "member-documents-test")
os.environ["TPA_JWT_SECRET"] = "test-secret-" + "x" * 40
os.environ["TPA_ENCRYPTION_KEYS"] = "test1:" + base64.urlsafe_b64encode(b"k" * 32).decode()
os.environ["TPA_BLIND_INDEX_KEY"] = base64.urlsafe_b64encode(b"b" * 32).decode()

import psycopg  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import get_engine, get_sessionmaker  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.redis_client import get_redis  # noqa: E402
from app.security.passwords import hash_password  # noqa: E402

PASSWORD = "Correct-Horse-Battery-9"
BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))


def _recreate_database() -> None:
    url = make_url(get_settings().database_url)
    admin = url.set(database="postgres").render_as_string(hide_password=False)
    admin = admin.replace("postgresql+psycopg", "postgresql")
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{url.database}"')


@pytest.fixture(scope="session", autouse=True)
def database():
    _recreate_database()
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "migrations"))
    command.upgrade(cfg, "head")
    yield
    get_engine().dispose()


@pytest.fixture(autouse=True)
def clean_state(database):
    """Each test starts empty, except audit_events, which the database refuses to truncate.
    Audit assertions therefore filter by entity id or by the test's own events."""
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "TRUNCATE member_documents, enrollments, refresh_tokens, users, members, plans, "
                "employers CASCADE"
            )
        )
    get_redis().flushdb()
    yield


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    s = get_sessionmaker()()
    yield s
    s.close()


# --- factories -------------------------------------------------------------------------------
def make_user(role: Role, employer_id: uuid.UUID | None = None, email: str | None = None) -> User:
    with get_sessionmaker()() as s:
        u = User(
            email=email or f"{role.value}-{uuid.uuid4().hex[:6]}@test.example",
            full_name=f"Test {role.value}",
            password_hash=hash_password(PASSWORD),
            role=role,
            employer_id=employer_id,
        )
        s.add(u)
        s.commit()
        return u


def login(client: TestClient, email: str, password: str = PASSWORD) -> dict:
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def auth_headers(client: TestClient, user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {login(client, user.email)['access_token']}"}


@pytest.fixture
def admin(client):
    return auth_headers(client, make_user(Role.ADMIN))


@pytest.fixture
def world(client, admin):
    """Two employers, each with medical + dental plans; one subscriber w/ spouse + child at A."""

    def employer(name, grp, ein):
        r = client.post(
            "/employers",
            json={"name": name, "group_number": grp, "ein": ein, "state": "WA"},
            headers=admin,
        )
        assert r.status_code == 201, r.text
        return r.json()

    def plan(emp, name, ptype):
        r = client.post(
            "/plans",
            json={
                "employer_id": emp["id"],
                "name": name,
                "plan_type": ptype,
                "carrier": "Test Co",
                "plan_year_start": "2026-01-01",
                "plan_year_end": "2026-12-31",
                "rates": {
                    "employee_only": "500.00",
                    "employee_spouse": "1000.00",
                    "employee_children": "900.00",
                    "family": "1500.00",
                },
                "employer_contribution_pct": "80",
            },
            headers=admin,
        )
        assert r.status_code == 201, r.text
        return r.json()

    a = employer("Acme Freight", "GRP-A", "11-1111111")
    b = employer("Bravo Bakery", "GRP-B", "22-2222222")
    w = {
        "emp_a": a,
        "emp_b": b,
        "med_a": plan(a, "PPO", "medical"),
        "den_a": plan(a, "Dental", "dental"),
        "med_b": plan(b, "PPO", "medical"),
    }
    w["sub"] = create_member(client, admin, a["id"], ssn="123-45-6789", first="Pat", last="Lee")
    w["spouse"] = create_member(
        client,
        admin,
        a["id"],
        ssn="123-45-6790",
        first="Sky",
        last="Lee",
        subscriber_id=w["sub"]["id"],
        relationship="spouse",
    )
    w["child"] = create_member(
        client,
        admin,
        a["id"],
        ssn="123-45-6791",
        first="Kit",
        last="Lee",
        subscriber_id=w["sub"]["id"],
        relationship="child",
        dob="2015-06-01",
    )
    w["other"] = create_member(client, admin, b["id"], ssn="321-54-9876", first="Lou", last="Ng")
    return w


def create_member(
    client,
    headers,
    employer_id,
    *,
    ssn,
    first,
    last,
    subscriber_id=None,
    relationship="self",
    dob="1985-03-14",
    expect=201,
):
    body = {
        "employer_id": employer_id,
        "first_name": first,
        "last_name": last,
        "ssn": ssn,
        "date_of_birth": dob,
        "relationship_to_subscriber": relationship,
        "subscriber_id": subscriber_id,
    }
    if relationship == "self":
        body |= {
            "email": f"{first}.{last}@example.com".lower(),
            "phone": "(555) 010-0000",
            "address": "1 Synthetic Way, Testville, WA 98000",
            "employee_number": f"E-{ssn[-4:]}",
        }
    r = client.post("/members", json=body, headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def enroll(client, headers, member_id, plan_id, tier="employee_only", eff="2026-01-01", expect=201):
    r = client.post(
        "/enrollments",
        json={
            "member_id": member_id,
            "plan_id": plan_id,
            "coverage_tier": tier,
            "effective_date": eff,
        },
        headers=headers,
    )
    assert r.status_code == expect, r.text
    return r.json()


TODAY = date.today()
