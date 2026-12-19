"""직접 근거가 8위 밖에 있을 때 한 번만 검색 범위를 넓힌다."""

from __future__ import annotations

from src.api import check
from src.llm import LLMClient, ModelT
from src.nodes.extract import ExtractedClaim, Extraction
from src.nodes.grade import GradeItem, GradeResult
from src.nodes.judge import Judgment
from src.retrieve import SearchHit
from src.schemas import Chunk


def _chunk(number: int) -> Chunk:
    direct = number == 9
    text = "1911년 도자기 주식회사 설립 신청 기록이 있다." if direct else f"1911년 다른 경제 기록 {number}."
    return Chunk(
        chunk_id=f"rank-{number}", doc_id=f"doc-{number}", title=f"자료 {number}",
        text=text, embed_text=text, url=None, source_type="other",
        evidence_type="retrospective", event_date_start="1911-01",
        event_date_end="1911-01", valid_from=None, valid_to=None,
        published_at=None, region=None, topic=[], license="test",
    )


class RankedIndex:
    def __init__(self) -> None:
        self.calls: list[int] = []
        self.chunks = [_chunk(number) for number in range(1, 10)]

    def search(self, query: str, period: object, top_k: int) -> list[SearchHit]:
        if period is None:
            return []
        self.calls.append(top_k)
        return [SearchHit(chunk=chunk, score=1.0, date_unknown=False) for chunk in self.chunks[:top_k]]


class RankedLLM(LLMClient):
    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        if schema is Extraction:
            result = Extraction(claims=[ExtractedClaim(
                text="도자기 회사를 설립 신청했다", category="경제",
                fictional_exempt=False, assumptions=[],
                search_terms=["도자기 회사", "설립 신청"],
            )])
        elif schema is GradeResult:
            if '"chunk_id": "rank-9"' in prompt:
                result = GradeResult(items=[GradeItem(
                    chunk_id="rank-9", relation="supports", span_id="s1",
                )])
            else:
                result = GradeResult(items=[GradeItem(
                    chunk_id="rank-1", relation="context", span_id="s1",
                )])
        elif schema is Judgment:
            result = Judgment(verdict="possible", reason="설립 신청 기록이 있습니다.",
                              conditions=[], limitations=[], alternatives=[])
        else:
            raise AssertionError(schema)
        return result  # type: ignore[return-value]


def test_expands_when_first_eight_have_no_direct_evidence() -> None:
    index = RankedIndex()
    result = check("1911년 1월 도자기 회사를 설립 신청했다", llm=RankedLLM(), index=index)
    assert index.calls[0] == 8 and all(k == 12 for k in index.calls[1:])
    assert len(index.calls) <= 3
    assert result.claims[0].verdict == "possible"
    assert {item.chunk_id for item in result.claims[0].evidence} == {"rank-1", "rank-9"}
    assert result.claims[0].evidence[-1].quote == index.chunks[8].text
