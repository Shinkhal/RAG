"""Administrative data APIs for the separate admin portal."""

import csv
import io
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, func, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_security import (
    AdminIdentity,
    record_admin_action,
    require_admin,
    require_admin_role,
)
from app.clients.redis_cache import redis_cache
from app.db import get_session
from app.db.models import (
    Account,
    AdminAccount,
    AdminAuditLog,
    ChatSession,
    Chunk,
    Document,
    IngestJob,
    LoginSession,
    Persona,
    QueryLog,
)
from app.schemas.persona import PersonaCreateRequest, PersonaResponse, PersonaUpdateRequest
from app.services.runtime_settings import (
    FEATURE_FLAGS,
    apply_feature_overrides,
    get_feature_flag_details,
    invalidate_feature_cache,
    reset_feature_overrides,
)

router = APIRouter()


class AdminUserRow(BaseModel):
    id: str
    first_name: str
    last_name: str
    email: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None
    documents: int = 0
    sessions: int = 0
    queries: int = 0


class AdminUserUpdate(BaseModel):
    is_active: bool


class FeatureFlagsUpdate(BaseModel):
    flags: dict[str, bool]


def _persona_response(persona: Persona) -> PersonaResponse:
    return PersonaResponse(
        persona_id=persona.persona_id,
        name=persona.name,
        description=persona.description,
        style_config=persona.style_config,
        intensity=persona.intensity,
        sample_responses=persona.sample_responses,
        is_active=persona.is_active,
        is_system=persona.is_system,
        created_by=persona.created_by,
        version=persona.version,
        created_at=persona.created_at,
        updated_at=persona.updated_at,
    )


async def _user_rows(db: AsyncSession, accounts: list[Account]) -> list[AdminUserRow]:
    ids = [account.id for account in accounts]
    if not ids:
        return []

    async def count_by_user(model: Any) -> dict[str, int]:
        rows = await db.execute(
            select(model.user_id, func.count())
            .where(model.user_id.in_(ids))
            .group_by(model.user_id)
        )
        return {user_id: count for user_id, count in rows.all()}

    documents_by_user = await count_by_user(Document)
    sessions_by_user = await count_by_user(ChatSession)
    queries_by_user = await count_by_user(QueryLog)
    return [
        AdminUserRow(
            id=account.id,
            first_name=account.first_name,
            last_name=account.last_name,
            email=account.email,
            is_active=account.is_active,
            created_at=account.created_at,
            last_login_at=account.last_login_at,
            documents=documents_by_user.get(account.id, 0),
            sessions=sessions_by_user.get(account.id, 0),
            queries=queries_by_user.get(account.id, 0),
        )
        for account in accounts
    ]


def _day_bucket(column: Any) -> Any:
    """Postgres date_trunc with a literal unit so grouped expressions match."""
    return func.date_trunc(literal_column("'day'"), column)


async def _daily_counts(
    db: AsyncSession, column: Any, start: datetime, days: int
) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(_day_bucket(column), func.count())
        .where(column >= start)
        .group_by(_day_bucket(column))
        .order_by(_day_bucket(column))
    )
    counts = {day.astimezone(UTC).date().isoformat(): count for day, count in rows.all()}
    return [
        {
            "date": (start.date() + timedelta(days=offset)).isoformat(),
            "count": counts.get((start.date() + timedelta(days=offset)).isoformat(), 0),
        }
        for offset in range(days)
    ]


async def _daily_latency(db: AsyncSession, start: datetime, days: int) -> list[dict[str, Any]]:
    bucket = _day_bucket(QueryLog.created_at)
    rows = await db.execute(
        select(bucket, func.avg(QueryLog.latency_ms))
        .where(QueryLog.created_at >= start, QueryLog.latency_ms.is_not(None))
        .group_by(bucket)
        .order_by(bucket)
    )
    averages = {
        day.astimezone(UTC).date().isoformat(): round(float(value), 1)
        for day, value in rows.all()
        if value is not None
    }
    return [
        {
            "date": (start.date() + timedelta(days=offset)).isoformat(),
            "value": averages.get((start.date() + timedelta(days=offset)).isoformat(), 0),
        }
        for offset in range(days)
    ]


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    text = str(value)
    # Neutralise spreadsheet formula injection in exported cells.
    if text[:1] in {"=", "+", "-", "@"}:
        return f"'{text}"
    return text


