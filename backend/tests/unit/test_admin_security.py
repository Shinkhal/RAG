"""Tests for the isolated admin authentication boundary."""

from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api.admin_security import admin_cookie_name, require_admin_role
from app.db.models import AdminAccount
from app.utils.passwords import hash_password, verify_password


def _request(method: str = "GET", token: str | None = None, csrf: bool = False) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if token:
        headers.append((b"cookie", f"{admin_cookie_name()}={token}".encode()))
    if csrf:
        headers.append((b"x-rag-request", b"1"))
    return Request(
        {
            "type": "http",
            "method": method,
            "path": "/api/v1/admin/users",
            "headers": headers,
            "client": ("127.0.0.1", 1234),
        }
    )


def _admin(role: str = "superadmin") -> AdminAccount:
    return AdminAccount(
        id="admin-1",
        name="Platform Admin",
        email="admin@example.com",
        password_hash="not-used",
        role=role,
        is_active=True,
    )


def test_password_hash_round_trip() -> None:
    stored = hash_password("Correct-Horse-9!")

    assert verify_password("Correct-Horse-9!", stored)
    assert not verify_password("wrong-password", stored)
    assert not verify_password("anything", "malformed")


@pytest.mark.asyncio
async def test_admin_guard_rejects_missing_session() -> None:
    db = AsyncMock()
    db.scalar.return_value = None

    with pytest.raises(HTTPException) as exc:
        await require_admin_role("viewer")(_request(), db)

    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_admin_mutation_requires_csrf_header() -> None:
    db = AsyncMock()
    db.scalar.return_value = _admin()

    with pytest.raises(HTTPException) as exc:
        await require_admin_role("viewer")(_request("POST", token="a" * 43), db)

    assert exc.value.status_code == 403
    assert "header" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_admin_guard_returns_identity_for_allowed_role() -> None:
    db = AsyncMock()
    db.scalar.return_value = _admin("superadmin")
    request = _request("POST", token="a" * 43, csrf=True)

    identity = await require_admin_role("support")(request, db)

    assert identity.id == "admin-1"
    assert identity.role == "superadmin"
    assert request.state.admin_identity == identity


@pytest.mark.asyncio
async def test_admin_guard_rejects_insufficient_role() -> None:
    db = AsyncMock()
    db.scalar.return_value = _admin("viewer")

    with pytest.raises(HTTPException) as exc:
        await require_admin_role("superadmin")(_request(token="a" * 43), db)

    assert exc.value.status_code == 403
    assert "role" in exc.value.detail.lower()
