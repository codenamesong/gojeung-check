"""검색된 청크와 주장의 관계를 구조화 출력으로 평가한다."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from src.llm import LLMClient
from src.prompts.grade import grading_prompt, source_spans
from src.schemas import Chunk, Evidence


class GradeItem(BaseModel):
    chunk_id: str
    relation: Literal["supports", "contradicts", "context", "irrelevant"]
    span_id: str


class GradeResult(BaseModel):
    items: list[GradeItem]


def grade_evidence(claim: str, chunks: list[Chunk], llm: LLMClient) -> list[Evidence]:
    """모델의 청크·문장 ID와 관계를 받아 원문 인용을 코드에서 붙인다."""
    if not chunks:
        return []
    result = llm.generate_structured(grading_prompt(claim, chunks), GradeResult)
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    evidence: list[Evidence] = []
    seen: set[tuple[str, str, str]] = set()
    for item in result.items:
        key = (item.chunk_id, item.relation, item.span_id)
        if key in seen or item.chunk_id not in by_id or item.relation == "irrelevant":
            continue
        chunk = by_id[item.chunk_id]
        quote = source_spans(chunk).get(item.span_id)
        if not quote:
            continue
        seen.add(key)
        evidence.append(Evidence(
            doc_id=chunk.doc_id,
            chunk_id=chunk.chunk_id,
            title=chunk.title,
            url=chunk.url,
            source_type=chunk.source_type,
            evidence_type=chunk.evidence_type,
            quote=quote,
            supports=item.relation,
            event_date=chunk.event_date_start,
            license=chunk.license,
            attribution=chunk.attribution,
        ))
    return evidence
