"""Upstage 임베딩과 Supabase pgvector를 사용하는 역사 자료 검색기."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from dataclasses import dataclass
from typing import Sequence

import asyncpg
from langchain_core.documents import Document
from langchain_postgres import PGEngine, PGVectorStore
from langchain_postgres.v2.hybrid_search_config import HybridSearchConfig, reciprocal_rank_fusion

from src.rag_qa import _embedding_service, _postgres_url, _secret
from src.retrieve import SearchHit, _lower, _period_match, _upper
from src.schemas import Chunk, PeriodRange
from src.term_aliases import VERIFIED_CORE_ALIASES, term_map


TABLE_NAME = "gojeung_history_chunks_v1"
VECTOR_SIZE = 1024
CANDIDATE_POOL = 256
HYBRID_CONFIG = HybridSearchConfig(
    tsv_column="hybrid_search_tsv",
    tsv_lang="pg_catalog.simple",
    fusion_function=reciprocal_rank_fusion,
    fusion_function_parameters={"rrf_k": 60, "fetch_top_k": CANDIDATE_POOL},
)

_cached_index: SupabaseHistoryIndex | None = None
_cached_identity: str | None = None


async def _table_exists(database_url: str) -> bool:
    connection = await asyncpg.connect(database_url, ssl="require", timeout=10)
    try:
        return await connection.fetchval("SELECT to_regclass($1)", f"public.{TABLE_NAME}") is not None
    finally:
        await connection.close()


def _documents_from_results(documents: Sequence[Document], period: PeriodRange | None) -> list[SearchHit]:
    hits: list[SearchHit] = []
    for rank, document in enumerate(documents, 1):
        metadata = dict(document.metadata)
        metadata.pop("_content_sha256", None)
        metadata.pop("_filter_from", None)
        metadata.pop("_filter_to", None)
        chunk = Chunk.model_validate(metadata)
        matches, date_unknown = _period_match(chunk, period)
        if matches:
            hits.append(SearchHit(chunk=chunk, score=1.0 / (60 + rank), date_unknown=date_unknown))
    return hits


@dataclass
class SupabaseHistoryIndex:
    """Supabase의 전용 역사 자료 테이블을 검색한다."""

    store: PGVectorStore

    def search(self, query: str, period: PeriodRange | None = None, top_k: int = 8) -> list[SearchHit]:
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        if not query.strip():
            return []
        kwargs: dict[str, object] = {"k": max(CANDIDATE_POOL, top_k)}
        if period is not None:
            kwargs["filter"] = {
                "$and": [
                    {"_filter_from": {"$lte": _upper(period.end).isoformat()}},
                    {"_filter_to": {"$gte": _lower(period.start).isoformat()}},
                ]
            }
        documents = self.store.similarity_search(query, **kwargs)
        return _documents_from_results(documents, period)[:top_k]

    def search_concepts(
        self,
        groups: Sequence[Sequence[str]],
        period: PeriodRange | None,
        top_k: int,
    ) -> list[SearchHit]:
        aliases = term_map()
        variants = [
            tuple(dict.fromkeys(
                value
                for term in group
                for value in (term, VERIFIED_CORE_ALIASES.get(term), aliases.get(term))
                if value
            ))
            for group in groups
        ]
        if not variants or any(not group for group in variants):
            return []
        query = " ".join(dict.fromkeys(term for group in variants for term in group))
        candidates = self.search(query, period, min(CANDIDATE_POOL, max(top_k * 8, top_k)))
        ranked: list[tuple[int, str, SearchHit]] = []
        for hit in candidates:
            text = hit.chunk.title + " " + hit.chunk.text
            if not all(any(term in text for term in group) for group in variants):
                continue
            score = sum(
                max((4 if term in hit.chunk.title else 0) + min(hit.chunk.text.count(term), 3) for term in group)
                for group in variants
            )
            ranked.append((-score, hit.chunk.chunk_id, hit))
        return [hit for _, _, hit in sorted(ranked)[:top_k]]


def _make_store(engine: PGEngine) -> PGVectorStore:
    return PGVectorStore.create_sync(
        engine=engine,
        table_name=TABLE_NAME,
        embedding_service=_embedding_service(),
        id_column="langchain_id",
        content_column="content",
        embedding_column="embedding",
        metadata_json_column="metadata",
        hybrid_search_config=HYBRID_CONFIG,
    )


def get_historical_index(*, create_if_missing: bool = False) -> SupabaseHistoryIndex:
    """연결된 Supabase의 역사 청크 검색기를 반환한다."""
    global _cached_index, _cached_identity
    raw_url = _secret("SUPABASE_DB_URL")
    if not raw_url:
        raise ValueError("프로젝트 .env 또는 Streamlit Secrets에 SUPABASE_DB_URL을 설정해 주세요.")
    async_url, plain_url = _postgres_url(raw_url)
    identity = hashlib.sha256(plain_url.encode("utf-8")).hexdigest()
    if _cached_index is not None and _cached_identity == identity:
        return _cached_index

    exists = asyncio.run(_table_exists(plain_url))
    engine = PGEngine.from_connection_string(async_url)
    if not exists:
        if not create_if_missing:
            raise FileNotFoundError(
                f"Supabase에 {TABLE_NAME} 테이블이 없습니다. "
                "먼저 `uv run python -m scripts.build_supabase_history_index`를 실행해 주세요."
            )
        engine.init_vectorstore_table(
            table_name=TABLE_NAME,
            vector_size=VECTOR_SIZE,
            id_column="langchain_id",
            content_column="content",
            embedding_column="embedding",
            metadata_json_column="metadata",
            hybrid_search_config=HYBRID_CONFIG,
            store_metadata=True,
        )
    _cached_index = SupabaseHistoryIndex(_make_store(engine))
    _cached_identity = identity
    return _cached_index


def document_for_chunk(chunk: Chunk) -> tuple[Document, str, str]:
    """청크를 Supabase 적재 문서와 결정적 ID로 바꾼다."""
    metadata = chunk.model_dump(mode="json")
    starts = []
    ends = []
    if chunk.event_date_start or chunk.event_date_end:
        event_start = chunk.event_date_start or chunk.event_date_end
        event_end = chunk.event_date_end or chunk.event_date_start
        assert event_start is not None and event_end is not None
        starts.append(_lower(event_start))
        ends.append(_upper(event_end))
    if chunk.valid_from or chunk.valid_to:
        starts.append(_lower(chunk.valid_from) if chunk.valid_from else _lower("0001-01-01"))
        ends.append(_upper(chunk.valid_to) if chunk.valid_to else _upper("9999-12-31"))
    metadata["_filter_from"] = min(starts).isoformat() if starts else "0001-01-01"
    metadata["_filter_to"] = max(ends).isoformat() if ends else "9999-12-31"
    digest = hashlib.sha256(chunk.model_dump_json().encode("utf-8")).hexdigest()
    metadata["_content_sha256"] = digest
    chunk_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"gojeung-history|{chunk.chunk_id}"))
    document = Document(page_content=chunk.embed_text, metadata=metadata)
    return document, chunk_id, digest


def existing_chunk_hashes(
    database_url: str, chunk_ids: Sequence[str] | None = None
) -> dict[str, str | None]:
    """이미 적재된 전용 테이블 청크의 내용 해시를 확인한다."""

    async def read() -> dict[str, str | None]:
        connection = await asyncpg.connect(database_url, ssl="require", timeout=10)
        try:
            query = (
                f"SELECT langchain_id::text AS id, metadata->>'_content_sha256' AS digest "
                f"FROM public.{TABLE_NAME}"
            )
            if chunk_ids is None:
                rows = await connection.fetch(query)
            else:
                rows = await connection.fetch(
                    query + " WHERE langchain_id = ANY($1::uuid[])",
                    [uuid.UUID(chunk_id) for chunk_id in chunk_ids],
                )
            return {str(row["id"]): row["digest"] for row in rows}
        finally:
            await connection.close()

    return asyncio.run(read())
