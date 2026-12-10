def test_employer_crud_and_validation(client, admin, world):
    r = client.get("/employers", params={"q": "acme"}, headers=admin).json()
    assert r["total"] == 1
    acme = r["items"][0]
    assert acme["member_count"] == 3 and acme["plan_count"] == 2
    bad = {"name": "X", "group_number": "lower case", "ein": "123", "state": "Washington"}
    assert client.post("/employers", json=bad, headers=admin).status_code == 422
    dup = {"name": "Dup", "group_number": "GRP-NEW", "ein": "11-1111111", "state": "WA"}
    assert client.post("/employers", json=dup, headers=admin).status_code == 409
    upd = client.patch(f"/employers/{acme['id']}", json={"is_active": False}, headers=admin)
    assert upd.json()["is_active"] is False


def test_plan_validation(client, admin, world):
    base = {
        "employer_id": world["emp_a"]["id"],
        "name": "New",
        "plan_type": "vision",
        "carrier": "C",
        "plan_year_start": "2026-01-01",
        "plan_year_end": "2026-12-31",
        "rates": {"employee_only": "9.50"},
        "employer_contribution_pct": "100",
    }
    assert client.post("/plans", json=base, headers=admin).status_code == 201
    assert client.post("/plans", json=base, headers=admin).status_code == 409  # same name/year
    for patch in (
        {"plan_year_end": "2025-01-01"},
        {"rates": {"family": "10"}},
        {"rates": {"employee_only": "-1"}},
        {"rates": {"employee_only": "1.001"}},
        {"employer_contribution_pct": "101"},
    ):
        assert (
            client.post("/plans", json=base | patch | {"name": "Other"}, headers=admin).status_code
            == 422
        )
    listed = client.get(
        "/plans", params={"employer_id": world["emp_a"]["id"], "plan_type": "vision"}, headers=admin
    ).json()
    assert listed["total"] == 1 and listed["items"][0]["rates"] == {"employee_only": "9.50"}


def test_pagination(client, admin, world):
    page = client.get("/members", params={"limit": 2, "offset": 2}, headers=admin).json()
    assert page["total"] == 4 and len(page["items"]) == 2
    assert client.get("/members", params={"limit": 500}, headers=admin).status_code == 422


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "postgres": "ok", "redis": "ok", "object_storage": "ok"}
