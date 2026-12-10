import base64

import pytest
from sqlalchemy import text

from app.security.crypto import DecryptionError, Keyring, blind_index, normalize_ssn

from .conftest import create_member

K_OLD = base64.urlsafe_b64encode(b"o" * 32).decode()
K_NEW = base64.urlsafe_b64encode(b"n" * 32).decode()


def test_roundtrip_and_random_nonce():
    kr = Keyring.parse(f"k1:{K_OLD}")
    a, b = kr.encrypt("123456789", "members.ssn"), kr.encrypt("123456789", "members.ssn")
    assert a != b  # fresh nonce every time: equal plaintexts are not linkable
    assert a.startswith("v1:k1:")
    assert "123456789" not in a
    assert kr.decrypt(a, "members.ssn") == kr.decrypt(b, "members.ssn") == "123456789"


def test_ciphertext_is_bound_to_its_column():
    kr = Keyring.parse(f"k1:{K_OLD}")
    ct = kr.encrypt("1990-01-01", "members.date_of_birth")
    with pytest.raises(DecryptionError):
        kr.decrypt(ct, "members.ssn")


def test_tampering_is_detected():
    kr = Keyring.parse(f"k1:{K_OLD}")
    ct = kr.encrypt("secret", "members.ssn")
    flipped = ct[:-2] + ("A" if ct[-2] != "A" else "B") + ct[-1]
    with pytest.raises(DecryptionError):
        kr.decrypt(flipped, "members.ssn")


def test_key_rotation_old_values_still_decrypt():
    old = Keyring.parse(f"k1:{K_OLD}")
    legacy = old.encrypt("123456789", "members.ssn")
    rotated = Keyring.parse(f"k2:{K_NEW},k1:{K_OLD}")
    assert rotated.decrypt(legacy, "members.ssn") == "123456789"
    assert rotated.key_id_of(rotated.encrypt("x", "c")) == "k2"
    with pytest.raises(DecryptionError):
        Keyring.parse(f"k2:{K_NEW}").decrypt(legacy, "members.ssn")  # retired key is gone


def test_rejects_short_keys():
    with pytest.raises(ValueError):
        Keyring.parse("k1:" + base64.urlsafe_b64encode(b"short").decode())


def test_blind_index_is_deterministic_and_purpose_scoped():
    assert blind_index("123456789", "member.ssn") == blind_index("123456789", "member.ssn")
    assert blind_index("123456789", "member.ssn") != blind_index("123456789", "other.purpose")
    assert normalize_ssn("123-45-6789") == "123456789"


def test_database_only_stores_ciphertext(client, admin, world, db):
    row = db.execute(
        text("SELECT ssn, date_of_birth, email, phone, address FROM members WHERE id = :id"),
        {"id": world["sub"]["id"]},
    ).one()
    for value in row:
        assert value.startswith("v1:test1:")
    raw = " ".join(row)
    for plaintext in (
        "123456789",
        "123-45-6789",
        "1985-03-14",
        "pat.lee@example.com",
        "Synthetic Way",
        "555",
    ):
        assert plaintext not in raw


def test_api_never_returns_full_ssn_by_default(client, admin, world):
    r = client.get(f"/members/{world['sub']['id']}", headers=admin)
    assert r.json()["ssn_masked"] == "***-**-6789"
    assert "123456789" not in r.text and "123-45-6789" not in r.text
    assert "date_of_birth" not in r.json()


def test_member_created_through_api_roundtrips(client, admin, world):
    m = create_member(
        client, admin, world["emp_b"]["id"], ssn="555-12-3456", first="Ana", last="Ruiz"
    )
    r = client.get(f"/members/{m['id']}/phi", params={"reason": "verify census"}, headers=admin)
    assert r.json()["ssn"] == "555-12-3456"
    assert r.json()["date_of_birth"] == "1985-03-14"


def test_key_rotation_script_reencrypts_existing_rows(client, admin, world, db, monkeypatch):
    import importlib.util
    import os

    from app.config import get_settings
    from app.security.crypto import get_keyring

    path = os.path.join(os.path.dirname(__file__), "..", "scripts", "rotate_encryption_key.py")
    spec = importlib.util.spec_from_file_location("rotate", path)
    rotate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rotate)

    old = os.environ["TPA_ENCRYPTION_KEYS"]
    monkeypatch.setenv("TPA_ENCRYPTION_KEYS", f"test2:{K_NEW},{old}")
    get_settings.cache_clear()
    get_keyring.cache_clear()
    try:
        rotate.main(batch_size=2)
        rows = db.execute(text("SELECT ssn, date_of_birth, email FROM members")).all()
        assert rows and all(v is None or v.startswith("v1:test2:") for r in rows for v in r)
        r = client.get(
            f"/members/{world['sub']['id']}/phi", params={"reason": "rotation check"}, headers=admin
        )
        assert r.json()["ssn"] == "123-45-6789"
    finally:
        monkeypatch.setenv("TPA_ENCRYPTION_KEYS", old)
        get_settings.cache_clear()
        get_keyring.cache_clear()
