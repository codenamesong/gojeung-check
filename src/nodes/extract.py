"""시놉시스에서 주장과 허구 설정을 분리한다."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from src.llm import LLMClient
from src.prompts.extract import extraction_prompt
from src.schemas import Category


class ExtractedClaim(BaseModel):
    text: str
    category: Category
    fictional_exempt: bool
    assumptions: list[str]
    search_terms: list[str] = Field(default_factory=list)
    check_type: Literal["fact", "plausibility"] = "fact"


class ClaimDraft(ExtractedClaim):
    claim_id: str


class Extraction(BaseModel):
    claims: list[ExtractedClaim]


def extract_claims(synopsis: str, llm: LLMClient, tool_context: str | None = None) -> list[ClaimDraft]:
    """LLM 구조화 결과를 받아 ID를 입력 순서대로 다시 부여한다."""
    if not synopsis.strip():
        raise ValueError("synopsis must not be empty")
    result = llm.generate_structured(extraction_prompt(synopsis, tool_context), Extraction)
    unique: dict[tuple[str, bool], ExtractedClaim] = {}
    for claim in result.claims:
        key = (re.sub(r"[\s.!?]+", "", claim.text), claim.fictional_exempt)
        if key not in unique:
            unique[key] = claim
    return [ClaimDraft(claim_id=f"C{i}", **claim.model_dump()) for i, claim in enumerate(unique.values(), 1)]
