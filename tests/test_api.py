"""가짜 모델·검색기로 check()가 안전한 결과 스키마를 만드는지 확인한다."""

from __future__ import annotations

from src.api import check
from src.llm import LLMClient, ModelT
from src.nodes.extract import ExtractedClaim, Extraction
from src.nodes.grade import GradeItem, GradeResult
from src.nodes.judge import Judgment
from src.retrieve import SearchHit
from src.schemas import Chunk


class FakeLLM(LLMClient):
    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        if schema is Extraction:
            result = Extraction(claims=[
                ExtractedClaim(text="학교가 설립되었다", category="교육", fictional_exempt=False, assumptions=[]),
                ExtractedClaim(text="시간을 이동한다", category="기타", fictional_exempt=True, assumptions=[]),
            ])
        elif schema is GradeResult:
            result = GradeResult(items=[GradeItem(chunk_id="school", relation="supports", span_id="s1")])
        elif schema is Judgment:
            result = Judgment(verdict="possible", reason="1920년 설립 기록이 있습니다.", conditions=[], limitations=[], alternatives=[])
        else:
            raise AssertionError(schema)
        return result  # type: ignore[return-value]


class FakeIndex:
    def __init__(self) -> None:
        self.calls = 0
        self.chunk = Chunk(
            chunk_id="school", doc_id="doc-school", title="학교 설립 기사",
            text="1920년 학교가 설립되었다.", embed_text="학교 설립 기사\n1920년 학교가 설립되었다.",
            url="https://example.org/school", source_type="newspaper", evidence_type="direct_record",
            event_date_start="1920-01", event_date_end="1920-01", valid_from=None,
            valid_to=None, published_at="1920-01", region=None, topic=["교육"], license="test",
        )

    def search(self, query: str, period: object, top_k: int) -> list[SearchHit]:
        self.calls += 1
        return [SearchHit(chunk=self.chunk, score=1.0, date_unknown=False)]


def test_check_returns_schema_with_evidence_and_exempt() -> None:
    index = FakeIndex()
    result = check("1920년 학교가 설립되고 주인공은 시간을 이동한다", "1920-01", llm=FakeLLM(), index=index)
    assert result.summary.possible == 1 and result.summary.exempt == 1
    assert result.claims[0].evidence[0].quote == "1920년 학교가 설립되었다."
    assert result.claims[1].evidence == []
    assert "전체 2개 설정 중 자료로 뒷받침된 항목 1개" in result.overall_assessment
    assert result.assessment_items[0].evidence_chunk_ids == ["school"]
    assert index.calls == 2  # 설립 주장에 후일 반대 근거 검색을 한 번 더 수행한다.


class InsufficientLLM(FakeLLM):
    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        if schema is Extraction:
            return Extraction(claims=[ExtractedClaim(
                text="1911년 양반과 노비의 사회관계가 가능했다", category="신분제",
                fictional_exempt=False, assumptions=[], search_terms=["양반", "노비"],
            )])  # type: ignore[return-value]
        if schema is GradeResult:
            return GradeResult(items=[])  # type: ignore[return-value]
        return super().generate_structured(prompt, schema)


def test_overall_assessment_does_not_turn_missing_evidence_into_impossibility() -> None:
    result = check("1911년 양반집 딸과 노비 남자의 로맨스", llm=InsufficientLLM(), index=FakeIndex())
    assert result.claims[0].verdict == "insufficient"
    assert "근거 부족은 설정이 불가능하다는 뜻이 아닙니다" in result.overall_assessment


def test_ambiguous_boundary_clarifies_without_search() -> None:
    index = FakeIndex()
    result = check("1910년 학교가 설립되었다", llm=FakeLLM(), index=index)
    assert result.summary.clarify == 1 and result.summary.exempt == 1
    assert result.needs_clarification and index.calls == 0


def test_out_of_scope_returns_before_runtime(monkeypatch) -> None:
    def fail():
        raise AssertionError("범위 밖에서는 모델과 색인을 열지 않아야 한다")
    monkeypatch.setattr("src.api._runtime", fail)
    result = check("1871년의 시대극")
    assert result.out_of_scope and result.claims == []
    assert result.needs_clarification == []
    assert "범위" in result.overall_assessment


class FutureIndex:
    def __init__(self) -> None:
        self.calls: list[object] = []
        self.chunk = Chunk(
            chunk_id="future", doc_id="doc-future", title="신간회 창립총회",
            text="1927년 2월 신간회 창립총회가 열렸다.", embed_text="신간회 창립총회",
            url="https://example.org/future", source_type="other", evidence_type="retrospective",
            event_date_start="1927-02-15", event_date_end="1927-02-15",
            valid_from=None, valid_to=None, published_at=None,
            region=None, topic=["정치"], license="test",
        )

    def search(self, query: str, period: object, top_k: int) -> list[SearchHit]:
        self.calls.append(period)
        return [] if period is not None else [SearchHit(chunk=self.chunk, score=1.0, date_unknown=False)]


class FutureLLM(LLMClient):
    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        if schema is Extraction:
            result = Extraction(claims=[ExtractedClaim(
                text="1926년 2월 신간회 창립총회가 열렸다", category="정치",
                fictional_exempt=False, assumptions=[],
            )])
        elif schema is GradeResult:
            result = GradeResult(items=[GradeItem(
                chunk_id="future", relation="contradicts", span_id="s1"
            )])
        elif schema is Judgment:
            result = Judgment(
                verdict="anachronism", reason="창립총회 기록은 1927년입니다.",
                conditions=[], limitations=[], alternatives=[],
            )
        else:
            raise AssertionError(schema)
        return result  # type: ignore[return-value]


def test_future_founding_record_can_contradict_earlier_claim() -> None:
    index = FutureIndex()
    result = check("1926년 2월 신간회 창립총회가 열렸다", llm=FutureLLM(), index=index)
    assert result.claims[0].verdict == "anachronism"
    assert result.claims[0].evidence[0].chunk_id == "future"
    assert len(index.calls) == 2 and index.calls[0] is not None and index.calls[1] is None
