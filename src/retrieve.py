"""청크 JSONL의 BM25·Chroma 검색 결과를 RRF로 결합한다."""

from __future__ import annotations

import calendar
import gzip
import hashlib
import heapq
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable, Sequence

import chromadb
from chromadb.config import Settings
from rank_bm25 import BM25Okapi

from src.config import load_config
from src.schemas import Chunk, PeriodRange
from src.term_aliases import THESAURUS_NAME, VERIFIED_CORE_ALIASES, hanja_aliases, normalize_hanja, term_map


EmbeddingFunction = Callable[[list[str]], list[list[float]]]
COLLECTION_NAME = "gojeung_chunks"
RRF_K = 60
DEFAULT_BATCH_SIZE = 128
MIN_CANDIDATES = 256
_active_index: HybridIndex | None = None


@dataclass(frozen=True)
class SearchHit:
    chunk: Chunk
    score: float
    date_unknown: bool


def _tokens(text: str) -> list[str]:
    """공백 단어와 단어 내부의 문자 2-gram으로 한국어를 검색한다."""
    words = re.findall(r"[가-힣A-Za-z0-9]+", text.lower())
    return [token for word in words for token in [word, *(word[i : i + 2] for i in range(len(word) - 1))]]


def _lower(value: str) -> date:
    parts = [int(part) for part in value.split("-")]
    return date(parts[0], parts[1] if len(parts) > 1 else 1, parts[2] if len(parts) > 2 else 1)


def _upper(value: str) -> date:
    parts = [int(part) for part in value.split("-")]
    year = parts[0]
    month = parts[1] if len(parts) > 1 else 12
    day = parts[2] if len(parts) > 2 else calendar.monthrange(year, month)[1]
    return date(year, month, day)


def _overlap(start_a: date, end_a: date, start_b: date, end_b: date) -> bool:
    return start_a <= end_b and start_b <= end_a


def _period_match(chunk: Chunk, period: PeriodRange | None) -> tuple[bool, bool]:
    unknown = all(
        value is None
        for value in (chunk.event_date_start, chunk.event_date_end, chunk.valid_from, chunk.valid_to)
    )
    if period is None or unknown:
        return True, unknown
    query_start, query_end = _lower(period.start), _upper(period.end)
    if query_start > query_end:
        raise ValueError("period.start must not be after period.end")
    intervals: list[tuple[date, date]] = []
    if chunk.event_date_start or chunk.event_date_end:
        start = chunk.event_date_start or chunk.event_date_end
        end = chunk.event_date_end or chunk.event_date_start
        assert start is not None and end is not None
        intervals.append((_lower(start), _upper(end)))
    if chunk.valid_from or chunk.valid_to:
        intervals.append(
            (
                _lower(chunk.valid_from) if chunk.valid_from else date.min,
                _upper(chunk.valid_to) if chunk.valid_to else date.max,
            )
        )
    return any(_overlap(query_start, query_end, start, end) for start, end in intervals), False


