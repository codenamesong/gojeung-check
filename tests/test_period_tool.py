"""시기 범위 도구가 모델 선택에 따라 호출되고 결과를 돌려주는지 확인한다."""

from __future__ import annotations

from src.llm import LLMClient, ModelT
from src.period_tool import PeriodToolDecision, ToolFeedback, check_period_scope, run_period_tool


class ToolLLM(LLMClient):
    def __init__(self, call_tool: bool, date: str | None = None) -> None:
        self.call_tool = call_tool
        self.date = date
        self.prompts: list[str] = []

    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        self.prompts.append(prompt)
        if schema is PeriodToolDecision:
            return PeriodToolDecision(call_tool=self.call_tool, date=self.date, reason="요청에 날짜 범위 확인이 있음")  # type: ignore[return-value]
        if schema is ToolFeedback:
            return ToolFeedback(note="범위 확인 결과를 받음")  # type: ignore[return-value]
        raise AssertionError(schema)


def test_period_scope_tool_returns_expected_scope() -> None:
    assert "범위 안" in check_period_scope("1923-05")
    assert "범위 밖" in check_period_scope("1945-09")
    assert "일부만 범위 안" in check_period_scope("1910")


def test_model_can_choose_tool_and_receives_its_result() -> None:
    llm = ToolLLM(True, "1945-09")
    report = run_period_tool("1945년 9월이 자료 범위 안인지 확인해 줘", llm)
    assert report is not None and report.name == "check_period_scope"
    assert "범위 밖" in report.result
    assert "반환값" in llm.prompts[1]
    assert "반환값" in report.context_for_model


def test_model_skips_tool_when_not_needed() -> None:
    llm = ToolLLM(False)
    assert run_period_tool("1923년 형평사 설립 배경을 고증해 줘", llm) is None
    assert len(llm.prompts) == 1
