"""Object storage for member documents (MinIO, or any S3-compatible store)."""

from __future__ import annotations

import io
from functools import lru_cache

from minio import Minio

from app.config import get_settings


@lru_cache
def get_storage() -> Minio:
    s = get_settings()
    return Minio(
        s.s3_endpoint, access_key=s.s3_access_key, secret_key=s.s3_secret_key, secure=s.s3_secure
    )


def ensure_bucket() -> None:
    client, bucket = get_storage(), get_settings().s3_bucket
    if not client.bucket_exists(bucket):
        client.make_bucket(bucket)


def put_object(key: str, data: bytes, content_type: str) -> None:
    get_storage().put_object(
        get_settings().s3_bucket, key, io.BytesIO(data), len(data), content_type=content_type
    )


def get_object(key: str):
    """Returns a urllib3 response; caller must close() and release_conn()."""
    return get_storage().get_object(get_settings().s3_bucket, key)
