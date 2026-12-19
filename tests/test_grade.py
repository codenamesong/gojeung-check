"""근거 인용은 모델이 작성한 문자열이 아닌 청크 원문에서 가져온다."""

from __future__ import annotations

from src.llm import LLMClient, ModelT
from src.nodes.grade import GradeItem, GradeResult, grade_evidence
from src.prompts.grade import grading_prompt, source_spans
from src.prompts.judge import judgment_prompt
from src.schemas import Chunk
from src.schemas import PeriodRange


class SpanLLM(LLMClient):
    def __init__(self, span_id: str) -> None:
        self.span_id = span_id

    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        assert schema is GradeResult
        return GradeResult(items=[GradeItem(
            chunk_id="bike", relation="contradicts", span_id=self.span_id,
        )])  # type: ignore[return-value]


class ConflictingSpanLLM(LLMClient):
    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        assert schema is GradeResult
        return GradeResult(items=[
            GradeItem(chunk_id="bike", relation="supports", span_id="s1"),
            GradeItem(chunk_id="bike", relation="contradicts", span_id="s2"),
        ])  # type: ignore[return-value]


def _chunk() -> Chunk:
    text = (
        "平安南道 警務部는 自轉車取締規則을 發布하다. "
        "市街道路에서 2人以上의 同乘을 할 수 없다."
    )
    return Chunk(
        chunk_id="bike", doc_id="bike-doc", title="자전거 단속 규칙",
        text=text, embed_text=text, url=None, source_type="other",
        evidence_type="retrospective", event_date_start="1913-07-04",
        event_date_end="1913-07-04", valid_from=None, valid_to=None,
        published_at=None, region=None, topic=[], license="test",
    )


def test_grade_uses_exact_original_span() -> None:
    chunk = _chunk()
    assert source_spans(chunk)["s2"] == "市街道路에서 2人以上의 同乘을 할 수 없다."
    evidence = grade_evidence("1913년 2인 동승을 허용했다", [chunk], SpanLLM("s2"))
    assert len(evidence) == 1
    assert evidence[0].supports == "contradicts"
    assert evidence[0].quote in chunk.text


def test_grade_discards_unknown_span() -> None:
    assert grade_evidence("1913년 2인 동승을 허용했다", [_chunk()], SpanLLM("없는 ID")) == []


def test_grade_keeps_support_and_contradiction_from_same_chunk() -> None:
    chunk = _chunk()
    evidence = grade_evidence("자전거 규칙이 동승을 허용했다", [chunk], ConflictingSpanLLM())
    assert [item.supports for item in evidence] == ["supports", "contradicts"]
    assert [item.quote for item in evidence] == [source_spans(chunk)["s1"], source_spans(chunk)["s2"]]


def test_grading_prompt_treats_exact_later_date_as_contradiction() -> None:
    prompt = grading_prompt("규정이 1939년 1월 2일 제정되었다", [_chunk()])
    assert "같은 달이어도 날짜 불일치로 contradicts" in prompt
    assert "같은 원문 문장을 날짜와 무관하게 supports로 중복 분류하지 마세요" in prompt
    assert "청크의 event_date_start/event_date_end를 직접 대조" in prompt


def test_grading_prompt_prefers_specific_prohibition_over_rule_announcement() -> None:
    prompt = grading_prompt("규칙이 두 사람 동승을 허용했다", [_chunk()])
    assert "금지 문장을 찾아 contradicts로 분류하세요" in prompt
    assert "공포 사실만 supports로 골라 행위 제한을 누락하지 마세요" in prompt
    assert "청크 하나당 한 관계로 제한하지 마세요" in prompt


def test_prompt_does_not_treat_decision_or_guideline_as_proof_of_execution() -> None:
    prompt = grading_prompt("학교가 실제 농업학교로 전환되었다", [_chunk()])
    assert "계획·결의·허가·지침만 기록하면 실제 시행이나 개인의 실행을 입증한 것으로 보지 마세요" in prompt


def test_judgment_prompt_treats_same_event_later_date_as_anachronism() -> None:
    prompt = judgment_prompt(
        "1916년 1월 2일 교원심득이 발표되었다",
        PeriodRange(start="1916-01", end="1916-01"),
        [],
    )
    assert "동일 사건의 원문이 더 늦은 날짜를 기록하면" in prompt


def test_judgment_prompt_does_not_assume_women_eligibility_from_student_rule() -> None:
    prompt = judgment_prompt(
        "1927년 학생부에 여학생이 참여할 수 있었다",
        PeriodRange(start="1927-02", end="1927-02"),
        [],
    )
    assert "규약에 '학생'이라고만 적혀 있으면 여성 학생의 가입·활동 자격까지 확인된 것으로 단정하지 마세요" in prompt


def test_judgment_prompt_does_not_contradict_a_date_inside_a_broad_period() -> None:
    prompt = judgment_prompt(
        "1938년 봄 국가총동원법이 적용되기 시작했다",
        PeriodRange(start="1938-03", end="1938-05"),
        [],
    )
    assert "원문의 사건일이 그 범위 안에 있으면 날짜 모순이 아닙니다" in prompt
    assert "‘봄에 시작했다’는 표현은 봄 전체에 계속 적용됐다는 뜻이 아니라" in prompt
    assert "이 규칙은 더 늦은 정확한 날짜를 반대 근거로 보는 규칙보다 우선합니다" in prompt
    assert "확인된 날짜 이후라는 조건으로 시기를 좁히세요" in prompt
