"""Re-encrypt every PHI column with the active (first) key in TPA_ENCRYPTION_KEYS.

Rotation procedure:
  1. Prepend a new key:  TPA_ENCRYPTION_KEYS=k2:<new>,k1:<old>   and restart the API.
     New writes use k2; existing k1 values still decrypt.
  2. Run:  python scripts/rotate_encryption_key.py
  3. Once it reports 0 rows on old keys, remove k1 from the variable.
"""

from sqlalchemy import select, text
from sqlalchemy.orm.attributes import flag_modified

from app import audit
from app.db import get_sessionmaker
from app.models import Member
from app.security.crypto import get_keyring

PHI_COLUMNS = ("ssn", "date_of_birth", "email", "phone", "address")


def main(batch_size: int = 500) -> None:
    keyring = get_keyring()
    active = keyring.active_key_id
    rotated = 0
    with get_sessionmaker()() as db:
        stale_ids = (
            db.execute(
                text("SELECT id FROM members WHERE split_part(ssn, ':', 2) <> :k"), {"k": active}
            )
            .scalars()
            .all()
        )
        for start in range(0, len(stale_ids), batch_size):
            chunk = stale_ids[start : start + batch_size]
            for m in db.execute(select(Member).where(Member.id.in_(chunk))).scalars():
                for col in PHI_COLUMNS:
                    # Plaintext is unchanged, so mark the column dirty explicitly; the UPDATE
                    # re-runs EncryptedString.process_bind_param, which uses the active key.
                    flag_modified(m, col)
                rotated += 1
            db.flush()
        audit.record(
            db,
            "system.key_rotation",
            details={"active_key": active, "rows": rotated},
            actor_email="system:key-rotation",
            actor_role="system",
        )
        db.commit()
        remaining = db.execute(
            text("SELECT count(*) FROM members WHERE split_part(ssn, ':', 2) <> :k"), {"k": active}
        ).scalar_one()
    print(
        f"Re-encrypted {rotated} members with key {active!r}; {remaining} rows remain on old keys."
    )


if __name__ == "__main__":
    main()
