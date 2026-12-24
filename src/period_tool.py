"""시놉시스에서 요청한 자료 범위 확인 도구와 모델 호출 흐름."""

from __future__ import annotations

from pydantic import BaseModel

from src.config import load_config
from src.llm import LLMClient


class PeriodToolDecision(BaseModel):
    call_tool: bool
    date: str | None
    reason: str


class ToolFeedback(BaseModel):
    note: str


class PeriodToolReport(BaseModel):
    name: str
    result: str
    context_for_model: str


def check_period_scope(date: str) -> str:
    """입력된 연도·월이 현재 고증 자료의 수록 기간 안인지 확인한다."""
    config = load_config()
    normalized = date.strip()
    if len(normalized) == 4 and normalized.isdigit():
        start, end = f"{normalized}-01", f"{normalized}-12"
    elif len(normalized) == 7 and normalized[4] == "-":
        start = end = normalized
        try:
            month = int(normalized[5:])
        except ValueError:
            return "확인 불가: 날짜 형식이 올바르지 않습니다."
        if not 1 <= month <= 12:
            return "확인 불가: 날짜 형식이 올바르지 않습니다."
    else:
        return "확인 불가: 날짜는 YYYY 또는 YYYY-MM 형식이어야 합니다."
    if end < config.period_start or start > config.period_end:
        return f"범위 밖: {normalized}은(는) 자료 범위 {config.period_start}~{config.period_end}와 겹치지 않습니다."
    if start < config.period_start or end > config.period_end:
        return f"일부만 범위 안: {normalized}은(는) 자료 범위 {config.period_start}~{config.period_end}와 일부 겹칩니다."
    return f"범위 안: {normalized}은(는) 자료 범위 {config.period_start}~{config.period_end}에 포함됩니다."


def run_period_tool(synopsis: str, llm: LLMClient) -> PeriodToolReport | None:
    """모델이 요청한 경우에만 기간 도구를 부르고 결과를 반환한다."""
    decision = llm.generate_structured(
        "사용자 요청에 자료 범위(1910-08~1945-08) 포함 여부를 확인하거나 날짜를 비교해 달라는 요구가 있으면 도구를 호출하세요. "
        "그 요구가 없으면 call_tool=false로 답하세요. 날짜는 시놉시스에 명시된 YYYY 또는 YYYY-MM로 적고 만들어내지 마세요. "
        f"요청: {synopsis}",
        PeriodToolDecision,
    )
    if not decision.call_tool or not decision.date:
        return None
    result = check_period_scope(decision.date)
    context = (
        f"도구 check_period_scope를 호출함. 입력 날짜: {decision.date}. 반환값: {result}. "
        "이 결과를 참고하되 역사적 사실 판정은 검색 근거로만 하세요."
    )
    llm.generate_structured(
        f"기간 확인 도구가 반환한 결과입니다. 다음 시놉시스 점검에 참고할 주의점을 한 문장으로 적으세요. {context}",
        ToolFeedback,
    )
    return PeriodToolReport(name="check_period_scope", result=result, context_for_model=context)
