"""Per-request context (request id, client IP, current user) for audit logging."""

from __future__ import annotations

import uuid
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class RequestContext:
    request_id: str
    ip_address: str | None
    user_id: uuid.UUID | None = None
    email: str | None = None
    role: str | None = None


_ctx: ContextVar[RequestContext | None] = ContextVar("request_context", default=None)


def set_context(ctx: RequestContext) -> None:
    _ctx.set(ctx)


def get_context() -> RequestContext | None:
    return _ctx.get()