def rrf_fuse(*rankings: Sequence[str], k: int = RRF_K) -> list[tuple[str, float]]:
    """각 검색 방식의 순위만 사용해 결합하고 동점은 ID로 정렬한다."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(dict.fromkeys(ranking), 1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def _year_bounds(chunk: Chunk) -> tuple[int, int]:
    """Chroma의 거친 연도 필터용 범위를 만들고 실제 겹침은 검색 후 재검사한다."""
    starts = [value for value in (chunk.event_date_start, chunk.valid_from) if value]
    ends = [value for value in (chunk.event_date_end, chunk.valid_to) if value]
    return (
        min(int(value[:4]) for value in starts) if starts else 0,
        max(int(value[:4]) for value in ends) if ends else 9999,
    )


def _source_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass
class HybridIndex:
    chunks: list[Chunk]
    bm25: BM25Okapi
    collection: chromadb.Collection
    embedding_fn: EmbeddingFunction
    candidate_pool: int = MIN_CANDIDATES
    query_embedding_fn: EmbeddingFunction | None = None

    def search_concepts(self, groups: Sequence[Sequence[str]], period: PeriodRange | None, top_k: int) -> list[SearchHit]:
        """개념 그룹 각각의 원문 표기 중 하나 이상이 함께 나타난 자료를 찾는다."""
        aliases = term_map()
        variants = [tuple(dict.fromkeys(value for term in group for value in (term, VERIFIED_CORE_ALIASES.get(term), aliases.get(term)) if value)) for group in groups]
        if not variants or any(not group for group in variants):
            return []
        ranked: list[tuple[float, str, Chunk]] = []
        for chunk in self.chunks:
            if not _period_match(chunk, period)[0]:
                continue
            text = chunk.text + " " + chunk.title
            if not all(any(term in text for term in group) for group in variants):
                continue
            score = sum(max((4 if term in chunk.title else 0) + min(chunk.text.count(term), 3) for term in group) for group in variants)
            ranked.append((-score, chunk.chunk_id, chunk))
        return [SearchHit(chunk, -score, _period_match(chunk, period)[1]) for score, _, chunk in sorted(ranked)[:top_k]]

    def search(
        self, query: str, period: PeriodRange | None = None, top_k: int = 8
    ) -> list[SearchHit]:
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        if not query.strip():
            return []
        by_id = {chunk.chunk_id: chunk for chunk in self.chunks}
        query_tokens = _tokens(query)
        bm25_scores = self.bm25.get_scores(query_tokens)
        candidate_limit = min(len(self.chunks), max(self.candidate_pool, top_k * 8))
        bm25_ids = [
            chunk_id
            for _, chunk_id in heapq.nsmallest(
                candidate_limit,
                (
                    (-float(score), chunk.chunk_id)
                    for chunk, score in zip(self.chunks, bm25_scores, strict=True)
                    if score > 0 and _period_match(chunk, period)[0]
                ),
            )
        ]
        vectors = (self.query_embedding_fn or self.embedding_fn)([query])
        if len(vectors) != 1 or not vectors[0]:
            raise ValueError("embedding_fn must return one non-empty query vector")
        where = None
        if period is not None:
            where = {"$and": [
                {"start_year": {"$lte": int(period.end[:4])}},
                {"end_year": {"$gte": int(period.start[:4])}},
            ]}
        vector_ids = self.collection.query(
            query_embeddings=vectors,
            n_results=candidate_limit,
            include=[],
            where=where,
        )["ids"][0]
        aliases = hanja_aliases(query)
        alias_ids: list[str] = []
        if aliases:
            alias_matches = []
            for chunk in self.chunks:
                if not _period_match(chunk, period)[0]:
                    continue
                title_hits = sum(alias in chunk.title for alias in aliases)
                body_hits = sum(chunk.text.count(alias) for alias in aliases)
                if title_hits or body_hits:
                    alias_matches.append((-(title_hits * 4 + body_hits), chunk.chunk_id))
            alias_ids = [chunk_id for _, chunk_id in sorted(alias_matches)[:candidate_limit]]
        hits: list[SearchHit] = []
        # 정확한 역사 용어 별칭은 한자 혼용 사료에서 핵심이므로 두 번 가중한다.
        for chunk_id, score in rrf_fuse(bm25_ids, vector_ids, alias_ids, alias_ids):
            chunk = by_id[chunk_id]
            matches, unknown = _period_match(chunk, period)
            if matches:
                hits.append(SearchHit(chunk=chunk, score=score, date_unknown=unknown))
            if len(hits) == top_k:
                break
        return hits


def build_index(
    embedding_fn: EmbeddingFunction,
    chunks_path: Path | None = None,
    chroma_dir: Path | None = None,
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    embedding_model: str = "test",
    progress: Callable[[int, int], None] | None = None,
) -> HybridIndex:
    """로컬 청크를 배치로 색인하고 같은 입력의 중단 지점부터 재개한다."""
    global _active_index
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")
    config = load_config()
    source = chunks_path or config.processed_data_dir / "chunks.jsonl"
    target = chroma_dir or config.chroma_dir
    with source.open(encoding="utf-8") as stream:
        chunks = [Chunk.model_validate_json(line) for line in stream if line.strip()]
    if not chunks:
        raise ValueError(f"검색할 청크가 없습니다: {source}")
    ids = [chunk.chunk_id for chunk in chunks]
    if len(set(ids)) != len(ids):
        raise ValueError("중복 chunk_id가 있습니다")
    target.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(target), settings=Settings(anonymized_telemetry=False))
    fingerprint = _source_hash(source)
    existing = {collection.name for collection in client.list_collections()}
    if COLLECTION_NAME in existing:
        collection = client.get_collection(COLLECTION_NAME)
        metadata = collection.metadata or {}
        if metadata.get("source_sha256") != fingerprint or metadata.get("embedding_model") != embedding_model:
            client.delete_collection(COLLECTION_NAME)
            existing.remove(COLLECTION_NAME)
    if COLLECTION_NAME not in existing:
        collection = client.create_collection(
            COLLECTION_NAME,
            metadata={"source_sha256": fingerprint, "embedding_model": embedding_model},
        )
    max_batch_size = client.get_max_batch_size() if hasattr(client, "get_max_batch_size") else batch_size
    safe_batch_size = min(batch_size, max_batch_size)
    # 비슷한 길이끼리 묶어 ONNX 패딩 계산량을 줄인다. 청크 ID는 그대로 유지한다.
    embedding_order = sorted(chunks, key=lambda chunk: (len(chunk.embed_text), chunk.chunk_id))
    for offset in range(0, len(embedding_order), safe_batch_size):
        batch = embedding_order[offset : offset + safe_batch_size]
        batch_ids = [chunk.chunk_id for chunk in batch]
        present = set(collection.get(ids=batch_ids, include=[])["ids"])
        missing = [chunk for chunk in batch if chunk.chunk_id not in present]
        if not missing:
            continue
        vectors = embedding_fn([chunk.embed_text for chunk in missing])
        if len(vectors) != len(missing) or any(not vector for vector in vectors):
            raise ValueError("embedding_fn must return one non-empty vector per chunk")
        if len({len(vector) for vector in vectors}) != 1:
            raise ValueError("embedding vectors must have the same dimension")
        collection.add(
            ids=[chunk.chunk_id for chunk in missing],
            documents=[chunk.embed_text for chunk in missing],
            embeddings=vectors,
            metadatas=[dict(zip(("start_year", "end_year"), _year_bounds(chunk))) for chunk in missing],
        )
        if progress is not None and (
            offset // safe_batch_size % 16 == 0 or offset + safe_batch_size >= len(chunks)
        ):
            progress(collection.count(), len(chunks))
    thesaurus = config.raw_data_dir / THESAURUS_NAME
    term_fingerprint = _source_hash(thesaurus)[:12] if thesaurus.is_file() else "no_terms"
    bm25_cache = target / f"bm25_hangul_v1_{fingerprint[:12]}_{term_fingerprint}.json.gz"
    if bm25_cache.is_file():
        with gzip.open(bm25_cache, "rt", encoding="utf-8") as stream:
            state = json.load(stream)
        bm25 = object.__new__(BM25Okapi)
        bm25.__dict__.update(state)
    else:
        bm25 = BM25Okapi([_tokens(normalize_hanja(chunk.embed_text)) or [""] for chunk in chunks])
        temporary = bm25_cache.with_suffix(".tmp")
        with gzip.open(temporary, "wt", encoding="utf-8") as stream:
            json.dump(bm25.__dict__, stream, ensure_ascii=False)
        temporary.replace(bm25_cache)
    _active_index = HybridIndex(
        chunks,
        bm25,
        collection,
        embedding_fn,
        query_embedding_fn=getattr(embedding_fn, "embed_query", None),
    )
    return _active_index


def search(
    query: str,
    period: PeriodRange | None = None,
    top_k: int = 8,
    *,
    index: HybridIndex | None = None,
) -> list[SearchHit]:
    """명시적으로 전달하거나 현재 프로세스에서 생성한 인덱스를 검색한다."""
    selected = index or _active_index
    if selected is None:
        raise RuntimeError("먼저 build_index()로 검색 인덱스를 만드세요")
    return selected.search(query, period, top_k)
