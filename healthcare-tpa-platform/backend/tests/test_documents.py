import hashlib

from app import storage
from app.config import get_settings
from app.models import AuditEvent, MemberDocument, Role

from .conftest import auth_headers, make_user

PDF = b"%PDF-1.4\n% synthetic enrollment form\n" + b"0" * 2048


def upload(
    client,
    headers,
    member_id,
    data=PDF,
    ctype="application/pdf",
    name="form.pdf",
    doc_type="enrollment_form",
):
    return client.post(
        f"/members/{member_id}/documents",
        headers=headers,
        files={"file": (name, data, ctype)},
        data={"document_type": doc_type},
    )


def test_upload_list_download_roundtrip_through_minio(client, admin, world, db):
    mid = world["sub"]["id"]
    r = upload(client, admin, mid)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["sha256"] == hashlib.sha256(PDF).hexdigest() and doc["size_bytes"] == len(PDF)

    row = db.get(MemberDocument, doc["id"])
    stat = storage.get_storage().stat_object(get_settings().s3_bucket, row.object_key)
    assert stat.size == len(PDF)
    # object keys are ids only: no names/SSNs in bucket listings
    assert "Lee" not in row.object_key and "6789" not in row.object_key

    listed = client.get(f"/members/{mid}/documents", headers=admin).json()
    assert [d["id"] for d in listed] == [doc["id"]]
    dl = client.get(f"/members/{mid}/documents/{doc['id']}/download", headers=admin)
    assert dl.status_code == 200 and dl.content == PDF
    assert dl.headers["cache-control"] == "no-store"
    actions = {e.action for e in db.query(AuditEvent).filter_by(entity_id=mid)}
    assert {"document.upload", "document.download"} <= actions


def test_rejects_spoofed_type_and_oversize(client, admin, world):
    mid = world["sub"]["id"]
    assert upload(client, admin, mid, data=b"MZ\x90\x00 not a pdf").status_code == 415
    assert (
        upload(client, admin, mid, data=b"plain", ctype="text/plain", name="x.txt").status_code
        == 415
    )
    big = b"%PDF" + b"0" * get_settings().max_upload_bytes
    assert upload(client, admin, mid, data=big).status_code == 413
    assert upload(client, admin, mid, doc_type="selfie").status_code == 422


def test_filename_is_sanitized(client, admin, world):
    r = upload(client, admin, world["sub"]["id"], name='../../etc/"pass"wd.pdf')
    assert "/" not in r.json()["filename"] and '"' not in r.json()["filename"]


def test_document_permissions_and_scope(client, admin, world):
    doc = upload(client, admin, world["other"]["id"]).json()
    auditor = auth_headers(client, make_user(Role.AUDITOR))
    hr_a = auth_headers(client, make_user(Role.EMPLOYER_HR, employer_id=world["emp_a"]["id"]))
    url = f"/members/{world['other']['id']}/documents/{doc['id']}/download"
    assert client.get(url, headers=auditor).status_code == 403  # no documents:read
    assert upload(client, hr_a, world["other"]["id"]).status_code == 404  # other employer
    # document id must belong to the member in the path
    wrong = f"/members/{world['sub']['id']}/documents/{doc['id']}/download"
    assert client.get(wrong, headers=admin).status_code == 404
