import pytest

from app.models import Role
from app.security.rbac import ROLE_PERMISSIONS, Perm

from .conftest import auth_headers, make_user


@pytest.fixture
def as_role(client, world):
    def _h(role: Role):
        emp = world["emp_a"]["id"] if role == Role.EMPLOYER_HR else None
        return auth_headers(client, make_user(role, employer_id=emp))

    return _h


def test_unauthenticated_requests_are_rejected(client):
    for path in ("/employers", "/plans", "/members", "/enrollments", "/audit/events", "/users"):
        assert client.get(path).status_code == 401


def test_permission_matrix_is_least_privilege():
    assert ROLE_PERMISSIONS[Role.ADMIN] == frozenset(Perm)
    assert Perm.PHI_REVEAL not in ROLE_PERMISSIONS[Role.AUDITOR]
    assert Perm.PHI_REVEAL not in ROLE_PERMISSIONS[Role.EMPLOYER_HR]
    assert Perm.AUDIT_READ not in ROLE_PERMISSIONS[Role.ENROLLMENT_SPECIALIST]
    assert not {p for p in ROLE_PERMISSIONS[Role.AUDITOR] if p.value.endswith(":write")}


@pytest.mark.parametrize(
    "role, method, path_key, expected",
    [
        (Role.AUDITOR, "post", "members", 403),
        (Role.AUDITOR, "get", "audit", 200),
        (Role.AUDITOR, "get", "phi", 403),
        (Role.ENROLLMENT_SPECIALIST, "get", "phi", 200),
        (Role.ENROLLMENT_SPECIALIST, "get", "audit", 403),
        (Role.ENROLLMENT_SPECIALIST, "post", "employers", 403),
        (Role.ENROLLMENT_SPECIALIST, "post", "plans", 403),
        (Role.EMPLOYER_HR, "get", "phi", 403),
        (Role.EMPLOYER_HR, "get", "users", 403),
        (Role.ADMIN, "get", "users", 200),
    ],
)
def test_role_matrix(client, world, as_role, role, method, path_key, expected):
    sub = world["sub"]["id"]
    paths = {
        "members": "/members",
        "audit": "/audit/events",
        "phi": f"/members/{sub}/phi?reason=check",
        "employers": "/employers",
        "plans": "/plans",
        "users": "/users",
    }
    bodies = {
        "members": {
            "employer_id": world["emp_a"]["id"],
            "first_name": "A",
            "last_name": "B",
            "ssn": "111-22-3333",
            "date_of_birth": "1990-01-01",
        },
        "employers": {"name": "X", "group_number": "GRP-X", "ein": "33-3333333", "state": "WA"},
        "plans": {},
    }
    h = as_role(role)
    if method == "get":
        r = client.get(paths[path_key], headers=h)
    else:
        r = client.post(paths[path_key], json=bodies.get(path_key, {}), headers=h)
    assert r.status_code == expected, r.text


def test_employer_hr_sees_only_their_employer(client, world, as_role):
    h = as_role(Role.EMPLOYER_HR)
    members = client.get("/members", headers=h).json()
    assert members["total"] == 3
    assert {m["employer_id"] for m in members["items"]} == {world["emp_a"]["id"]}
    assert client.get("/employers", headers=h).json()["total"] == 1
    assert client.get("/plans", headers=h).json()["total"] == 2
    # other employer's records look nonexistent (404, not 403)
    assert client.get(f"/members/{world['other']['id']}", headers=h).status_code == 404
    assert client.get(f"/employers/{world['emp_b']['id']}", headers=h).status_code == 404
    assert client.get(f"/plans/{world['med_b']['id']}", headers=h).status_code == 404
    # filtering by the other employer id doesn't escape the scope
    assert (
        client.get("/members", params={"employer_id": world["emp_b"]["id"]}, headers=h).json()[
            "total"
        ]
        == 0
    )


def test_employer_hr_cannot_write_into_another_employer(client, world, as_role):
    h = as_role(Role.EMPLOYER_HR)
    r = client.post(
        "/members",
        headers=h,
        json={
            "employer_id": world["emp_b"]["id"],
            "first_name": "A",
            "last_name": "B",
            "ssn": "111-22-3333",
            "date_of_birth": "1990-01-01",
        },
    )
    assert r.status_code == 404
    r = client.post(
        "/enrollments",
        headers=h,
        json={
            "member_id": world["other"]["id"],
            "plan_id": world["med_b"]["id"],
            "coverage_tier": "employee_only",
            "effective_date": "2026-01-01",
        },
    )
    assert r.status_code == 404


def test_employer_hr_ssn_search_is_scoped(client, world, as_role):
    h = as_role(Role.EMPLOYER_HR)
    assert client.post("/members/search", json={"ssn": "321-54-9876"}, headers=h).json() == []
    assert len(client.post("/members/search", json={"ssn": "123456789"}, headers=h).json()) == 1


def test_admin_creates_scoped_user_and_constraint_is_enforced(client, admin, world):
    ok = client.post(
        "/users",
        headers=admin,
        json={
            "email": "hr2@test.example",
            "full_name": "HR Two",
            "password": "long-enough-pass",
            "role": "employer_hr",
            "employer_id": world["emp_b"]["id"],
        },
    )
    assert ok.status_code == 201
    bad = client.post(
        "/users",
        headers=admin,
        json={
            "email": "hr3@test.example",
            "full_name": "HR Three",
            "password": "long-enough-pass",
            "role": "employer_hr",
        },
    )
    assert bad.status_code == 422
    dup = client.post(
        "/users",
        headers=admin,
        json={
            "email": "HR2@test.example",
            "full_name": "Dup",
            "password": "long-enough-pass",
            "role": "auditor",
        },
    )
    assert dup.status_code == 409
