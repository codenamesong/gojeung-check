"""SPEC 3장과 6장의 결과 및 청크 스키마."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


Verdict = Literal["possible", "conditional", "anachronism", "insufficient", "clarify", "exempt"]
SourceType = Literal["encyclopedia", "wikipedia", "law", "newspaper", "paper", "other"]
EvidenceType = Literal["legal", "direct_record", "scholarly", "personal", "retrospective"]
Category = Literal["신분제", "제도", "문물", "정치", "교육", "풍속", "경제", "군사", "사건", "생활사", "기타"]


class PeriodRange(BaseModel):
    start: str
    end: str


class Period(PeriodRange):
    precision: Literal["year", "month", "unknown"]


class Evidence(BaseModel):
    doc_id: str
    chunk_id: str
    title: str
    url: str | None
    source_type: SourceType
    evidence_type: EvidenceType
    quote: str
    supports: Literal["supports", "contradicts", "context"]
    event_date: str | None
    license: str | None = None
    attribution: str | None = None


class Alternative(BaseModel):
    text: str
    evidence_chunk_ids: list[str]


class Claim(BaseModel):
    claim_id: str
    text: str
    category: Category
    period: PeriodRange
    verdict: Verdict
    reason: str
    conditions: list[str]
    limitations: list[str]
    evidence: list[Evidence]
    alternatives: list[Alternative]
    check_type: Literal["fact", "plausibility"] = "fact"


class Clarification(BaseModel):
    field: str
    question: str
    why_it_matters: str


class Summary(BaseModel):
    possible: int = Field(ge=0)
    conditional: int = Field(ge=0)
    anachronism: int = Field(ge=0)
    insufficient: int = Field(ge=0)
    clarify: int = Field(ge=0)
    exempt: int = Field(ge=0)


class AssessmentItem(BaseModel):
    claim_id: str
    text: str
    evidence_chunk_ids: list[str]


class CheckResult(BaseModel):
    synopsis: str
    period: Period
    needs_clarification: list[Clarification]
    claims: list[Claim]
    summary: Summary
    overall_assessment: str = ""
    out_of_scope: bool = False
    assessment_items: list[AssessmentItem] = Field(default_factory=list)


class Chunk(BaseModel):
    chunk_id: str
    doc_id: str
    title: str
    text: str
    url: str | None
    source_type: SourceType
    evidence_type: EvidenceType
    event_date_start: str | None
    event_date_end: str | None
    valid_from: str | None
    valid_to: str | None
    published_at: str | None
    region: str | None
    topic: list[str]
    license: str
    attribution: str | None = None
    ocr_reviewed: bool | None = None
    section_title: str | None = None
    embed_text: str
