"""P2의 시기 필터와 하이브리드 순위 결합을 검증한다."""

from __future__ import annotations

from pathlib import Path

import chromadb
from chromadb.config import Settings

from src.retrieve import COLLECTION_NAME, build_index, rrf_fuse, search
from src.schemas import Chunk, PeriodRange
from src.nodes.extract import ClaimDraft
from src.search_plan import initial_candidates


def _embed(texts: list[str]) -> list[list[float]]:
    """외부 모델을 호출하지 않는 결정적인 테스트 벡터."""
    return [
        [float("개항" in text), float("학교" in text), float("조약" in text)]
        for text in texts
    ]


def _chunk(chunk_id: str, text: str, **dates: str | None) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        doc_id=chunk_id,
        title="예시",
        text=text,
        embed_text=f"예시\n{text}",
        url=None,
        source_type="other",
        evidence_type="direct_record",
        event_date_start=dates.get("event_date_start"),
        event_date_end=dates.get("event_date_end"),
        valid_from=dates.get("valid_from"),
        valid_to=dates.get("valid_to"),
        published_at=None,
        region=None,
        topic=[],
        license="test",
    )


def _index(tmp_path: Path, chunks: list[Chunk]):
    source = tmp_path / "chunks.jsonl"
    source.write_text(
        "\n".join(chunk.model_dump_json() for chunk in chunks) + "\n",
        encoding="utf-8",
    )
    return build_index(_embed, source, tmp_path / "chroma")


def test_period_filter_changes_same_fact_results(tmp_path: Path) -> None:
    index = _index(
        tmp_path,
        [
            _chunk("old", "개항 조약", event_date_start="1876-02", event_date_end="1876-02"),
            _chunk("new", "개항 조약", event_date_start="1910", event_date_end="1910"),
            _chunk("valid", "개항 조약", valid_from="1890", valid_to="1920"),
        ],
    )
    old = search("개항", PeriodRange(start="1876", end="1876"), index=index)
    new = search("개항", PeriodRange(start="1910", end="1910"), index=index)
    assert {hit.chunk.chunk_id for hit in old} == {"old"}
    assert {hit.chunk.chunk_id for hit in new} == {"new", "valid"}
    assert all(not hit.date_unknown for hit in old + new)


def test_unknown_date_passes_and_is_flagged(tmp_path: Path) -> None:
    index = _index(
        tmp_path,
        [
            _chunk("unknown", "학교 설립"),
            _chunk("dated", "학교 설립", event_date_start="1886"),
        ],
    )
    hits = search("학교", PeriodRange(start="1930-01", end="1930-12"), index=index)
    assert [hit.chunk.chunk_id for hit in hits] == ["unknown"]
    assert hits[0].date_unknown
    assert index.collection.count() == 2
    reopened = chromadb.PersistentClient(
        path=str(tmp_path / "chroma"), settings=Settings(anonymized_telemetry=False)
    )
    assert COLLECTION_NAME in {item.name for item in reopened.list_collections()}


def test_rrf_uses_both_rankings_and_deterministic_ties() -> None:
    fused = rrf_fuse(["a", "b", "c"], ["b", "c", "a"])
    assert [chunk_id for chunk_id, _ in fused] == ["b", "a", "c"]
    assert fused[0][1] == 1 / 62 + 1 / 61
    assert [item[0] for item in rrf_fuse(["b", "a"], ["a", "b"])] == ["a", "b"]


def test_batch_index_resumes_without_reembedding(tmp_path: Path) -> None:
    source = tmp_path / "chunks.jsonl"
    chunks = [
        _chunk(f"c{i}", f"학교 설립 {i}", event_date_start="1930-01")
        for i in range(5)
    ]
    source.write_text(
        "\n".join(chunk.model_dump_json() for chunk in chunks) + "\n", encoding="utf-8"
    )
    batch_lengths: list[int] = []

    def counted_embed(texts: list[str]) -> list[list[float]]:
        batch_lengths.append(len(texts))
        return _embed(texts)

    index = build_index(counted_embed, source, tmp_path / "chroma", batch_size=2)
    assert index.collection.count() == 5
    assert batch_lengths == [2, 2, 1]
    batch_lengths.clear()
    resumed = build_index(counted_embed, source, tmp_path / "chroma", batch_size=2)
    assert resumed.collection.count() == 5
    assert batch_lengths == []


def test_period_filtered_vector_search_keeps_matching_year(tmp_path: Path) -> None:
    index = _index(
        tmp_path,
        [
            _chunk("first", "학교 설립", event_date_start="1911-02"),
            _chunk("second", "학교 설립", event_date_start="1930-04"),
        ],
    )
    hits = search("학교", PeriodRange(start="1930-01", end="1930-12"), index=index)
    assert [hit.chunk.chunk_id for hit in hits] == ["second"]


def test_concepts_use_region_and_lifecycle_records_outside_period(tmp_path: Path) -> None:
    index = _index(tmp_path, [
        _chunk("other", "平壤 學校", event_date_start="1924"),
        _chunk("prior", "京城 學校 폐지", event_date_start="1920"),
        _chunk("later", "京城 學校 설립", event_date_start="1927"),
        _chunk("in", "京城 學校 학생", event_date_start="1924"),
    ])
    draft = ClaimDraft(claim_id="C1", text="1924년 경성에 학교가 존재했다", category="교육", fictional_exempt=False, assumptions=[], search_terms=["학교", "경성"])
    # 문자 표기가 없는 임베딩도 개념 경로가 지역을 함께 확인한다.
    chunks = initial_candidates(index, draft, PeriodRange(start="1924-01", end="1924-12"), 3)
    assert {"later", "prior", "in"} <= {chunk.chunk_id for chunk in chunks}


def test_boundary_search_finds_next_year_hanja_law_name(tmp_path: Path) -> None:
    index = _index(tmp_path, [
        _chunk("law", "小學校令 改正의 件(國民學校令, 勅令 第148號)이 公布되다", event_date_start="1941-02-28"),
    ])
    draft = ClaimDraft(
        claim_id="C1", text="1940년 12월 국민학교령이 이미 공포되었다",
        category="제도", fictional_exempt=False, assumptions=[],
        search_terms=["국민학교령", "공포"],
    )
    chunks = initial_candidates(index, draft, PeriodRange(start="1940-12", end="1940-12"), 8)
    assert "law" in {chunk.chunk_id for chunk in chunks}
