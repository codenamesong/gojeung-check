"""P3의 주장 분리와 시기 되묻기를 외부 LLM 없이 검증한다."""

from __future__ import annotations

from pydantic import BaseModel

from src.llm import LLMClient, ModelT
from src.nodes.extract import ExtractedClaim, Extraction, extract_claims
from src.nodes.period import resolve_period
from src.prompts.extract import extraction_prompt


class FakeLLM(LLMClient):
    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        assert "expected_verdict" not in prompt
        assert "rationale_draft" not in prompt
        assert "타임슬립" in prompt
        result = Extraction(claims=[
            ExtractedClaim(text="주인공이 노비 신분이다", category="신분제", fictional_exempt=False, assumptions=[]),
            ExtractedClaim(text="양반집 딸과 연애한다", category="풍속", fictional_exempt=False, assumptions=["당사자가 성인이다"]),
            ExtractedClaim(text="시간을 이동한다", category="기타", fictional_exempt=True, assumptions=[]),
        ])
        assert issubclass(schema, BaseModel)
        return result  # type: ignore[return-value]


def test_extract_separates_fiction_and_assumptions() -> None:
    claims = extract_claims("1910년 노비가 양반집 딸과 연애하다 타임슬립한다", FakeLLM())
    assert [claim.claim_id for claim in claims] == ["C1", "C2", "C3"]
    assert claims[2].fictional_exempt
    assert claims[1].assumptions == ["당사자가 성인이다"]


def test_extraction_prompt_preserves_explicit_fantasy_claims() -> None:
    prompt = extraction_prompt("1931년 배달원이 초능력을 얻는다")
    assert "허구 장치를 누락하지 마세요" in prompt
    assert "죽은 사람이 전화선 너머로 말을 건다" in prompt


def test_extraction_prompt_targets_historical_setting_not_fictional_person() -> None:
    prompt = extraction_prompt("1911년 양반집 딸과 그 집의 노비 남자가 사랑한다")
    assert "실재 증명" in prompt
    assert "법적 지위" in prompt
    assert "사회 관행" in prompt
    assert "가상 주인공이나 가상 인물의 존재 자체" in prompt
    assert "search_terms" in prompt
    assert "배경 법령·기관 존재와 그 사건의 구체적 결과를 별도 claim으로 중복 추출하지 마세요" in prompt


def test_extracted_claim_has_search_terms_field() -> None:
    claim = ExtractedClaim(
        text="1932년 조선총독부에 통역관 직무가 존재했다",
        category="제도", fictional_exempt=False, assumptions=[],
        search_terms=["통역관", "通譯官", "조선총독부"],
    )
    assert claim.search_terms == ["통역관", "通譯官", "조선총독부"]


def test_period_boundary_and_clear_month() -> None:
    period, questions = resolve_period("1910년 양반집의 주인공")
    assert period.start == "1910-01" and period.end == "1910-12"
    assert [item.field for item in questions] == ["month"]
    period, questions = resolve_period("시놉시스", "1919-03")
    assert (period.start, period.end, period.precision) == ("1919-03", "1919-03", "month")
    assert questions == []
    _, questions = resolve_period("1945년 8월 서울")
    assert [item.field for item in questions] == ["day"]
    _, questions = resolve_period("1945년 8월 15일 서울")
    assert questions == []
    _, questions = resolve_period("1910년 8월 29일 조약 공포")
    assert questions == []


def test_unknown_period_requests_year() -> None:
    period, questions = resolve_period("어느 봄날의 이야기")
    assert period.precision == "unknown"
    assert questions[0].field == "period"


def test_unspecified_organization_requests_name() -> None:
    _, questions = resolve_period("1923년 5월 진주에서 어느 단체의 창립 행사에 참석한다")
    assert [item.field for item in questions] == ["organization"]


def test_two_digit_month_is_not_read_as_january() -> None:
    period, questions = resolve_period("1926년 11월 경성방송국 창립총회")
    assert period.start == period.end == "1926-11"
    assert questions == []
    period, questions = resolve_period("1941년 12월 임시정부 성명")
    assert period.start == period.end == "1941-12"
    assert questions == []


def test_season_is_resolved_to_month_range() -> None:
    period, questions = resolve_period("1938년 봄 국가총동원법을 적용한다")
    assert (period.start, period.end, period.precision) == ("1938-03", "1938-05", "month")
    assert questions == []
    period, questions = resolve_period("1927년 여름 신간회 활동")
    assert (period.start, period.end) == ("1927-06", "1927-08")
    assert questions == []
    period, questions = resolve_period("1930년 가을 노동 운동")
    assert (period.start, period.end) == ("1930-09", "1930-11")
    assert questions == []


def test_winter_requests_month_without_guessing() -> None:
    period, questions = resolve_period("1938년 겨울의 이야기")
    assert period.precision == "year"
    assert any(item.field == "month" for item in questions)


def test_decade_and_non_date_numbers() -> None:
    period, questions = resolve_period("1930년대 경성, 16부작 드라마")
    assert (period.start, period.end, questions) == ("1930-01", "1939-12", [])
    period, questions = resolve_period("1932년 2부작 드라마")
    assert (period.start, period.end, questions) == ("1932-01", "1932-12", [])
