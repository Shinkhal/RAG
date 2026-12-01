"""Admin-only login sessions, isolated from end-user account sessions."""

import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.admin_security import (
    AdminIdentity,
    admin_cookie_name,
    hash_admin_token,
    require_admin,
)
from app.clients.redis_cache import redis_cache
from app.config.env_config import get_settings
from app.db import get_session
from app.db.models import AdminAccount, AdminAuditLog, AdminSession
from app.utils.client_ip import client_ip
from app.utils.logger import logger
from app.utils.passwords import PASSWORD_MAX_LENGTH, verify_password

router = APIRouter()
SESSION_AGE = timedelta(hours=12)
DUMMY_HASH = f"pbkdf2_sha256$600000${'00' * 16}${'00' * 32}"


class AdminLogin(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)


class AdminResponse(BaseModel):
    id: str
    name: str
    email: str
    role: str


def _response(admin: AdminIdentity) -> AdminResponse:
    return AdminResponse(id=admin.id, name=admin.name, email=admin.email, role=admin.role)


@router.post("/login", response_model=AdminResponse)
async def login(
    data: AdminLogin,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_session),
) -> AdminResponse:
    if request.headers.get("X-RAG-Request") != "1":
        raise HTTPException(403, "Missing request header")

    ip = client_ip(request)
    try:
        allowed = await redis_cache.increment_rate_limit(f"rate_limit:admin_auth:{ip}", 5, 60)
    except Exception:
        # Production must fail closed if the rate limiter is unavailable.
        if get_settings().is_production:
            raise HTTPException(503, "Admin sign-in is temporarily unavailable") from None
        logger.warning("Admin login rate limiter unavailable; allowing development login")
        allowed = True
    if not allowed:
        raise HTTPException(429, "Too many admin sign-in attempts. Try again shortly.")

    admin = await db.scalar(
        select(AdminAccount).where(AdminAccount.email == data.email.strip().lower())
    )
    stored_hash = admin.password_hash if admin else DUMMY_HASH
    valid = await run_in_threadpool(verify_password, data.password, stored_hash)
    if not admin or not valid or not admin.is_active:
        raise HTTPException(401, "Invalid email or password")

    now = datetime.now(UTC)
    token = secrets.token_urlsafe(32)
    await db.execute(delete(AdminSession).where(AdminSession.expires_at <= now))
    db.add(
        AdminSession(
            token_hash=hash_admin_token(token),
            admin_id=admin.id,
            expires_at=now + SESSION_AGE,
            ip=ip,
            user_agent=request.headers.get("user-agent", "")[:512],
        )
    )
    admin.last_login_at = now
    db.add(
        AdminAuditLog(
            id=secrets.token_hex(16),
            admin_id=admin.id,
            action="admin.login",
            resource_type="admin_session",
            ip=ip,
        )
    )
    await db.commit()
    response.set_cookie(
        admin_cookie_name(),
        token,
        max_age=int(SESSION_AGE.total_seconds()),
        path="/",
        secure=admin_cookie_name().startswith("__Host-"),
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    identity = AdminIdentity(admin.id, admin.name, admin.email, admin.role)
    return _response(identity)


@router.get("/me", response_model=AdminResponse)
async def me(response: Response, admin: AdminIdentity = Depends(require_admin)) -> AdminResponse:
    response.headers["Cache-Control"] = "no-store"
    return _response(admin)


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_session),
) -> None:
    if request.headers.get("X-RAG-Request") != "1":
        raise HTTPException(403, "Missing request header")
    token = request.cookies.get(admin_cookie_name(), "")
    if len(token) == 43:
        token_hash = hash_admin_token(token)
        session = await db.scalar(select(AdminSession).where(AdminSession.token_hash == token_hash))
        if session:
            db.add(
                AdminAuditLog(
                    id=secrets.token_hex(16),
                    admin_id=session.admin_id,
                    action="admin.logout",
                    resource_type="admin_session",
                    ip=client_ip(request),
                )
            )
        await db.execute(delete(AdminSession).where(AdminSession.token_hash == token_hash))
        await db.commit()
    response.delete_cookie(
        admin_cookie_name(),
        path="/",
        secure=admin_cookie_name().startswith("__Host-"),
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
