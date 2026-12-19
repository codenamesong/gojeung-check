"""판정 안전장치가 잘못된 인용과 근거 없는 시대착오를 차단하는지 확인한다."""

from __future__ import annotations

from src.guardrails import verify
from src.schemas import Alternative, Chunk, Claim, Evidence, PeriodRange


def _chunk(chunk_id: str, text: str) -> Chunk:
    return Chunk(
        chunk_id=chunk_id, doc_id=f"doc-{chunk_id}", title="사료", text=text,
        embed_text=text, url=None, source_type="other", evidence_type="retrospective",
        event_date_start="1920", event_date_end="1920", valid_from=None, valid_to=None,
        published_at="1978", region=None, topic=[], license="test",
    )


def _evidence(chunk: Chunk, quote: str, relation: str) -> Evidence:
    return Evidence(
        doc_id=chunk.doc_id, chunk_id=chunk.chunk_id, title=chunk.title, url=None,
        source_type=chunk.source_type, evidence_type=chunk.evidence_type,
        quote=quote, supports=relation, event_date=chunk.event_date_start,
    )


def _claim(verdict: str, evidence: list[Evidence], **kwargs: object) -> Claim:
    return Claim(
        claim_id="C1", text="학교가 있었다", category="교육",
        period=PeriodRange(start="1920", end="1920"), verdict=verdict,
        reason="모델의 설명", conditions=kwargs.get("conditions", []), limitations=[],
        evidence=evidence, alternatives=kwargs.get("alternatives", []),
    )


def test_no_evidence_never_anachronism() -> None:
    checked = verify(_claim("anachronism", []), {})
    assert checked.verdict == "insufficient"


def test_fake_quote_is_removed() -> None:
    chunk = _chunk("a", "1920년 학교가 설립되었다")
    checked = verify(_claim("possible", [_evidence(chunk, "1930년에 폐교", "supports")]), {"a": chunk})
    assert checked.verdict == "insufficient" and checked.evidence == []


def test_anachronism_requires_contradiction() -> None:
    chunk = _chunk("a", "1920년 학교가 설립되었다")
    checked = verify(_claim("anachronism", [_evidence(chunk, "학교가 설립", "supports")]), {"a": chunk})
    assert checked.verdict == "insufficient"


def test_anachronism_in_broad_period_with_supported_date_becomes_conditional() -> None:
    chunk = Chunk(
        **_chunk("a", "1938년 5월 5일 국가총동원법을 조선에 적용했다").model_dump(exclude={"event_date_start", "event_date_end"}),
        event_date_start="1938-05-05", event_date_end="1938-05-05",
    )
    evidence = _evidence(chunk, "국가총동원법을 조선에 적용했다", "supports")
    claim = Claim(
        claim_id="C1", text="1938년 봄 조선에서 국가총동원법 적용이 시작되었다",
        category="제도", period=PeriodRange(start="1938-03", end="1938-05"),
        verdict="anachronism", reason="모델의 설명", conditions=[], limitations=[], evidence=[evidence],
        alternatives=[],
    )
    checked = verify(claim, {"a": chunk})
    assert checked.verdict == "conditional"
    assert checked.conditions == ["원문이 확인한 1938-05-05 이후에 한한다."]


def test_same_event_exact_day_conflict_is_enforced_by_guardrail() -> None:
    chunk = Chunk(
        **_chunk("a", "1916년 1월 4일 교원심득을 발표했다").model_dump(exclude={"event_date_start", "event_date_end"}),
        event_date_start="1916-01-04", event_date_end="1916-01-04",
    )
    evidence = _evidence(chunk, "교원심득을 발표했다", "supports")
    claim = Claim(
        claim_id="C1", text="1916년 1월 2일 교원심득이 발표되었다",
        category="교육", period=PeriodRange(start="1916-01", end="1916-01"),
        verdict="anachronism", reason="모델의 설명", conditions=[], limitations=[], evidence=[evidence],
        alternatives=[],
    )
    checked = verify(claim, {"a": chunk})
    assert checked.verdict == "anachronism"
    assert checked.evidence[0].supports == "contradicts"


def test_exact_day_conflict_requires_same_action() -> None:
    chunk = Chunk(
        **_chunk("a", "1916년 1월 4일 교원심득을 설명했다").model_dump(exclude={"event_date_start", "event_date_end"}),
        event_date_start="1916-01-04", event_date_end="1916-01-04",
    )
    evidence = _evidence(chunk, "교원심득을 설명했다", "supports")
    claim = Claim(
        claim_id="C1", text="1916년 1월 2일 교원심득이 발표되었다",
        category="교육", period=PeriodRange(start="1916-01", end="1916-01"),
        verdict="anachronism", reason="모델의 설명", conditions=[], limitations=[], evidence=[evidence],
        alternatives=[],
    )
    checked = verify(claim, {"a": chunk})
    assert checked.verdict == "insufficient"
    assert checked.evidence[0].supports == "supports"


def test_conflicting_evidence_is_kept_and_bad_alternative_removed() -> None:
    yes = _chunk("yes", "학교가 설립되었다")
    no = _chunk("no", "다른 지역에는 학교가 없었다")
    checked = verify(
        _claim("conditional", [
            _evidence(yes, "학교가 설립", "supports"),
            _evidence(no, "학교가 없었다", "contradicts"),
        ], conditions=["지역에 따라 다름"], alternatives=[Alternative(text="다른 학교", evidence_chunk_ids=["missing"])]),
        {"yes": yes, "no": no},
    )
    assert [item.supports for item in checked.evidence] == ["supports", "contradicts"]
    assert checked.alternatives == []


def test_fiction_is_exempt_and_not_fact_checked() -> None:
    chunk = _chunk("a", "학교가 설립되었다")
    checked = verify(_claim("possible", [_evidence(chunk, "학교가 설립", "supports")]), {"a": chunk}, fictional_exempt=True)
    assert checked.verdict == "exempt" and checked.evidence == []


def test_unmarked_fiction_cannot_be_exempt() -> None:
    checked = verify(_claim("exempt", []), {})
    assert checked.verdict == "insufficient"


def test_conditional_needs_direct_evidence() -> None:
    chunk = _chunk("a", "1920년 학교가 설립되었다")
    claim = _claim("conditional", [_evidence(chunk, chunk.text, "context")], conditions=["허가 필요"])
    assert verify(claim, {"a": chunk}).verdict == "insufficient"


def test_annual_record_does_not_prove_specific_month() -> None:
    chunk = _chunk("a", "금년 말 현재 직원은 100명이다")
    claim = _claim("possible", [_evidence(chunk, chunk.text, "supports")]).model_copy(update={"period": PeriodRange(start="1920-01", end="1920-01")})
    result = verify(claim, {"a": chunk})
    assert result.verdict == "insufficient"
    assert result.evidence[0].supports == "context"


def test_wiki_cannot_overrule_conflicting_archive() -> None:
    yes = _chunk("yes", "학교가 설립되었다").model_copy(update={"source_type": "wikipedia"})
    no = _chunk("no", "학교가 그때 없었다")
    result = verify(_claim("possible", [_evidence(yes, yes.text, "supports"), _evidence(no, no.text, "contradicts")]), {"yes": yes, "no": no})
    assert result.verdict != "possible"
    assert [item.supports for item in result.evidence] == ["supports", "contradicts"]
