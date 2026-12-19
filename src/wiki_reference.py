"""사용자가 선택한 위키백과 문서를 사료 검색과 분리해 보조 검색한다."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from rank_bm25 import BM25Okapi

from src.ingest import chunk_document
from src.people_reference import PeopleReference
from src.retrieve import SearchHit, _tokens
from src.schemas import Chunk, PeriodRange


_NON_TOPICAL_TERMS = {"년", "월", "일", "경성", "서울", "평양", "부산", "대구", "인천", "조선", "동안", "에서", "으로", "당시"}


def _topic_terms(text: str) -> set[str]:
    terms = set(re.findall(r"[가-힣]{2,}", text))
    normalized = {
        re.sub(r"(?:에서|에게|으로|로서|은|는|이|가|을|를|의|와|과|도|만|에)$", "", term)
        for term in terms
    }
    return {term for term in normalized if len(term) >= 2 and term not in _NON_TOPICAL_TERMS}


@dataclass
class ReferenceIndex:
    primary: object
    chunks: list[Chunk]
    bm25: BM25Okapi | None
    people: PeopleReference | None = None

    def search(self, query: str, period: PeriodRange | None, top_k: int) -> list[SearchHit]:
        return self.primary.search(query, period, top_k)  # type: ignore[attr-defined]

    def search_concepts(self, groups: list[list[str]], period: PeriodRange | None, top_k: int) -> list[SearchHit]:
        search = getattr(self.primary, "search_concepts", None)
        return search(groups, period, top_k) if search else []

    def search_people(self, terms: list[str], period: PeriodRange | None, top_k: int = 2) -> list[Chunk]:
        return self.people.search(terms, period, top_k) if self.people else []

    def search_wikipedia(self, query: str, top_k: int = 2) -> list[SearchHit]:
        if not self.bm25 or not query.strip():
            return []
        query_tokens = set(_tokens(query))
        query_terms = _topic_terms(query)
        if not query_terms:
            return []
        scores = self.bm25.get_scores(list(query_tokens))
        ranked = sorted(
            (
                (max(float(score), 0.0) + len(query_tokens.intersection(_tokens(chunk.embed_text))), chunk)
                for score, chunk in zip(scores, self.chunks, strict=True)
                if any(
                    query_term == candidate_term
                    or (len(query_term) >= 3 and query_term in candidate_term)
                    or (len(candidate_term) >= 3 and candidate_term in query_term)
                    for query_term in query_terms
                    for candidate_term in _topic_terms(chunk.embed_text)
                )
            ),
            key=lambda pair: (-pair[0], pair[1].chunk_id),
        )
        return [SearchHit(chunk=chunk, score=score, date_unknown=True) for score, chunk in ranked[:top_k]]


def with_wikipedia(primary: object, path: Path, people_path: Path | None = None) -> ReferenceIndex:
    chunks: list[Chunk] = []
    if path.is_file():
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                document = json.loads(line)
                if document.get("source_type") != "wikipedia":
                    raise ValueError("보조 자료에는 위키백과 문서만 넣을 수 있습니다")
                chunks.extend(chunk_document(path, document))
    bm25 = BM25Okapi([_tokens(chunk.embed_text) for chunk in chunks]) if chunks else None
    people = PeopleReference(people_path.resolve()) if people_path and people_path.is_file() else None
    return ReferenceIndex(primary=primary, chunks=chunks, bm25=bm25, people=people)
