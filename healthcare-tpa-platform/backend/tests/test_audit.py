import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import audit
from app.db import get_engine, get_sessionmaker
from app.models import AuditEvent, Role

from .conftest import auth_headers, make_user


def test_database_rejects_update_delete_truncate(client, admin, world):
    for stmt in (
        "UPDATE audit_events SET action = 'x'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events",
    ):
        with pytest.raises(DBAPIError, match="append-only"):
            with get_engine().begin() as conn:
                conn.execute(text(stmt))


def test_every_write_produces_an_event_with_actor_and_request_id(client, admin, world, db):
    r = client.patch(
        f"/employers/{world['emp_a']['id']}",
        headers=admin | {"X-Request-ID": "req-42"},
        json={"industry": "Logistics"},
    )
    assert r.headers["x-request-id"] == "req-42"
    ev = db.query(AuditEvent).filter_by(request_id="req-42").one()
    assert ev.action == "employer.update"
    assert ev.details["changes"] == {"industry": {"from": None, "to": "Logistics"}}
    assert ev.actor_email.endswith("@test.example")


def test_no_op_update_writes_nothing(client, admin, world, db):
    before = db.query(AuditEvent).count()
    client.patch(f"/employers/{world['emp_a']['id']}", headers=admin, json={"state": "WA"})
    assert db.query(AuditEvent).count() == before


def test_failed_change_rolls_back_with_its_audit_event(client, admin, world, db):
    before = db.query(AuditEvent).filter_by(action="employer.create").count()
    r = client.post(
        "/employers",
        headers=admin,
        json={"name": "Dup", "group_number": "GRP-A", "ein": "99-9999999", "state": "WA"},
    )
    assert r.status_code == 409
    assert db.query(AuditEvent).filter_by(action="employer.create").count() == before


def test_hash_chain_verifies_and_detects_tampering(client, admin, world):
    auditor = auth_headers(client, make_user(Role.AUDITOR))
    ok = client.get("/audit/verify", headers=auditor).json()
    assert ok["valid"] and ok["checked"] > 5

    # Simulate a privileged attacker: bypass the trigger and alter a row, inside a transaction
    # we roll back afterwards so the shared test database stays intact.
    with get_sessionmaker()() as s:
        target_id = s.query(AuditEvent.id).filter_by(action="employer.create").first()[0]
        s.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_events_no_update_delete"))
        s.execute(
            text("UPDATE audit_events SET details = '{}'::jsonb WHERE id = :id"), {"id": target_id}
        )
        s.expire_all()
        result = audit.verify_chain(s)
        s.rollback()
    assert result["valid"] is False and result["first_invalid_id"] == target_id
    assert client.get("/audit/verify", headers=auditor).json()["valid"]


def test_audit_log_filters(client, admin, world):
    auditor = auth_headers(client, make_user(Role.AUDITOR))
    r = client.get(
        "/audit/events",
        params={"action": "member.", "entity_id": world["sub"]["id"]},
        headers=auditor,
    ).json()
    assert r["total"] == 1 and r["items"][0]["action"] == "member.create"
    logins = client.get("/audit/events", params={"action": "auth.login"}, headers=auditor).json()
    assert logins["total"] >= 2
