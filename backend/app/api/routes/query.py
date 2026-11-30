import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import current_user_id
from app.clients.redis_cache import redis_cache
from app.config.env_config import get_settings
from app.db import get_session
from app.db.models import ConversationTurn, Document
from app.llms.router import get_tier_llm_client
from app.repositories.supabase_repo import SupabaseRepo
from app.schemas.query import (
    ExternalSearchResult,
    QueryInput,
    QueryMetadata,
    QueryRequest,
    QueryResponse,
    SourceReference,
)
from app.services.external_knowledge import get_external_knowledge
from app.services.generation import generate_answer
from app.services.personas import build_persona_prompt_config
from app.services.retrieval import retrieve_chunks
from app.utils.logger import get_logger

router = APIRouter()
logger = get_logger("retrieval")

FALLBACK_TOPIC_THRESHOLD = 0.1

SUMMARY_KEYWORDS = [
    "summarize",
    "summary",
    "summarise",
    "brief",
    "overview",
    "recap",
    "tldr",
    "tl;dr",
    "key points",
    "main points",
]


def _document_display_name(doc: Document | None, doc_context: dict | None) -> str:
    if doc_context:
        filename = doc_context.get("filename")
        if isinstance(filename, str) and filename.strip():
            return filename.strip()

    if doc and isinstance(doc.metadata_, dict):
        for key in ("uploaded_filename", "filename", "original_filename", "name"):
            value = doc.metadata_.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()

    if doc:
        return doc.id

    return "unknown-document"


def _summary_context_chunk(document_name: str, full_text: str) -> dict[str, str]:
    return {
        "content": full_text,
        "doc_name": document_name,
        "page": "document",
        "chunk_id": "summary",
    }


def is_summary_request(query: str) -> bool:
    """Detect if the user is requesting a summary."""
    query_lower = query.lower()
    return any(kw in query_lower for kw in SUMMARY_KEYWORDS)


async def _require_owned_session(repo: SupabaseRepo, user_id: str, session_id: str) -> None:
    """Require the authenticated user to own the requested chat session."""
    if not await repo.get_session(session_id, user_id):
        raise HTTPException(status_code=404, detail="Session not found")


