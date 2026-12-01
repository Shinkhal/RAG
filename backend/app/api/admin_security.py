"""Authentication and authorization helpers for the isolated admin portal."""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.env_config import get_settings
from app.db import get_session
from app.db.models import AdminAccount, AdminSession
from app.utils.client_ip import client_ip

ROLE_LEVEL = {"viewer": 0, "support": 1, "superadmin": 2}


@dataclass(frozen=True)
class AdminIdentity:
    id: str
    name: str
    email: str
    role: str


def admin_cookie_name() -> str:
    return "__Host-rag_admin_session" if get_settings().is_production else "rag_admin_session"


def hash_admin_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def require_admin_role(minimum_role: str = "viewer"):
    if minimum_role not in ROLE_LEVEL:
        raise ValueError(f"Unknown admin role: {minimum_role}")

    async def dependency(
        request: Request, db: AsyncSession = Depends(get_session)
    ) -> AdminIdentity:
        if (
            request.method not in {"GET", "HEAD", "OPTIONS"}
            and request.headers.get("X-RAG-Request") != "1"
        ):
            raise HTTPException(status_code=403, detail="Missing request header")

        token = request.cookies.get(admin_cookie_name(), "")
        admin: AdminAccount | None = None
        if len(token) == 43:
            admin = await db.scalar(
                select(AdminAccount)
                .join(AdminSession, AdminSession.admin_id == AdminAccount.id)
                .where(
                    AdminSession.token_hash == hash_admin_token(token),
                    AdminSession.expires_at > datetime.now(UTC),
                    AdminAccount.is_active.is_(True),
                )
            )
        if not admin:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin sign-in required"
            )
        identity = AdminIdentity(admin.id, admin.name, admin.email, admin.role)
        if ROLE_LEVEL.get(identity.role, -1) < ROLE_LEVEL[minimum_role]:
            raise HTTPException(status_code=403, detail="Insufficient admin role")
        request.state.admin_identity = identity
        request.state.admin_ip = client_ip(request)
        return identity

    return dependency


require_admin = require_admin_role("viewer")


async def record_admin_action(
    request: Request,
    admin: AdminIdentity,
    db: AsyncSession,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    """Persist an admin audit event. Call before committing the associated write."""
    from app.db.models import AdminAuditLog

    db.add(
        AdminAuditLog(
            id=uuid.uuid4().hex,
            admin_id=admin.id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            before=before,
            after=after,
            ip=getattr(request.state, "admin_ip", client_ip(request)),
        )
    )
