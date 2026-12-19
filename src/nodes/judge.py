"""검증된 근거를 바탕으로 판정 초안을 만든다."""

from __future__ import annotations

from pydantic import BaseModel

from src.llm import LLMClient
from src.prompts.judge import judgment_prompt
from src.schemas import Alternative, Evidence, PeriodRange, Verdict


class Judgment(BaseModel):
    verdict: Verdict
    reason: str
    conditions: list[str]
    limitations: list[str]
    alternatives: list[Alternative]


def judge(claim: str, period: PeriodRange, evidence: list[Evidence], llm: LLMClient) -> Judgment:
    """근거가 0건이면 판정 모델을 호출하지 않고 근거 부족으로 처리한다."""
    if not evidence:
        return Judgment(
            verdict="insufficient", reason="이 주장을 직접 검증할 근거를 찾지 못했습니다.",
            conditions=[], limitations=["현재 검색 자료에서 확인되지 않았습니다."], alternatives=[],
        )
    return llm.generate_structured(judgment_prompt(claim, period, evidence), Judgment)
