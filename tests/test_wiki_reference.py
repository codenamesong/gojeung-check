"""위키백과 보조 검색과 출처 정보 전달을 확인한다."""

from __future__ import annotations

import json
from pathlib import Path

from src.api import check
from src.llm import LLMClient, ModelT
from src.nodes.extract import ExtractedClaim, Extraction
from src.nodes.grade import GradeItem, GradeResult
from src.nodes.judge import Judgment
from src.wiki_reference import with_wikipedia


class EmptyPrimary:
    def search(self, query: str, period: object, top_k: int) -> list[object]:
        return []


class WikiLLM(LLMClient):
    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        if schema is Extraction:
            result = Extraction(claims=[ExtractedClaim(
                text="신간회 창립총회가 열렸다", category="정치",
                fictional_exempt=False, assumptions=[],
            )])
        elif schema is GradeResult:
            if '"source_type": "wikipedia"' in prompt:
                import re
                chunk_id = re.search(r'"chunk_id": "([^"]+)"', prompt).group(1)  # type: ignore[union-attr]
                result = GradeResult(items=[GradeItem(
                    chunk_id=chunk_id, relation="supports", span_id="s1",
                )])
            else:
                result = GradeResult(items=[])
        elif schema is Judgment:
            result = Judgment(verdict="possible", reason="보조 자료에 창립총회 기록이 있습니다.",
                              conditions=[], limitations=[], alternatives=[])
        else:
            raise AssertionError(schema)
        return result  # type: ignore[return-value]


def test_wikipedia_is_separate_and_attributed(tmp_path: Path) -> None:
    path = tmp_path / "wikipedia.jsonl"
    path.write_text(json.dumps({
        "title": "신간회", "text": "1927년 신간회 창립총회가 열렸다.",
        "url": "https://ko.wikipedia.org/w/index.php?oldid=123",
        "source_type": "wikipedia", "evidence_type": "retrospective",
        "license": "CC BY-SA 4.0", "attribution": "위키백과 기여자 · 편집 이력",
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    index = with_wikipedia(EmptyPrimary(), path)
    assert index.search("신간회", None, 8) == []
    assert index.search_wikipedia("신간회", 2)[0].chunk.source_type == "wikipedia"
    result = check("1927년 신간회 창립총회가 열렸다", llm=WikiLLM(), index=index)
    evidence = result.claims[0].evidence[0]
    assert evidence.source_type == "wikipedia"
    assert evidence.license == "CC BY-SA 4.0"
    assert evidence.attribution == "위키백과 기여자 · 편집 이력"
    assert evidence.quote == "1927년 신간회 창립총회가 열렸다."
    assert result.claims[0].verdict == "insufficient"


def test_wikipedia_search_ignores_date_and_place_only_matches(tmp_path: Path) -> None:
    path = tmp_path / "wikipedia.jsonl"
    documents = [
        {
            "title": "대한민국 임시정부", "text": "1932년 경성에서 활동한 독립운동 관련 기록.",
            "url": "https://ko.wikipedia.org/wiki/example", "source_type": "wikipedia",
            "evidence_type": "retrospective", "license": "CC BY-SA 4.0",
            "attribution": "위키백과 기여자",
        },
        {
            "title": "조선총독부 통역관", "text": "통역관과 통역생의 직무 기록.",
            "url": "https://ko.wikipedia.org/wiki/interpreter", "source_type": "wikipedia",
            "evidence_type": "retrospective", "license": "CC BY-SA 4.0",
            "attribution": "위키백과 기여자",
        },
    ]
    path.write_text("\n".join(json.dumps(item, ensure_ascii=False) for item in documents) + "\n", encoding="utf-8")
    index = with_wikipedia(EmptyPrimary(), path)
    hits = index.search_wikipedia("1932년 경성 엘리트 통역관 조선총독부", 5)
    assert [hit.chunk.title for hit in hits] == ["조선총독부 통역관"]
