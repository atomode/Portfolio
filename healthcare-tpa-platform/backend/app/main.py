from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import storage
from app.config import get_settings
from app.context import RequestContext, set_context
from app.db import get_engine
from app.redis_client import get_redis
from app.routers import audit_log, auth, dashboard, employers, enrollments, members, plans, users

log = logging.getLogger("tpa")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        storage.ensure_bucket()
    except Exception:  # storage may come up after the API; /health reports it
        log.warning("object storage not reachable at startup", exc_info=True)
    yield


app = FastAPI(
    title="Healthcare TPA Platform API",
    version="0.1.0",
    description=(
        "Employers, plans, members and enrollments for a third-party benefits administrator. "
        "PHI is encrypted per field, access is role-based, and every change is audited. "
        "**All data is synthetic.**"
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex
    rid = rid[:64]
    set_context(
        RequestContext(request_id=rid, ip_address=request.client.host if request.client else None)
    )
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith(("/members", "/audit", "/auth")):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    # Never echo internals (which could include PHI) back to the client.
    log.exception("unhandled error")
    return JSONResponse({"detail": "Internal server error"}, status_code=500)


for r in (auth, users, employers, plans, members, enrollments, audit_log, dashboard):
    app.include_router(r.router)


@app.get("/health", tags=["ops"])
def health():
    checks = {}
    try:
        with get_engine().connect() as c:
            c.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception:
        checks["postgres"] = "down"
    try:
        get_redis().ping()
        checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "down"
    try:
        storage.get_storage().bucket_exists(get_settings().s3_bucket)
        checks["object_storage"] = "ok"
    except Exception:
        checks["object_storage"] = "down"
    healthy = all(v == "ok" for v in checks.values())
    return JSONResponse(
        {"status": "ok" if healthy else "degraded", **checks}, status_code=200 if healthy else 503
    )
