from src.history_tutor import (
    HistorySearchChoice,
    TutorAnswer,
    answer_history_question,
    search_history_sources,
)
from src.llm import LLMClient, ModelT
from src.retrieve import SearchHit
from src.schemas import Chunk, PeriodRange


class FakeIndex:
    def __init__(self) -> None:
        self.calls: list[tuple[str, PeriodRange, int]] = []
        self.hit = SearchHit(
            chunk=Chunk(
                chunk_id="u-001",
                doc_id="doc-yugwansun",
                title="이달의 독립운동가 유관순 (2019년 01월)",
                text="유관순은 1919년 아우내 장터 만세운동에 참여했다.",
                embed_text="유관순 아우내 장터 만세운동",
                url="https://example.org/source",
                source_type="other",
                evidence_type="retrospective",
                event_date_start=None,
                event_date_end=None,
                valid_from=None,
                valid_to=None,
                published_at="2019-01",
                region=None,
                topic=["3.1운동"],
                license="이용허락범위 제한 없음",
                attribution="국가보훈부 공훈전자사료관",
            ),
            score=1.0,
            date_unknown=True,
        )

    def search(self, query: str, period: PeriodRange, top_k: int) -> list[SearchHit]:
        self.calls.append((query, period, top_k))
        return [self.hit]


class FakeLLM(LLMClient):
    def __init__(self, call_tool: bool) -> None:
        self.call_tool = call_tool
        self.prompts: list[str] = []

    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        self.prompts.append(prompt)
        if schema is HistorySearchChoice:
            value = HistorySearchChoice(
                call_tool=self.call_tool,
                query="유관순 아우내 장터 만세운동" if self.call_tool else None,
                reason="역사 사실 확인" if self.call_tool else "학습 방법 요청",
            )
        elif schema is TutorAnswer:
            value = TutorAnswer(answer="유관순은 아우내 장터 만세운동에 참여했습니다.", source_chunk_ids=["u-001"] if self.call_tool else [])
        else:
            raise AssertionError(schema)
        return value  # type: ignore[return-value]


def test_history_question_calls_tool_and_returns_its_result_to_model() -> None:
    llm = FakeLLM(call_tool=True)
    index = FakeIndex()

    turn = answer_history_question("유관순은 어떤 만세운동에 참여했어?", llm, index)

    assert turn.tool_report is not None
    assert turn.tool_report.name == "search_history_sources"
    assert turn.sources == [index.hit]
    assert "1910-08" in llm.prompts[1] or index.calls[0][1].start == "1910-08"
    assert "아우내 장터 만세운동에 참여했다" in llm.prompts[1]


def test_study_planning_request_skips_history_tool() -> None:
    llm = FakeLLM(call_tool=False)
    index = FakeIndex()

    turn = answer_history_question("일제강점기 복습 계획을 3일로 짜 줘", llm, index)

    assert turn.tool_report is None
    assert turn.sources == []
    assert index.calls == []
    assert len(llm.prompts) == 2


def test_search_history_sources_uses_colonial_period_filter() -> None:
    index = FakeIndex()

    report = search_history_sources(index, "  유관순 만세운동  ", top_k=3)

    assert report.name == "search_history_sources"
    assert report.query == "유관순 만세운동"
    assert index.calls[0] == ("유관순 만세운동", PeriodRange(start="1910-08", end="1945-08"), 3)
