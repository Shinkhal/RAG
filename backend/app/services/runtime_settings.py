"""Runtime feature flags with environment-variable fallbacks.

Flags are stored in ``rag_app_settings`` under a single ``feature_flags`` key so
they can be changed from the admin portal without editing env vars or
redeploying. Reads are cached briefly to keep hot paths (retrieval, ingestion)
cheap; an update in the current process invalidates the cache immediately and
other processes converge within ``CACHE_TTL_SECONDS``.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config.env_config import optional
from app.utils.logger import logger

FEATURE_FLAGS_KEY = "feature_flags"
CACHE_TTL_SECONDS = 10.0


@dataclass(frozen=True)
class FeatureFlagDefinition:
    key: str
    env_var: str
    label: str
    description: str
    default: bool
    category: str = "retrieval"


FEATURES: tuple[FeatureFlagDefinition, ...] = (
    FeatureFlagDefinition(
        key="enable_bm25",
        env_var="ENABLE_BM25",
        label="BM25 keyword search",
        description=(
            "Blend lexical keyword matching with vector similarity so exact terms "
            "and names are still found when embeddings drift."
        ),
        default=True,
    ),
    FeatureFlagDefinition(
        key="enable_reranking",
        env_var="ENABLE_RERANKING",
        label="Cross-encoder reranking",
        description=(
            "Rerank retrieved chunks with a cross-encoder before answering. "
            "Improves precision at the cost of extra latency."
        ),
        default=False,
    ),
    FeatureFlagDefinition(
        key="enable_query_rewriting",
        env_var="ENABLE_QUERY_REWRITING",
        label="LLM query rewriting",
        description=(
            "Ask the LLM to rewrite the user's question before embedding it. "
            "Helps with vague follow-ups but adds one model call per query."
        ),
        default=False,
    ),
    FeatureFlagDefinition(
        key="enable_parent_context",
        env_var="ENABLE_PARENT_CONTEXT",
        label="Parent context enrichment",
        description=(
            "Attach surrounding chunks to each retrieved chunk so answers keep "
            "more of the original document context."
        ),
        default=False,
    ),
    FeatureFlagDefinition(
        key="enable_pdf_ocr",
        env_var="ENABLE_PDF_OCR",
        label="PDF OCR fallback",
        description=(
            "Run OCR on scanned PDF pages that contain no extractable text. "
            "Slower ingestion, but makes image-only PDFs searchable."
        ),
        default=False,
        category="ingestion",
    ),
)

FEATURE_FLAGS: dict[str, FeatureFlagDefinition] = {feature.key: feature for feature in FEATURES}

_cache: dict[str, bool] | None = None
_cache_at = 0.0
_lock = asyncio.Lock()


def env_default(feature: FeatureFlagDefinition) -> bool:
    raw = optional(feature.env_var)
    if raw == "":
        return feature.default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def invalidate_feature_cache() -> None:
    global _cache, _cache_at
    _cache = None
    _cache_at = 0.0


def _override_value(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


async def read_feature_overrides(db: AsyncSession | None = None) -> dict[str, bool]:
    """Return stored overrides, ignoring unknown keys and malformed values."""
    from app.db.models import AppSetting

    async def read(session: AsyncSession) -> dict[str, bool]:
        row = await session.get(AppSetting, FEATURE_FLAGS_KEY)
        if row is None or not isinstance(row.value, dict):
            return {}
        return {
            key: value
            for key, raw in row.value.items()
            if key in FEATURE_FLAGS and (value := _override_value(raw)) is not None
        }

    if db is not None:
        return await read(db)

    from app.db.database import async_session

    async with async_session() as session:
        return await read(session)


async def get_feature_flags(force: bool = False) -> dict[str, bool]:
    """Effective flag values: stored override, else environment default."""
    global _cache, _cache_at

    now = time.monotonic()
    if not force and _cache is not None and now - _cache_at < CACHE_TTL_SECONDS:
        return dict(_cache)

    async with _lock:
        now = time.monotonic()
        if not force and _cache is not None and now - _cache_at < CACHE_TTL_SECONDS:
            return dict(_cache)

        try:
            overrides = await read_feature_overrides()
        except Exception as exc:  # pragma: no cover - defensive: never break requests
            logger.warning("feature_flags.read_failed: %s", exc)
            overrides = {}
            # Back off for the full TTL instead of hammering a failing database.
            values = {key: env_default(feature) for key, feature in FEATURE_FLAGS.items()}
            _cache = values
            _cache_at = now
            return dict(values)

        values = {
            key: overrides.get(key, env_default(feature)) for key, feature in FEATURE_FLAGS.items()
        }
        _cache = values
        _cache_at = time.monotonic()
        return dict(values)


async def get_feature_flag_details() -> list[dict[str, Any]]:
    """Describe every flag for the admin UI (always reads fresh overrides)."""
    from app.db.database import async_session
    from app.db.models import AppSetting

    async with async_session() as session:
        row = await session.get(AppSetting, FEATURE_FLAGS_KEY)
        overrides = row.value if row is not None and isinstance(row.value, dict) else {}
        updated_at = row.updated_at if row is not None else None
        updated_by = row.updated_by if row is not None else None

    details: list[dict[str, Any]] = []
    for feature in FEATURES:
        override = _override_value(overrides.get(feature.key))
        env_value = env_default(feature)
        details.append(
            {
                "key": feature.key,
                "label": feature.label,
                "description": feature.description,
                "category": feature.category,
                "env_var": feature.env_var,
                "env_default": env_value,
                "value": override if override is not None else env_value,
                "source": "override" if override is not None else "env",
                "updated_at": updated_at,
                "updated_by": updated_by,
            }
        )
    return details


async def apply_feature_overrides(
    db: AsyncSession,
    updates: dict[str, bool],
    updated_by: str | None,
) -> tuple[dict[str, bool], dict[str, bool]]:
    """Merge overrides into the settings row. Returns (before, after)."""
    from app.db.models import AppSetting

    unknown = set(updates) - set(FEATURE_FLAGS)
    if unknown:
        raise ValueError(f"Unknown feature flags: {', '.join(sorted(unknown))}")

    row = await db.get(AppSetting, FEATURE_FLAGS_KEY)
    before = dict(row.value) if row is not None and isinstance(row.value, dict) else {}
    after = {**before, **updates}

    if row is None:
        db.add(AppSetting(key=FEATURE_FLAGS_KEY, value=after, updated_by=updated_by))
    else:
        row.value = after
        row.updated_by = updated_by

    return before, after


async def reset_feature_overrides(
    db: AsyncSession,
    keys: list[str],
    updated_by: str | None,
) -> tuple[dict[str, bool], dict[str, bool]]:
    """Remove overrides so flags fall back to their env defaults."""
    from app.db.models import AppSetting

    unknown = set(keys) - set(FEATURE_FLAGS)
    if unknown:
        raise ValueError(f"Unknown feature flags: {', '.join(sorted(unknown))}")

    row = await db.get(AppSetting, FEATURE_FLAGS_KEY)
    before = dict(row.value) if row is not None and isinstance(row.value, dict) else {}
    after = {key: value for key, value in before.items() if key not in keys}
    if row is not None:
        row.value = after
        row.updated_by = updated_by
    return before, after
