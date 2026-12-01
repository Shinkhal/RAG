"""Tests for admin sign-in, session cookie, and rate-limit behavior."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from app.api.routes import admin_auth
from app.clients.redis_cache import redis_cache
from app.db.models import AdminAccount, AdminSession
from app.utils.passwords import hash_password


def _request(headers: dict[str, str] | None = None, cookie: str = "") -> Request:
    raw: list[tuple[bytes, bytes]] = [(b"x-rag-request", b"1")]
    for key, value in (headers or {}).items():
        raw.append((key.encode(), value.encode()))
    if cookie:
        raw.append((b"cookie", f"{admin_auth.admin_cookie_name()}={cookie}".encode()))
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/admin/auth/login",
            "headers": raw,
            "client": ("203.0.113.9", 4321),
        }
    )


def _admin(active: bool = True) -> AdminAccount:
    return AdminAccount(
        id="admin-1",
        name="Platform Admin",
        email="admin@example.com",
        password_hash=hash_password("Correct-Horse-9!"),
        role="superadmin",
        is_active=active,
        created_at=datetime.now(UTC),
    )


def _db(admin: AdminAccount | None) -> AsyncMock:
    db = AsyncMock()
    db.scalar.return_value = admin
    db.add = MagicMock()
    return db


@pytest.fixture(autouse=True)
def _allow_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(redis_cache, "increment_rate_limit", AsyncMock(return_value=True))


@pytest.mark.asyncio
async def test_login_sets_isolated_httponly_cookie_and_audits() -> None:
    admin = _admin()
    db = _db(admin)
    response = Response()

    identity = await admin_auth.login(
        admin_auth.AdminLogin(email=" Admin@Example.com ", password="Correct-Horse-9!"),
        _request(),
        response,
        db,
    )

    assert identity.id == "admin-1"
    assert identity.role == "superadmin"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{admin_auth.admin_cookie_name()}=")
    assert "HttpOnly" in cookie
    assert "Path=/" in cookie
    assert response.headers["cache-control"] == "no-store"
    audit = db.add.call_args_list[-1].args[0]
    assert audit.action == "admin.login"
    assert audit.admin_id == "admin-1"
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_login_rejects_wrong_password_without_issuing_cookie() -> None:
    db = _db(_admin())
    response = Response()

    with pytest.raises(HTTPException) as exc:
        await admin_auth.login(
            admin_auth.AdminLogin(email="admin@example.com", password="wrong-password"),
            _request(),
            response,
            db,
        )

    assert exc.value.status_code == 401
    assert "set-cookie" not in response.headers
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_rejects_inactive_admin() -> None:
    db = _db(_admin(active=False))
    response = Response()

    with pytest.raises(HTTPException) as exc:
        await admin_auth.login(
            admin_auth.AdminLogin(email="admin@example.com", password="Correct-Horse-9!"),
            _request(),
            response,
            db,
        )

    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_login_requires_csrf_header() -> None:
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/admin/auth/login",
            "headers": [],
            "client": ("127.0.0.1", 1234),
        }
    )

    with pytest.raises(HTTPException) as exc:
        await admin_auth.login(
            admin_auth.AdminLogin(email="admin@example.com", password="Correct-Horse-9!"),
            request,
            Response(),
            _db(_admin()),
        )

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_login_enforces_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(redis_cache, "increment_rate_limit", AsyncMock(return_value=False))

    with pytest.raises(HTTPException) as exc:
        await admin_auth.login(
            admin_auth.AdminLogin(email="admin@example.com", password="Correct-Horse-9!"),
            _request(),
            Response(),
            _db(_admin()),
        )

    assert exc.value.status_code == 429


@pytest.mark.asyncio
async def test_logout_deletes_session_and_cookie() -> None:
    db = _db(None)
    db.scalar.return_value = AdminSession(
        token_hash="x", admin_id="admin-1", expires_at=datetime.now(UTC)
    )
    response = Response()

    await admin_auth.logout(_request(cookie="t" * 43), response, db)

    db.execute.assert_awaited_once()
    db.commit.assert_awaited_once()
    assert "Max-Age=0" in response.headers["set-cookie"]
    audit = db.add.call_args_list[-1].args[0]
    assert audit.action == "admin.logout"
    assert audit.admin_id == "admin-1"


@pytest.mark.asyncio
async def test_logout_without_session_only_clears_cookie() -> None:
    db = _db(None)
    response = Response()

    await admin_auth.logout(_request(cookie="t" * 43), response, db)

    db.add.assert_not_called()
    assert "Max-Age=0" in response.headers["set-cookie"]
