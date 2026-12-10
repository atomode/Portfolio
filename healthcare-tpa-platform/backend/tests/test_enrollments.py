from .conftest import enroll


def test_subscriber_enrollment_prices_premium_split(client, admin, world):
    e = enroll(client, admin, world["sub"]["id"], world["med_a"]["id"], tier="family")
    assert e["status"] == "active"
    assert e["monthly_premium"] == "1500.00"
    assert e["employer_monthly"] == "1200.00"  # 80%
    assert e["employee_monthly"] == "300.00"
    assert e["member_name"] == "Pat Lee" and e["plan_type"] == "medical"


def test_overlapping_coverage_of_same_type_is_rejected(client, admin, world):
    enroll(client, admin, world["sub"]["id"], world["med_a"]["id"])
    r = enroll(
        client, admin, world["sub"]["id"], world["med_a"]["id"], eff="2026-06-01", expect=409
    )
    assert "overlapping" in r["detail"]
    # a different plan type is fine
    enroll(client, admin, world["sub"]["id"], world["den_a"]["id"])


def test_plan_rules(client, admin, world):
    sub = world["sub"]["id"]
    enroll(client, admin, sub, world["med_b"]["id"], expect=422)  # other employer's plan
    enroll(client, admin, sub, world["med_a"]["id"], eff="2027-01-01", expect=422)  # outside year
    enroll(client, admin, sub, world["med_a"]["id"], eff="2025-12-31", expect=422)


def test_dependent_rules(client, admin, world):
    sub, spouse, child = world["sub"]["id"], world["spouse"]["id"], world["child"]["id"]
    med = world["med_a"]["id"]
    # subscriber not enrolled yet
    assert (
        "Subscriber must be enrolled"
        in enroll(client, admin, spouse, med, tier="employee_spouse", expect=422)["detail"]
    )
    enroll(client, admin, sub, med, tier="employee_spouse")
    # tier mismatch
    enroll(client, admin, spouse, med, tier="family", expect=422)
    # child not covered by employee_spouse
    r = enroll(client, admin, child, med, tier="employee_spouse", expect=422)
    assert "does not cover a child" in r["detail"]
    dep = enroll(client, admin, spouse, med, tier="employee_spouse")
    assert dep["monthly_premium"] is None  # premium billed on the subscriber only


def test_termination_cascades_to_dependents(client, admin, world):
    med = world["med_a"]["id"]
    sub_e = enroll(client, admin, world["sub"]["id"], med, tier="family")
    sp_e = enroll(client, admin, world["spouse"]["id"], med, tier="family")
    ch_e = enroll(client, admin, world["child"]["id"], med, tier="family", eff="2026-03-01")
    r = client.post(
        f"/enrollments/{sub_e['id']}/terminate",
        headers=admin,
        json={"termination_date": "2026-02-28", "reason": "Employment ended"},
    )
    assert r.status_code == 200 and r.json()["status"] == "terminated"
    sp = client.get(f"/enrollments/{sp_e['id']}", headers=admin).json()
    ch = client.get(f"/enrollments/{ch_e['id']}", headers=admin).json()
    assert sp["status"] == ch["status"] == "terminated"
    assert sp["termination_date"] == "2026-02-28"
    assert ch["termination_date"] == "2026-03-01"  # never before its own effective date
    assert sp["termination_reason"].startswith("Subscriber coverage terminated")
    # cannot terminate twice; can re-enroll after the gap
    assert (
        client.post(
            f"/enrollments/{sub_e['id']}/terminate",
            headers=admin,
            json={"termination_date": "2026-03-31", "reason": "again"},
        ).status_code
        == 409
    )
    enroll(client, admin, world["sub"]["id"], med, eff="2026-04-01")


def test_termination_date_validation(client, admin, world):
    e = enroll(client, admin, world["sub"]["id"], world["med_a"]["id"], eff="2026-03-01")
    for d in ("2026-02-01", "2027-01-15"):
        assert (
            client.post(
                f"/enrollments/{e['id']}/terminate",
                headers=admin,
                json={"termination_date": d, "reason": "x"},
            ).status_code
            == 422
        )


def test_list_filters_and_dashboard(client, admin, world):
    enroll(client, admin, world["sub"]["id"], world["med_a"]["id"], tier="employee_spouse")
    enroll(client, admin, world["spouse"]["id"], world["med_a"]["id"], tier="employee_spouse")
    enroll(client, admin, world["other"]["id"], world["med_b"]["id"])
    assert (
        client.get(
            "/enrollments", params={"employer_id": world["emp_a"]["id"]}, headers=admin
        ).json()["total"]
        == 2
    )
    assert (
        client.get("/enrollments", params={"status": "terminated"}, headers=admin).json()["total"]
        == 0
    )
    d = client.get("/dashboard", headers=admin).json()
    assert d["active_enrollments"] == 3
    assert d["enrollments_by_plan_type"] == {"medical": 3}
    assert d["monthly_premium_total"] == "1500.00"  # 1000 (EE+spouse) + 500 (EE), dependents free
    assert d["members"] == 4 and d["subscribers"] == 2


def test_plan_rate_change_cannot_drop_tier_in_use(client, admin, world):
    enroll(client, admin, world["sub"]["id"], world["med_a"]["id"], tier="family")
    r = client.patch(
        f"/plans/{world['med_a']['id']}", headers=admin, json={"rates": {"employee_only": "510.00"}}
    )
    assert r.status_code == 409 and "family" in r.json()["detail"]
