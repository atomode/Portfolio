from __future__ import annotations

import hashlib
import re
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import audit, storage
from app.config import get_settings
from app.db import get_db
from app.deps import CurrentUser, require
from app.models import Employer, Member, MemberDocument, Relationship
from app.routers._common import Paging, commit_or_409, flush_or_409, get_or_404, snapshot
from app.schemas import (
    DocumentOut,
    MemberCreate,
    MemberOut,
    MemberPHI,
    MemberSearch,
    MemberUpdate,
    Page,
)
from app.security.crypto import blind_index, normalize_ssn
from app.security.rbac import Perm

router = APIRouter(prefix="/members", tags=["members"])

SSN_INDEX = "member.ssn"
FIELDS = ["first_name", "last_name", "email", "phone", "address"]
ALLOWED_TYPES = {"application/pdf", "image/png", "image/jpeg"}
# File signatures: don't trust the client's Content-Type alone.
MAGIC = {"application/pdf": b"%PDF", "image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8\xff"}
DOC_TYPES = {
    "enrollment_form",
    "qualifying_life_event",
    "dependent_verification",
    "id_card",
    "other",
}


def to_out(m: Member) -> MemberOut:
    return MemberOut(
        id=m.id,
        employer_id=m.employer_id,
        subscriber_id=m.subscriber_id,
        relationship_to_subscriber=m.relationship_to_subscriber,
        employee_number=m.employee_number,
        first_name=m.first_name,
        last_name=m.last_name,
        hire_date=m.hire_date,
        ssn_masked=f"***-**-{m.ssn_last4}",
        created_at=m.created_at,
    )


def load_member(db: Session, member_id: uuid.UUID, current: CurrentUser) -> Member:
    m = get_or_404(db, Member, member_id)
    current.check_employer(m.employer_id)
    return m


@router.get("", response_model=Page[MemberOut])
def list_members(
    employer_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=100, description="Name or employee number"),
    subscribers_only: bool = False,
    paging: Paging = Depends(),
    current: CurrentUser = Depends(require(Perm.MEMBERS_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(Member)
    if current.employer_scope:
        stmt = stmt.where(Member.employer_id == current.employer_scope)
    if employer_id:
        stmt = stmt.where(Member.employer_id == employer_id)
    if subscribers_only:
        stmt = stmt.where(Member.subscriber_id.is_(None))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                Member.first_name.ilike(like),
                Member.last_name.ilike(like),
                (Member.first_name + " " + Member.last_name).ilike(like),
                Member.employee_number.ilike(like),
            )
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(Member.last_name, Member.first_name, Member.id)
        .limit(paging.limit)
        .offset(paging.offset)
    ).scalars()
    return Page(
        items=[to_out(m) for m in rows], total=total, limit=paging.limit, offset=paging.offset
    )


@router.post("", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def create_member(
    body: MemberCreate,
    current: CurrentUser = Depends(require(Perm.MEMBERS_WRITE)),
    db: Session = Depends(get_db),
):
    current.check_employer(body.employer_id)
    get_or_404(db, Employer, body.employer_id)
    if body.subscriber_id:
        sub = load_member(db, body.subscriber_id, current)
        if (
            sub.employer_id != body.employer_id
            or sub.relationship_to_subscriber != Relationship.SELF
        ):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "subscriber_id must reference an employee of the same employer",
            )
    member = Member(
        employer_id=body.employer_id,
        subscriber_id=body.subscriber_id,
        relationship_to_subscriber=body.relationship_to_subscriber,
        employee_number=body.employee_number,
        first_name=body.first_name,
        last_name=body.last_name,
        hire_date=body.hire_date,
        ssn=body.ssn,
        date_of_birth=body.date_of_birth.isoformat(),
        email=str(body.email) if body.email else None,
        phone=body.phone,
        address=body.address,
        ssn_last4=body.ssn[-4:],
        ssn_blind_index=blind_index(body.ssn, SSN_INDEX),
    )
    db.add(member)
    flush_or_409(db, "A member with this SSN or employee number already exists at this employer")
    audit.record(
        db,
        "member.create",
        entity_type="member",
        entity_id=member.id,
        details={
            "employer_id": str(member.employer_id),
            "relationship": member.relationship_to_subscriber.value,
            "phi_fields_set": [
                f
                for f in ("ssn", "date_of_birth", "email", "phone", "address")
                if getattr(member, f)
            ],
        },
    )
    commit_or_409(db, "A member with this SSN or employee number already exists at this employer")
    return to_out(member)


@router.post("/search", response_model=list[MemberOut])
def search_by_ssn(
    body: MemberSearch,
    current: CurrentUser = Depends(require(Perm.MEMBERS_READ)),
    db: Session = Depends(get_db),
):
    """Exact SSN match through the blind index; the SSN is never decrypted to search."""
    try:
        digits = normalize_ssn(body.ssn)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    stmt = select(Member).where(Member.ssn_blind_index == blind_index(digits, SSN_INDEX))
    if current.employer_scope:
        stmt = stmt.where(Member.employer_id == current.employer_scope)
    rows = db.execute(stmt).scalars().all()
    audit.record(
        db,
        "member.search_ssn",
        entity_type="member",
        details={"ssn_last4": digits[-4:], "matches": len(rows)},
    )
    db.commit()
    return [to_out(m) for m in rows]


