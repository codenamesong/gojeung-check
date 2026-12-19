"""로컬 문서 청킹의 길이, 결정성, 메타데이터를 확인한다."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from src.ingest import build_chunks, chunk_document


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "raw"


def test_build_chunks_preserves_metadata_and_handles_bad_date(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        chunks = build_chunks(FIXTURE_DIR, tmp_path / "chunks.jsonl")
    assert len(chunks) >= 3
    first = next(chunk for chunk in chunks if chunk.title == "예시 문서 A")
    assert first.url == "https://example.org/a"
    assert first.license == "example-license"
    assert first.attribution == "예시 출처 A"
    assert first.event_date_start == "1894-07"
    assert first.topic == ["제도"]
    ocr_chunk = chunk_document(
        tmp_path / "ocr.jsonl",
        {"title": "OCR 표본", "text": "원문 대조 전", "ocr_reviewed": False},
    )[0]
    assert ocr_chunk.ocr_reviewed is False
    second = next(chunk for chunk in chunks if chunk.title == "예시 문서 B")
    assert second.event_date_start is None
    assert "잘못된 날짜를 null로 처리" in caplog.text


def test_chunk_length_and_heading(tmp_path: Path) -> None:
    paragraph = "가" * 260 + "."
    document = {"title": "긴 예시", "text": "# 첫 절\n\n" + "\n\n".join([paragraph] * 5)}
    chunks = chunk_document(tmp_path / "long.jsonl", document)
    assert len(chunks) >= 2
    assert all(len(chunk.text) <= 800 for chunk in chunks)
    assert all(chunk.section_title == "첫 절" for chunk in chunks)
    assert all(chunk.embed_text.startswith("긴 예시\n첫 절\n") for chunk in chunks)


def test_chunk_ids_are_deterministic(tmp_path: Path) -> None:
    first = build_chunks(FIXTURE_DIR, tmp_path / "first.jsonl")
    second = build_chunks(FIXTURE_DIR, tmp_path / "second.jsonl")
    assert [(chunk.chunk_id, chunk.text) for chunk in first] == [
        (chunk.chunk_id, chunk.text) for chunk in second
    ]
    assert [json.loads(line)["chunk_id"] for line in (tmp_path / "first.jsonl").read_text(encoding="utf-8").splitlines()] == [
        chunk.chunk_id for chunk in first
    ]


def test_long_unbroken_text_chunks_are_original_substrings(tmp_path: Path) -> None:
    original = " ".join(f"慶尙 尙州 {index}" for index in range(250))
    chunks = chunk_document(tmp_path / "table.jsonl", {"title": "조사표", "text": original})
    normalized = " ".join(original.split())

    assert len(chunks) > 2
    assert all(" ".join(chunk.text.split()) in normalized for chunk in chunks)
    assert all(len(chunk.text) <= 800 for chunk in chunks)


def test_empty_raw_directory_cannot_create_an_index_source(tmp_path: Path) -> None:
    raw_dir = tmp_path / "empty"
    raw_dir.mkdir()
    output_path = tmp_path / "chunks.jsonl"
    with pytest.raises(ValueError, match="청킹할 원문이 없습니다"):
        build_chunks(raw_dir, output_path)
    assert not output_path.exists()
