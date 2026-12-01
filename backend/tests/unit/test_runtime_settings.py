"""Tests for runtime feature flags."""

import pytest

from app.services import runtime_settings
from app.services.runtime_settings import (
    FEATURE_FLAGS,
    env_default,
    get_feature_flags,
    invalidate_feature_cache,
)


@pytest.fixture(autouse=True)
def _clear_feature_cache() -> None:
    invalidate_feature_cache()
    yield
    invalidate_feature_cache()


def _feature(key: str):
    return FEATURE_FLAGS[key]


def test_env_default_parses_common_boolean_spellings(monkeypatch: pytest.MonkeyPatch) -> None:
    feature = _feature("enable_bm25")
    for raw in ("1", "true", "TRUE", "yes", "on"):
        monkeypatch.setenv(feature.env_var, raw)
        assert env_default(feature) is True
    for raw in ("0", "false", "no", "off"):
        monkeypatch.setenv(feature.env_var, raw)
        assert env_default(feature) is False


def test_env_default_falls_back_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    feature = _feature("enable_reranking")
    monkeypatch.delenv(feature.env_var, raising=False)
    assert env_default(feature) is feature.default


@pytest.mark.asyncio
async def test_feature_flags_merge_overrides_over_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENABLE_BM25", "false")
    monkeypatch.setenv("ENABLE_RERANKING", "true")

    async def fake_overrides(db=None) -> dict[str, bool]:
        return {"enable_query_rewriting": True}

    monkeypatch.setattr(runtime_settings, "read_feature_overrides", fake_overrides)

    flags = await get_feature_flags()

    assert flags["enable_bm25"] is False
    assert flags["enable_reranking"] is True
    assert flags["enable_query_rewriting"] is True
    assert flags["enable_pdf_ocr"] is False
    assert set(flags) == set(FEATURE_FLAGS)


@pytest.mark.asyncio
async def test_feature_flags_survive_database_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENABLE_BM25", raising=False)

    async def failing_overrides(db=None) -> dict[str, bool]:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(runtime_settings, "read_feature_overrides", failing_overrides)

    flags = await get_feature_flags()

    assert flags["enable_bm25"] is True


@pytest.mark.asyncio
async def test_feature_flags_are_cached_until_invalidated(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    async def counting_overrides(db=None) -> dict[str, bool]:
        nonlocal calls
        calls += 1
        return {}

    monkeypatch.setattr(runtime_settings, "read_feature_overrides", counting_overrides)

    await get_feature_flags()
    await get_feature_flags()
    assert calls == 1

    invalidate_feature_cache()
    await get_feature_flags()
    assert calls == 2
