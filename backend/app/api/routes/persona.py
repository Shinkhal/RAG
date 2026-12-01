from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.redis_cache import redis_cache
from app.db import get_session
from app.db.models import Persona
from app.repositories.supabase_repo import SupabaseRepo
from app.schemas.persona import PersonaResponse
from app.utils.logger import logger

router = APIRouter()


def _to_response(persona: Persona) -> PersonaResponse:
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


@router.get("/personas", response_model=list[PersonaResponse])
async def list_personas(session: AsyncSession = Depends(get_session)) -> list[PersonaResponse]:
    # ── cache-aside: try Redis first ──
    cached = await redis_cache.get_cached_persona_list(include_inactive=False)
    if cached is not None:
        logger.debug("Persona list served from cache")
        return [PersonaResponse(**p) for p in cached]

    repo = SupabaseRepo(session)
    personas = await repo.list_personas(include_inactive=False)
    response = [_to_response(persona) for persona in personas]

    # populate cache
    await redis_cache.cache_persona_list(
        [p.model_dump(mode="json") for p in response], include_inactive=False
    )
    return response


@router.get("/personas/{persona_id}", response_model=PersonaResponse)
async def get_persona(
    persona_id: str, session: AsyncSession = Depends(get_session)
) -> PersonaResponse:
    # ── cache-aside: try Redis first ──
    cached = await redis_cache.get_cached_persona(persona_id)
    if cached is not None:
        logger.debug("Persona '%s' served from cache", persona_id)
        return PersonaResponse(**cached)

    repo = SupabaseRepo(session)
    persona = await repo.get_persona(persona_id, include_inactive=False)
    if not persona:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Persona not found")

    response = _to_response(persona)
    await redis_cache.cache_persona(persona_id, response.model_dump(mode="json"))
    return response
