"""일제강점기 한국사 학습 질문에 답하고 필요할 때 역사 자료를 검색한다."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field

from src.llm import LLMClient
from src.retrieve import SearchHit
from src.schemas import PeriodRange


TUTOR_PERIOD = PeriodRange(start="1910-08", end="1945-08")


class HistorySearchChoice(BaseModel):
    """역사 자료 검색 도구를 부를지와 검색어를 정한다."""

    call_tool: bool = Field(description="역사 사실을 확인하기 위해 자료 검색이 필요하면 true")
    query: str | None = Field(description="도구에 전달할 검색어. 호출하지 않으면 null")
    reason: str = Field(description="도구 호출 여부를 정한 이유")


class TutorAnswer(BaseModel):
    """사용자에게 보여 줄 학습 답변과 참고 청크 ID를 반환한다."""

    answer: str
    source_chunk_ids: list[str]


@dataclass(frozen=True)
class HistoryToolReport:
    """도구 호출 이름, 검색어, 원문 결과를 화면에 보여 준다."""

    name: str
    query: str
    hits: list[SearchHit]


@dataclass(frozen=True)
class TutorTurn:
    """학습 도우미의 답변과 도구 실행 결과."""

    answer: str
    sources: list[SearchHit]
    tool_report: HistoryToolReport | None


def search_history_sources(index: object, query: str, top_k: int = 5) -> HistoryToolReport:
    """일제강점기 한국사 질문에 필요한 자료를 1910년 8월부터 1945년 8월까지 검색한다."""
    if not query.strip():
        return HistoryToolReport(name="search_history_sources", query=query, hits=[])
    search = getattr(index, "search", None)
    if not callable(search):
        raise TypeError("history index must provide search(query, period, top_k)")
    hits = search(query.strip(), TUTOR_PERIOD, top_k)
    return HistoryToolReport(name="search_history_sources", query=query.strip(), hits=hits)


def _format_tool_result(report: HistoryToolReport) -> str:
    if not report.hits:
        return "검색된 역사 자료가 없습니다."
    return "\n\n".join(
        f"[{hit.chunk.chunk_id}] {hit.chunk.title}\n{hit.chunk.text}\n출처: {hit.chunk.url or hit.chunk.attribution or '출처 정보 없음'}"
        for hit in report.hits
    )


def answer_history_question(question: str, llm: LLMClient, index: object | None = None) -> TutorTurn:
    """질문에 따라 검색 도구를 선택하고, 결과를 모델에 돌려줘 학습 답변을 만든다."""
    normalized_question = question.strip()
    if not normalized_question:
        raise ValueError("question must not be empty")

    choice = llm.generate_structured(
        "당신은 일제강점기 한국사 학습 도우미입니다. 사용자의 요청을 보고 자료 검색 도구가 필요한지 정하세요. "
        "역사 인물, 사건, 날짜, 단체, 제도, 활동에 관한 사실 질문이면 search_history_sources를 호출하고, "
        "질문의 핵심 표현을 포함한 짧은 검색어를 만드세요. 인사, 공부 계획, 암기법, 사용자가 준 글의 형식 정리처럼 "
        "역사 사실을 새로 확인할 필요가 없는 요청이면 도구를 부르지 마세요. 검색어를 지어내지 마세요.\n"
        f"사용자 요청: {normalized_question}",
        HistorySearchChoice,
    )

    report: HistoryToolReport | None = None
    if choice.call_tool and choice.query and choice.query.strip():
        if index is None:
            from src.supabase_history import get_historical_index

            index = get_historical_index()
        report = search_history_sources(index, choice.query)

    tool_result = _format_tool_result(report) if report else "도구를 호출하지 않았습니다."
    response = llm.generate_structured(
        "당신은 일제강점기 한국사 학습 도우미입니다. 한국어로 직접적이고 이해하기 쉽게 답하세요. "
        "역사 사실 질문은 아래 검색 결과에서 확인되는 내용만 사실로 설명하세요. 검색 결과가 없거나 부족하면 "
        "그 점을 분명히 말하고 지어내지 마세요. 공부 계획, 암기법, 일반적인 학습 도움 요청은 검색 없이 도와도 됩니다. "
        "검색 결과를 사용했다면 실제로 답변에 근거가 된 청크 ID만 source_chunk_ids에 넣으세요. 검색하지 않았으면 빈 목록을 반환하세요.\n"
        f"사용자 질문: {normalized_question}\n도구 결과:\n{tool_result}",
        TutorAnswer,
    )
    available = {hit.chunk.chunk_id: hit for hit in (report.hits if report else [])}
    sources = [available[chunk_id] for chunk_id in dict.fromkeys(response.source_chunk_ids) if chunk_id in available]
    return TutorTurn(answer=response.answer, sources=sources, tool_report=report)