@router.get("/{member_id}", response_model=MemberOut)
def get_member(
    member_id: uuid.UUID,
    current: CurrentUser = Depends(require(Perm.MEMBERS_READ)),
    db: Session = Depends(get_db),
):
    return to_out(load_member(db, member_id, current))


@router.get("/{member_id}/dependents", response_model=list[MemberOut])
def list_dependents(
    member_id: uuid.UUID,
    current: CurrentUser = Depends(require(Perm.MEMBERS_READ)),
    db: Session = Depends(get_db),
):
    load_member(db, member_id, current)
    rows = db.execute(
        select(Member).where(Member.subscriber_id == member_id).order_by(Member.first_name)
    ).scalars()
    return [to_out(m) for m in rows]


@router.get("/{member_id}/phi", response_model=MemberPHI)
def reveal_phi(
    member_id: uuid.UUID,
    reason: str = Query(
        ...,
        min_length=3,
        max_length=200,
        description="Why the unmasked data is needed (recorded in the audit log)",
    ),
    current: CurrentUser = Depends(require(Perm.PHI_REVEAL)),
    db: Session = Depends(get_db),
):
    m = load_member(db, member_id, current)
    audit.record(
        db,
        "member.phi_view",
        entity_type="member",
        entity_id=m.id,
        details={"reason": reason, "fields": ["ssn", "date_of_birth", "email", "phone", "address"]},
    )
    db.commit()
    return MemberPHI(
        id=m.id,
        ssn=f"{m.ssn[:3]}-{m.ssn[3:5]}-{m.ssn[5:]}",
        date_of_birth=date.fromisoformat(m.date_of_birth),
        email=m.email,
        phone=m.phone,
        address=m.address,
    )


@router.patch("/{member_id}", response_model=MemberOut)
def update_member(
    member_id: uuid.UUID,
    body: MemberUpdate,
    current: CurrentUser = Depends(require(Perm.MEMBERS_WRITE)),
    db: Session = Depends(get_db),
):
    m = load_member(db, member_id, current)
    before = snapshot(m, FIELDS)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(m, k, str(v) if k == "email" and v is not None else v)
    changes = audit.diff(before, snapshot(m, FIELDS))
    if changes:
        audit.record(
            db, "member.update", entity_type="member", entity_id=m.id, details={"changes": changes}
        )
    db.commit()
    return to_out(m)


# --- documents (MinIO) ------------------------------------------------------------------------
@router.get("/{member_id}/documents", response_model=list[DocumentOut])
def list_documents(
    member_id: uuid.UUID,
    current: CurrentUser = Depends(require(Perm.MEMBERS_READ)),
    db: Session = Depends(get_db),
):
    load_member(db, member_id, current)
    return (
        db.execute(
            select(MemberDocument)
            .where(MemberDocument.member_id == member_id)
            .order_by(MemberDocument.uploaded_at.desc())
        )
        .scalars()
        .all()
    )


@router.post(
    "/{member_id}/documents", response_model=DocumentOut, status_code=status.HTTP_201_CREATED
)
async def upload_document(
    member_id: uuid.UUID,
    file: UploadFile = File(...),
    document_type: str = Form("other"),
    current: CurrentUser = Depends(require(Perm.DOCUMENTS_WRITE)),
    db: Session = Depends(get_db),
):
    member = load_member(db, member_id, current)
    if document_type not in DOC_TYPES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"document_type must be one of {sorted(DOC_TYPES)}",
        )
    limit = get_settings().max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File too large")
    ctype = file.content_type or ""
    if ctype not in ALLOWED_TYPES or not data.startswith(MAGIC[ctype]):
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only PDF, PNG and JPEG files are accepted"
        )
    doc_id = uuid.uuid4()
    # Object keys contain only ids: no names or SSNs leak into bucket listings.
    key = f"employers/{member.employer_id}/members/{member.id}/{doc_id}"
    storage.put_object(key, data, ctype)
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", file.filename or "upload")[:255]
    doc = MemberDocument(
        id=doc_id,
        member_id=member.id,
        document_type=document_type,
        filename=safe_name,
        content_type=ctype,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        object_key=key,
        uploaded_by=current.user.id,
    )
    db.add(doc)
    db.flush()
    audit.record(
        db,
        "document.upload",
        entity_type="member",
        entity_id=member.id,
        details={
            "document_id": str(doc.id),
            "document_type": document_type,
            "size_bytes": len(data),
            "sha256": doc.sha256,
        },
    )
    db.commit()
    return doc


@router.get("/{member_id}/documents/{document_id}/download")
def download_document(
    member_id: uuid.UUID,
    document_id: uuid.UUID,
    current: CurrentUser = Depends(require(Perm.DOCUMENTS_READ)),
    db: Session = Depends(get_db),
):
    """Streamed through the API (not a presigned URL) so every access is authorized and audited."""
    load_member(db, member_id, current)
    doc = get_or_404(db, MemberDocument, document_id)
    if doc.member_id != member_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    audit.record(
        db,
        "document.download",
        entity_type="member",
        entity_id=member_id,
        details={"document_id": str(doc.id)},
    )
    db.commit()
    obj = storage.get_object(doc.object_key)

    def stream():
        try:
            yield from obj.stream(64 * 1024)
        finally:
            obj.close()
            obj.release_conn()

    return StreamingResponse(
        stream(),
        media_type=doc.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{doc.filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