def _csv_response(filename: str, header: list[str], rows: list[list[Any]]) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow([_csv_cell(value) for value in row])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/stats/overview")
async def overview(
    response: Response,
    admin: AdminIdentity = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(UTC)
    total_users = await db.scalar(select(func.count()).select_from(Account)) or 0
    active_users = (
        await db.scalar(
            select(func.count()).select_from(Account).where(Account.is_active.is_(True))
        )
        or 0
    )
    active_7d = (
        await db.scalar(
            select(func.count())
            .select_from(Account)
            .where(Account.last_login_at >= now - timedelta(days=7))
        )
        or 0
    )
    total_documents = await db.scalar(select(func.count()).select_from(Document)) or 0
    total_chunks = await db.scalar(select(func.count()).select_from(Chunk)) or 0
    total_queries = await db.scalar(select(func.count()).select_from(QueryLog)) or 0
    queries_today = (
        await db.scalar(
            select(func.count())
            .select_from(QueryLog)
            .where(QueryLog.created_at >= now - timedelta(days=1))
        )
        or 0
    )
    avg_latency = await db.scalar(
        select(func.avg(QueryLog.latency_ms)).where(QueryLog.created_at >= now - timedelta(days=7))
    )
    day_bucket = func.date_trunc(literal_column("'day'"), QueryLog.created_at)
    activity_rows = await db.execute(
        select(day_bucket, func.count())
        .where(QueryLog.created_at >= now - timedelta(days=6))
        .group_by(day_bucket)
        .order_by(day_bucket)
    )
    activity = {day.date().isoformat(): count for day, count in activity_rows.all()}
    query_activity = [
        {
            "date": (now.date() - timedelta(days=offset)).isoformat(),
            "count": activity.get((now.date() - timedelta(days=offset)).isoformat(), 0),
        }
        for offset in range(6, -1, -1)
    ]
    queued_jobs = (
        await db.scalar(
            select(func.count())
            .select_from(IngestJob)
            .where(IngestJob.status.in_(["queued", "processing", "running"]))
        )
        or 0
    )
    failed_jobs = (
        await db.scalar(
            select(func.count()).select_from(IngestJob).where(IngestJob.status == "failed")
        )
        or 0
    )
    return {
        "users": total_users,
        "active_users": active_users,
        "active_users_7d": active_7d,
        "documents": total_documents,
        "chunks": total_chunks,
        "queries": total_queries,
        "queries_24h": queries_today,
        "query_activity_7d": query_activity,
        "average_latency_ms_7d": round(float(avg_latency), 1) if avg_latency is not None else 0,
        "ingest_jobs_queued": queued_jobs,
        "ingest_jobs_failed": failed_jobs,
    }


@router.get("/stats/analytics")
async def analytics(
    response: Response,
    days: int = Query(default=30, ge=7, le=90),
    admin: AdminIdentity = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(UTC)
    start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)

    persona_rows = (
        await db.execute(
            select(QueryLog.persona_id, func.count())
            .where(QueryLog.created_at >= start, QueryLog.persona_id.is_not(None))
            .group_by(QueryLog.persona_id)
            .order_by(func.count().desc())
            .limit(6)
        )
    ).all()
    persona_ids = [persona_id for persona_id, _ in persona_rows]
    names: dict[str, str] = {}
    if persona_ids:
        names = dict(
            (
                await db.execute(
                    select(Persona.persona_id, Persona.name).where(
                        Persona.persona_id.in_(persona_ids)
                    )
                )
            ).all()
        )
    persona_usage = [
        {"persona_id": persona_id, "name": names.get(persona_id, persona_id), "count": count}
        for persona_id, count in persona_rows
    ]
    unassigned = (
        await db.scalar(
            select(func.count())
            .select_from(QueryLog)
            .where(QueryLog.created_at >= start, QueryLog.persona_id.is_(None))
        )
        or 0
    )
    if unassigned:
        persona_usage.append({"persona_id": "", "name": "No persona", "count": unassigned})

    cache_rows = (
        await db.execute(
            select(QueryLog.cached, func.count())
            .where(QueryLog.created_at >= start)
            .group_by(QueryLog.cached)
        )
    ).all()
    cache = {("cached" if cached else "fresh"): count for cached, count in cache_rows}

    async def status_counts(model: Any) -> dict[str, int]:
        rows = await db.execute(select(model.status, func.count()).group_by(model.status))
        return {str(status): count for status, count in rows.all()}

    return {
        "days": days,
        "queries": await _daily_counts(db, QueryLog.created_at, start, days),
        "signups": await _daily_counts(db, Account.created_at, start, days),
        "documents": await _daily_counts(db, Document.created_at, start, days),
        "latency": await _daily_latency(db, start, days),
        "persona_usage": persona_usage,
        "query_cache": cache,
        "ingest_status": await status_counts(IngestJob),
        "document_status": await status_counts(Document),
    }


@router.get("/settings/features")
async def list_feature_flags(
    admin: AdminIdentity = Depends(require_admin_role("superadmin")),
) -> list[dict[str, Any]]:
    return await get_feature_flag_details()


@router.put("/settings/features")
async def update_feature_flags(
    data: FeatureFlagsUpdate,
    request: Request,
    admin: AdminIdentity = Depends(require_admin_role("superadmin")),
    db: AsyncSession = Depends(get_session),
) -> list[dict[str, Any]]:
    unknown = set(data.flags) - set(FEATURE_FLAGS)
    if unknown:
        raise HTTPException(400, f"Unknown feature flags: {', '.join(sorted(unknown))}")
    if not data.flags:
        return await get_feature_flag_details()

    before, after = await apply_feature_overrides(db, data.flags, admin.id)
    changed = {key: value for key, value in data.flags.items() if before.get(key) != value}
    if changed:
        await record_admin_action(
            request,
            admin,
            db,
            action="settings.feature.update",
            resource_type="settings",
            resource_id="feature_flags",
            before={key: before.get(key) for key in changed},
            after=changed,
        )
    await db.commit()
    invalidate_feature_cache()
    return await get_feature_flag_details()


@router.delete("/settings/features/{key}", status_code=204)
async def reset_feature_flag(
    key: str,
    request: Request,
    admin: AdminIdentity = Depends(require_admin_role("superadmin")),
    db: AsyncSession = Depends(get_session),
) -> None:
    if key not in FEATURE_FLAGS:
        raise HTTPException(404, "Unknown feature flag")
    before, after = await reset_feature_overrides(db, [key], admin.id)
    if key not in before:
        return
    await record_admin_action(
        request,
        admin,
        db,
        action="settings.feature.reset",
        resource_type="settings",
        resource_id=key,
        before={key: before.get(key)},
        after={key: after.get(key)},
    )
    await db.commit()
    invalidate_feature_cache()


def _user_search_clause(q: str) -> Any:
    if not q.strip():
        return None
    pattern = f"%{q.strip()}%"
    return or_(
        Account.email.ilike(pattern),
        Account.first_name.ilike(pattern),
        Account.last_name.ilike(pattern),
    )


@router.get("/users", response_model=list[AdminUserRow])
async def list_users(
    response: Response,
    q: str = Query(default="", max_length=254),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    admin: AdminIdentity = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> list[AdminUserRow]:
    response.headers["Cache-Control"] = "no-store"
    clause = _user_search_clause(q)
    filters = select(Account).where(clause) if clause is not None else select(Account)
    count = await db.scalar(select(func.count()).select_from(filters.subquery())) or 0
    response.headers["X-Total-Count"] = str(count)
    response.headers["Access-Control-Expose-Headers"] = "X-Total-Count"
    accounts = (
        await db.scalars(
            filters.order_by(Account.created_at.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
        )
    ).all()
    return await _user_rows(db, accounts)


@router.get("/users/export")
async def export_users(
    q: str = Query(default="", max_length=254),
    admin: AdminIdentity = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> Response:
    clause = _user_search_clause(q)
    query = select(Account).order_by(Account.created_at.desc()).limit(5000)
    if clause is not None:
        query = query.where(clause)
    accounts = (await db.scalars(query)).all()
    rows = await _user_rows(db, accounts)
    return _csv_response(
        f"users-{datetime.now(UTC).date().isoformat()}.csv",
        [
            "id",
            "first_name",
            "last_name",
            "email",
            "active",
            "documents",
            "sessions",
            "queries",
            "created_at",
            "last_login_at",
        ],
        [
            [
                row.id,
                row.first_name,
                row.last_name,
                row.email,
                row.is_active,
                row.documents,
                row.sessions,
                row.queries,
                row.created_at,
                row.last_login_at,
            ]
            for row in rows
        ],
    )


@router.get("/users/{user_id}", response_model=AdminUserRow)
async def get_user(
    user_id: str,
    admin: AdminIdentity = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> AdminUserRow:
    account = await db.get(Account, user_id)
    if not account:
        raise HTTPException(404, "User not found")
    return (await _user_rows(db, [account]))[0]


@router.patch("/users/{user_id}", response_model=AdminUserRow)
async def update_user(
    user_id: str,
    data: AdminUserUpdate,
    request: Request,
    admin: AdminIdentity = Depends(require_admin_role("support")),
    db: AsyncSession = Depends(get_session),
) -> AdminUserRow:
    account = await db.get(Account, user_id)
    if not account:
        raise HTTPException(404, "User not found")
    previous = {"is_active": account.is_active}
    account.is_active = data.is_active
    if previous["is_active"] and not data.is_active:
        await db.execute(delete(LoginSession).where(LoginSession.account_id == user_id))
    await record_admin_action(
        request,
        admin,
        db,
        action="user.update",
        resource_type="user",
        resource_id=user_id,
        before=previous,
        after={"is_active": data.is_active},
    )
    await db.commit()
    return await get_user(user_id, admin, db)


@router.post("/users/{user_id}/revoke-sessions", status_code=204)
async def revoke_user_sessions(
    user_id: str,
    request: Request,
    admin: AdminIdentity = Depends(require_admin_role("support")),
    db: AsyncSession = Depends(get_session),
) -> None:
    if not await db.get(Account, user_id):
        raise HTTPException(404, "User not found")
    result = await db.execute(delete(LoginSession).where(LoginSession.account_id == user_id))
    await record_admin_action(
        request,
        admin,
        db,
        action="user.revoke_sessions",
        resource_type="user",
        resource_id=user_id,
        after={"revoked": result.rowcount or 0},
    )
    await db.commit()


@router.get("/personas", response_model=list[PersonaResponse])
async def list_personas(
    response: Response,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=100, ge=1, le=200),
    admin: AdminIdentity = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> list[PersonaResponse]:
    response.headers["Cache-Control"] = "no-store"
    rows = await db.execute(
        select(Persona)
        .order_by(Persona.created_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    return [_persona_response(persona) for persona in rows.scalars().all()]


@router.post("/personas", response_model=PersonaResponse, status_code=201)
async def create_persona(
    data: PersonaCreateRequest,
    request: Request,
    admin: AdminIdentity = Depends(require_admin_role("superadmin")),
    db: AsyncSession = Depends(get_session),
) -> PersonaResponse:
    if await db.get(Persona, data.persona_id):
        raise HTTPException(409, "Persona ID already exists")
    persona = Persona(
        persona_id=data.persona_id,
        name=data.name,
        description=data.description,
        style_config=data.style_config.model_dump(),
        intensity=data.intensity,
        sample_responses=data.sample_responses,
        is_active=data.is_active,
        is_system=False,
        created_by=admin.id,
        version=data.version,
    )
    db.add(persona)
    await record_admin_action(
        request,
        admin,
        db,
        action="persona.create",
        resource_type="persona",
        resource_id=persona.persona_id,
        after={"name": persona.name},
    )
    await db.commit()
    await db.refresh(persona)
    await redis_cache.invalidate_all_personas()
    return _persona_response(persona)


@router.put("/personas/{persona_id}", response_model=PersonaResponse)
async def update_persona(
    persona_id: str,
    data: PersonaUpdateRequest,
    request: Request,
    admin: AdminIdentity = Depends(require_admin_role("superadmin")),
    db: AsyncSession = Depends(get_session),
) -> PersonaResponse:
    persona = await db.get(Persona, persona_id)
    if not persona:
        raise HTTPException(404, "Persona not found")
    before = {"name": persona.name, "is_active": persona.is_active, "version": persona.version}
    updates = data.model_dump(exclude_unset=True, exclude={"style_config"})
    for key, value in updates.items():
        setattr(persona, key, value)
    if data.style_config is not None:
        persona.style_config = data.style_config.model_dump()
    await record_admin_action(
        request,
        admin,
        db,
        action="persona.update",
        resource_type="persona",
        resource_id=persona_id,
        before=before,
        after={"name": persona.name, "is_active": persona.is_active, "version": persona.version},
    )
    await db.commit()
    await db.refresh(persona)
    await redis_cache.delete_cached_persona(persona_id)
    await redis_cache.invalidate_all_personas()
    return _persona_response(persona)


@router.delete("/personas/{persona_id}", status_code=204)
async def delete_persona(
    persona_id: str,
    request: Request,
    admin: AdminIdentity = Depends(require_admin_role("superadmin")),
    db: AsyncSession = Depends(get_session),
) -> None:
    persona = await db.get(Persona, persona_id)
    if not persona:
        raise HTTPException(404, "Persona not found")
    before = {"name": persona.name, "is_active": persona.is_active, "version": persona.version}
    await db.delete(persona)
    await record_admin_action(
        request,
        admin,
        db,
        action="persona.delete",
        resource_type="persona",
        resource_id=persona_id,
        before=before,
    )
    await db.commit()
    await redis_cache.delete_cached_persona(persona_id)
    await redis_cache.invalidate_all_personas()


def _audit_predicates(q: str, action: str) -> list[Any]:
    predicates: list[Any] = []
    if action.strip():
        predicates.append(AdminAuditLog.action == action.strip())
    if q.strip():
        pattern = f"%{q.strip()}%"
        predicates.append(
            or_(
                AdminAuditLog.action.ilike(pattern),
                AdminAuditLog.resource_type.ilike(pattern),
                AdminAuditLog.resource_id.ilike(pattern),
            )
        )
    return predicates


@router.get("/audit-logs/export")
async def export_audit_logs(
    q: str = Query(default="", max_length=120),
    action: str = Query(default="", max_length=120),
    admin: AdminIdentity = Depends(require_admin_role("superadmin")),
    db: AsyncSession = Depends(get_session),
) -> Response:
    predicates = _audit_predicates(q, action)
    rows = (
        await db.execute(
            select(AdminAuditLog, AdminAccount.email)
            .outerjoin(AdminAccount, AdminAccount.id == AdminAuditLog.admin_id)
            .where(*predicates)
            .order_by(AdminAuditLog.created_at.desc())
            .limit(10000)
        )
    ).all()
    return _csv_response(
        f"admin-audit-{datetime.now(UTC).date().isoformat()}.csv",
        [
            "created_at",
            "admin_email",
            "admin_id",
            "action",
            "resource_type",
            "resource_id",
            "ip",
            "before",
            "after",
        ],
        [
            [
                entry.created_at,
                email,
                entry.admin_id,
                entry.action,
                entry.resource_type,
                entry.resource_id,
                entry.ip,
                json.dumps(entry.before, ensure_ascii=False) if entry.before else "",
                json.dumps(entry.after, ensure_ascii=False) if entry.after else "",
            ]
            for entry, email in rows
        ],
    )


@router.get("/audit-logs")
async def audit_logs(
    response: Response,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=50, ge=1, le=100),
    q: str = Query(default="", max_length=120),
    action: str = Query(default="", max_length=120),
    admin: AdminIdentity = Depends(require_admin_role("superadmin")),
    db: AsyncSession = Depends(get_session),
) -> list[dict[str, Any]]:
    response.headers["Cache-Control"] = "no-store"
    predicates = _audit_predicates(q, action)
    count = await db.scalar(select(func.count()).select_from(AdminAuditLog).where(*predicates)) or 0
    response.headers["X-Total-Count"] = str(count)
    response.headers["Access-Control-Expose-Headers"] = "X-Total-Count"
    rows = (
        await db.execute(
            select(AdminAuditLog, AdminAccount.email)
            .outerjoin(AdminAccount, AdminAccount.id == AdminAuditLog.admin_id)
            .where(*predicates)
            .order_by(AdminAuditLog.created_at.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
        )
    ).all()
    return [
        {
            "id": row.id,
            "admin_id": row.admin_id,
            "admin_email": email,
            "action": row.action,
            "resource_type": row.resource_type,
            "resource_id": row.resource_id,
            "before": row.before,
            "after": row.after,
            "ip": row.ip,
            "created_at": row.created_at,
        }
        for row, email in rows
    ]