async def handle_summary_request(
    request: QueryRequest,
    repo: SupabaseRepo,
    llm_client,
    persona_payload,
    start_time: float,
) -> QueryResponse:
    """Handle summarization using context memory."""
    from app.clients.redis_cache import redis_cache
    from app.llms.prompts import build_summary_prompt

    settings = get_settings()
    selected_ids = request.filters.get("doc_ids") if request.filters else None
    stmt = (
        select(Document)
        .where(
            Document.session_id == request.session_id,
            Document.user_id == request.user_id,
            Document.status == "processed",
        )
        .order_by(Document.created_at)
    )
    if selected_ids:
        stmt = stmt.where(Document.id.in_(selected_ids))
    result = await repo.session.execute(stmt)
    documents = list(result.scalars().all())
    if selected_ids and {doc.id for doc in documents} != set(selected_ids):
        raise HTTPException(status_code=404, detail="One or more documents were not found")

    if not documents:
        return QueryResponse(
            answer="No ready documents found in this notebook to summarize. Please upload and process a document first.",
            sources=[],
            metadata=QueryMetadata(
                llm_used="none",
                subscription_tier=request.subscription_tier,
                tokens_used=0,
                processing_time_ms=int((time.time() - start_time) * 1000),
                cached=False,
                confidence=0.0,
                general_fallback=True,
            ),
        )

    per_document_budget = max(1, settings.summary_context_chars // len(documents))
    context_parts: list[str] = []
    sources: list[SourceReference] = []
    truncated_any = False
    for document in documents:
        doc_context = await redis_cache.get_document_context(document.id)
        if doc_context:
            full_text = str(doc_context.get("full_text", ""))
        else:
            chunks = await repo.get_all_document_chunks(document.id, request.user_id)
            full_text = "\n\n".join(c.content for c in chunks)
        if not full_text:
            continue
        document_name = _document_display_name(document, doc_context)
        excerpt = full_text[:per_document_budget]
        truncated_any |= len(excerpt) < len(full_text)
        context_parts.append(f"Source document: {document_name}\n\n{excerpt}")
        sources.append(
            SourceReference(doc_id=document.id, doc_name=document_name, excerpt=excerpt[:350])
        )

    if not context_parts:
        return QueryResponse(
            answer="The ready documents in this notebook have no readable content to summarize.",
            sources=[],
            metadata=QueryMetadata(
                llm_used="none",
                subscription_tier=request.subscription_tier,
                tokens_used=0,
                processing_time_ms=int((time.time() - start_time) * 1000),
                cached=False,
            ),
        )

    # Build summary prompt
    system_prompt, user_prompt_template = build_summary_prompt(
        query=request.query,
        summary_type="document",
        persona_config=persona_payload,
    )

    # Fill in the context placeholder in the user prompt template
    coverage_note = (
        f"Coverage note: this summary includes {len(context_parts)} ready document(s) from the current notebook. "
        + (
            "Some source text was truncated to fit the context budget."
            if truncated_any
            else "All readable source text fit the context budget."
        )
    )
    named_context = "\n\n".join(context_parts) + f"\n\n{coverage_note}"
    user_prompt = user_prompt_template.replace("{context}", named_context)

    # Generate summary using _generate directly — grounded_answer() would
    # overwrite our carefully-built summary prompt with the generic Q&A prompt
    answer = await llm_client._generate(
        prompt=user_prompt,
        system_prompt=system_prompt,
    )

    processing_time_ms = int((time.time() - start_time) * 1000)

    return QueryResponse(
        answer=answer,
        sources=sources,
        metadata=QueryMetadata(
            persona_applied=request.persona.persona_id if request.persona else None,
            persona_intensity=request.persona.intensity if request.persona else None,
            llm_used=llm_client.model_name,
            subscription_tier=request.subscription_tier,
            tokens_used=len(answer.split()),
            processing_time_ms=processing_time_ms,
            cached=False,
            confidence=1.0,
        ),
    )


@router.post("/query", response_model=QueryResponse)
async def post_query(
    data: QueryInput,
    user_id: str = Depends(current_user_id),
    session: AsyncSession = Depends(get_session),
) -> QueryResponse:
    request = QueryRequest(**data.model_dump(), user_id=user_id)
    result = await query_rag(request, session)
    session.add(
        ConversationTurn(
            session_id=data.session_id, question=data.query, response=result.model_dump(mode="json")
        )
    )
    await session.commit()
    return result


async def query_rag(
    request: QueryRequest,
    session: AsyncSession,
) -> QueryResponse:
    start_time = time.time()
    settings = get_settings()
    repo = SupabaseRepo(session)
    await _require_owned_session(repo, request.user_id, request.session_id)

    # Check if this is a summary request
    if is_summary_request(request.query):
        llm_client = get_tier_llm_client(request.subscription_tier)
        persona_payload = None
        if request.persona:
            persona = await repo.get_persona(request.persona.persona_id, include_inactive=False)
            if persona:
                persona_payload = build_persona_prompt_config(persona, request.persona.intensity)
        return await handle_summary_request(request, repo, llm_client, persona_payload, start_time)

    cached = await redis_cache.get_cached_query(
        request.user_id,
        request.query,
        request.persona.persona_id if request.persona else None,
        session_id=request.session_id,
        options={
            "filters": request.filters,
            "config": request.config,
            "subscription_tier": request.subscription_tier,
            "external_knowledge": request.enable_external_knowledge,
        },
    )
    if cached:
        cached["cached"] = True
        return QueryResponse(**cached)

    top_k = (
        request.config.get("top_k", settings.default_top_k)
        if request.config
        else settings.default_top_k
    )
    min_score = (
        request.config.get("min_score", settings.min_retrieval_score)
        if request.config
        else settings.min_retrieval_score
    )
    document_ids = request.filters.get("doc_ids") if request.filters else None

    chunks_result = await retrieve_chunks(
        query=request.query,
        user_id=request.user_id,
        session_id=request.session_id,
        repo=repo,
        top_k=top_k,
        min_score=min_score,
        document_ids=document_ids,
    )
    chunks_with_scores = chunks_result.chunks
    if not chunks_with_scores:
        raise HTTPException(status_code=404, detail="No relevant document chunks found")
    low_confidence = chunks_result.low_confidence
    # If low confidence, include debug info in logs for debugging
    if low_confidence and getattr(chunks_result, "debug", None):
        logger.warning("Low confidence retrieval debug: %s", chunks_result.debug)
    top_score = chunks_with_scores[0][1] if chunks_with_scores else None
    confidence = (
        chunks_with_scores[0][0].get("vector_score", top_score) if chunks_with_scores else None
    )

    external_results: list[ExternalSearchResult] = []
    if request.enable_external_knowledge:
        context_chunks = [
            {"doc_name": chunk[0]["metadata"].get("filename", "")} for chunk in chunks_with_scores
        ]
        external_results, _ = await get_external_knowledge(request.query, context_chunks)
    force_general = low_confidence and not external_results

    persona_payload = None
    if request.persona:
        persona = await repo.get_persona(request.persona.persona_id, include_inactive=False)
        if not persona:
            raise HTTPException(
                status_code=404, detail=f"Persona '{request.persona.persona_id}' not found"
            )
        persona_payload = build_persona_prompt_config(persona, request.persona.intensity)

    answer, sources, llm_details, _ = await generate_answer(
        query=request.query,
        chunks=chunks_with_scores,
        subscription_tier=request.subscription_tier,
        persona_config=persona_payload,
        stream=False,
        force_general=force_general,
        external_results=external_results,
    )

    processing_time_ms = int((time.time() - start_time) * 1000)

    metadata = QueryMetadata(
        persona_applied=request.persona.persona_id if request.persona else None,
        persona_intensity=request.persona.intensity if request.persona else None,
        llm_used=llm_details["model"],
        subscription_tier=request.subscription_tier,
        tokens_used=len(answer.split()),
        processing_time_ms=processing_time_ms,
        cached=False,
        confidence=confidence,
        general_fallback=force_general,
    )

    response = QueryResponse(
        answer=answer,
        sources=sources,
        metadata=metadata,
        external_results=external_results,
    )

    await redis_cache.cache_query_result(
        request.user_id,
        request.query,
        request.persona.persona_id if request.persona else None,
        response.model_dump(),
        session_id=request.session_id,
        options={
            "filters": request.filters,
            "config": request.config,
            "subscription_tier": request.subscription_tier,
            "external_knowledge": request.enable_external_knowledge,
        },
    )

    await repo.log_query(
        user_id=request.user_id,
        query=request.query,
        answer=answer,
        sources={"sources": [s.model_dump() for s in sources]},
        persona_id=request.persona.persona_id if request.persona else None,
        llm_provider=llm_details["provider"],
        tokens_used=metadata.tokens_used,
        latency_ms=processing_time_ms,
        cached=False,
    )

    return response


@router.post("/query/stream")
async def query_rag_stream(
    data: QueryInput,
    user_id: str = Depends(current_user_id),
    session: AsyncSession = Depends(get_session),
):
    request = QueryRequest(**data.model_dump(), user_id=user_id)
    settings = get_settings()
    repo = SupabaseRepo(session)
    await _require_owned_session(repo, request.user_id, request.session_id)

    persona_payload = None
    if request.persona:
        persona = await repo.get_persona(request.persona.persona_id, include_inactive=False)
        if not persona:
            raise HTTPException(
                status_code=404, detail=f"Persona '{request.persona.persona_id}' not found"
            )
        persona_payload = build_persona_prompt_config(persona, request.persona.intensity)

    top_k = (
        request.config.get("top_k", settings.default_top_k)
        if request.config
        else settings.default_top_k
    )
    min_score = (
        request.config.get("min_score", settings.min_retrieval_score)
        if request.config
        else settings.min_retrieval_score
    )
    document_ids = request.filters.get("doc_ids") if request.filters else None

    chunks_result = await retrieve_chunks(
        query=request.query,
        user_id=request.user_id,
        session_id=request.session_id,
        repo=repo,
        top_k=top_k,
        min_score=min_score,
        document_ids=document_ids,
    )
    chunks_with_scores = chunks_result.chunks
    if not chunks_with_scores:
        raise HTTPException(status_code=404, detail="No relevant document chunks found")
    low_confidence = chunks_result.low_confidence
    top_score = chunks_with_scores[0][1] if chunks_with_scores else None
    confidence = chunks_with_scores[0][0].get("vector_score", top_score)

    external_results: list[ExternalSearchResult] = []
    if request.enable_external_knowledge:
        context_chunks = [
            {"doc_name": chunk[0]["metadata"].get("filename", "")} for chunk in chunks_with_scores
        ]
        external_results, _ = await get_external_knowledge(request.query, context_chunks)
    force_general = low_confidence and not external_results

    async def event_stream():
        import json

        yield f"data: {json.dumps({'type': 'status', 'message': 'Retrieving context...'})}\n\n"
        yield f"data: {json.dumps({'type': 'retrieval', 'chunks_found': len(chunks_with_scores)})}\n\n"
        if external_results:
            yield f"data: {json.dumps({'type': 'external_search', 'results_count': len(external_results)})}\n\n"
        yield f"data: {json.dumps({'type': 'generation_start'})}\n\n"

        answer, sources, llm_details, _ = await generate_answer(
            query=request.query,
            chunks=chunks_with_scores,
            subscription_tier=request.subscription_tier,
            persona_config=persona_payload,
            stream=True,
            force_general=force_general,
            external_results=external_results,
        )

        async for token in answer:
            yield f"data: {json.dumps({'type': 'token', 'content': token})}\n\n"

        yield f"data: {json.dumps({'type': 'sources', 'sources': [s.model_dump() for s in sources]})}\n\n"
        if external_results:
            yield f"data: {json.dumps({'type': 'external_results', 'results': [r.model_dump() for r in external_results]})}\n\n"
        yield f"data: {json.dumps({'type': 'metadata', 'data': {'llm_used': llm_details['model'], 'subscription_tier': request.subscription_tier, 'persona_applied': request.persona.persona_id if request.persona else None, 'persona_intensity': request.persona.intensity if request.persona else None, 'cached': False, 'confidence': confidence, 'general_fallback': force_general}})}\n\n"
        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
