from app.models import AuditEvent

from .conftest import create_member


def test_create_and_list_members_masked(client, admin, world):
    r = client.get("/members", params={"employer_id": world["emp_a"]["id"]}, headers=admin)
    body = r.json()
    assert body["total"] == 3
    assert all(m["ssn_masked"].startswith("***-**-") for m in body["items"])
    assert client.get("/members", params={"q": "Pat Lee"}, headers=admin).json()["total"] == 1
    assert (
        client.get(
            "/members",
            params={"subscribers_only": True, "employer_id": world["emp_a"]["id"]},
            headers=admin,
        ).json()["total"]
        == 1
    )


def test_dependents_listing(client, admin, world):
    deps = client.get(f"/members/{world['sub']['id']}/dependents", headers=admin).json()
    assert {d["relationship_to_subscriber"] for d in deps} == {"spouse", "child"}


def test_phi_reveal_requires_reason_and_is_audited(client, admin, world, db):
    mid = world["sub"]["id"]
    assert client.get(f"/members/{mid}/phi", headers=admin).status_code == 422
    r = client.get(
        f"/members/{mid}/phi", params={"reason": "member called re: ID card"}, headers=admin
    )
    assert r.status_code == 200
    assert r.json()["ssn"] == "123-45-6789"
    assert r.headers["cache-control"] == "no-store"
    ev = (
        db.query(AuditEvent)
        .filter_by(action="member.phi_view", entity_id=mid)
        .order_by(AuditEvent.id.desc())
        .first()
    )
    assert ev.details["reason"] == "member called re: ID card"
    assert ev.actor_role == "admin" and ev.request_id and ev.ip_address


def test_ssn_search_uses_blind_index_and_audits_only_last4(client, admin, world, db):
    r = client.post("/members/search", json={"ssn": "123 45 6789"}, headers=admin)
    assert [m["id"] for m in r.json()] == [world["sub"]["id"]]
    ev = (
        db.query(AuditEvent)
        .filter_by(action="member.search_ssn")
        .order_by(AuditEvent.id.desc())
        .first()
    )
    assert ev.details == {"ssn_last4": "6789", "matches": 1}


def test_duplicate_ssn_at_same_employer_conflicts(client, admin, world):
    create_member(
        client,
        admin,
        world["emp_a"]["id"],
        ssn="123-45-6789",
        first="Dup",
        last="Licate",
        expect=409,
    )
    # same person can exist at a different employer (e.g. two jobs)
    create_member(client, admin, world["emp_b"]["id"], ssn="123-45-6789", first="Pat", last="Lee")


def test_member_validation(client, admin, world):
    emp = world["emp_a"]["id"]
    for ssn in ("000-12-3456", "666-12-3456", "912-34-5678", "123-00-4567", "12345"):
        create_member(client, admin, emp, ssn=ssn, first="Bad", last="Ssn", expect=422)
    # dependent without subscriber
    create_member(
        client,
        admin,
        emp,
        ssn="222-33-4444",
        first="No",
        last="Sub",
        relationship="child",
        expect=422,
    )
    # subscriber at a different employer
    create_member(
        client,
        admin,
        emp,
        ssn="222-33-4445",
        first="Wrong",
        last="Emp",
        relationship="child",
        subscriber_id=world["other"]["id"],
        expect=422,
    )
    # dependent of a dependent
    create_member(
        client,
        admin,
        emp,
        ssn="222-33-4446",
        first="Grand",
        last="Kid",
        relationship="child",
        subscriber_id=world["child"]["id"],
        expect=422,
    )
    # future DOB
    create_member(
        client,
        admin,
        emp,
        ssn="222-33-4447",
        first="Future",
        last="Kid",
        dob="2999-01-01",
        expect=422,
    )


def test_update_audits_field_names_not_phi_values(client, admin, world, db):
    mid = world["sub"]["id"]
    r = client.patch(
        f"/members/{mid}", headers=admin, json={"phone": "(555) 019-9999", "last_name": "Lee-Park"}
    )
    assert r.status_code == 200 and r.json()["last_name"] == "Lee-Park"
    ev = db.query(AuditEvent).filter_by(action="member.update", entity_id=mid).one()
    assert ev.details["changes"]["phone"] == "[REDACTED]"
    assert ev.details["changes"]["last_name"] == {"from": "Lee", "to": "Lee-Park"}
    assert "019-9999" not in str(ev.details)


def test_no_phi_anywhere_in_audit_log(client, admin, world, db):
    client.get(f"/members/{world['sub']['id']}/phi", params={"reason": "x-check"}, headers=admin)
    blob = " ".join(str(e.details) for e in db.query(AuditEvent).all())
    for secret in ("123456789", "123-45-6789", "1985-03-14", "Synthetic Way", "pat.lee@"):
        assert secret not in blob
