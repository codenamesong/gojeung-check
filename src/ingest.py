"""data/raw의 로컬 문서를 읽어 결정적인 청크 JSONL로 변환한다."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import date
from pathlib import Path
from typing import Any, Iterator

from src.config import load_config
from src.schemas import Chunk


LOGGER = logging.getLogger(__name__)
DATE_RE = re.compile(r"^\d{4}(?:-\d{2}(?:-\d{2})?)?$")
DATE_FIELDS = ("event_date_start", "event_date_end", "valid_from", "valid_to", "published_at")
MAX_CHARS = 800
OVERLAP_CHARS = 80


def _date_or_none(value: Any, field: str, source: Path) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        LOGGER.warning("잘못된 날짜를 null로 처리: %s %s=%r", source.name, field, value)
        return None
    try:
        parts = [int(part) for part in value.split("-")]
        date(parts[0], parts[1] if len(parts) > 1 else 1, parts[2] if len(parts) > 2 else 1)
    except ValueError:
        LOGGER.warning("잘못된 날짜를 null로 처리: %s %s=%r", source.name, field, value)
        return None
    return value


def load_documents(raw_dir: Path) -> Iterator[tuple[Path, dict[str, Any]]]:
    """로컬 JSONL 및 TXT만 읽는다. 네트워크 수집은 하지 않는다."""
    for path in sorted(raw_dir.glob("*")):
        if path.suffix == ".jsonl":
            with path.open(encoding="utf-8") as stream:
                for line_number, line in enumerate(stream, 1):
                    if not line.strip():
                        continue
                    try:
                        document = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise ValueError(f"{path}:{line_number}: invalid JSON") from exc
                    if not isinstance(document, dict):
                        raise ValueError(f"{path}:{line_number}: document must be an object")
                    yield path, document
        elif path.suffix == ".txt":
            yield path, {"title": path.stem, "text": path.read_text(encoding="utf-8")}


def _sections(text: str) -> list[tuple[str | None, str]]:
    """헤딩과 그 아래 문단을 묶는다. 헤딩이 없으면 문서 전체를 한 섹션으로 둔다."""
    lines = text.replace("\r\n", "\n").split("\n")
    sections: list[tuple[str | None, str]] = []
    heading: str | None = None
    body: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        next_line = lines[index + 1].strip() if index + 1 < len(lines) else ""
        is_heading = bool(line) and (
            (line.startswith("#") and len(line.lstrip("# ")) < 80)
            or (next_line == "닫기" and len(line) < 80)
        )
        if is_heading:
            content = "\n".join(body).strip()
            if content:
                sections.append((heading, content))
            heading = line.lstrip("# ")
            body = []
            if next_line == "닫기":
                index += 1
        elif line != "닫기":
            body.append(lines[index])
        index += 1
    content = "\n".join(body).strip()
    if content:
        sections.append((heading, content))
    return sections


def _split_section(content: str) -> list[str]:
    """원문의 연속 구간을 그대로 자른다. 겹침에서 새 공백을 만들지 않는다."""
    chunks: list[str] = []
    start = 0
    while start < len(content):
        hard_end = min(start + MAX_CHARS, len(content))
        end = hard_end
        if hard_end < len(content):
            # 가능한 경우 500자 이후의 문단 경계에서 자른다.
            boundary = content.rfind("\n\n", start + 500, hard_end + 1)
            if boundary > start:
                end = boundary
        chunk = content[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(content):
            break
        start = max(start + 1, end - OVERLAP_CHARS)
    return chunks


def chunk_document(source: Path, document: dict[str, Any]) -> list[Chunk]:
    """원문, 출처, 시기 메타데이터를 유지하며 문서를 청킹한다."""
    title = str(document.get("title") or source.stem)
    text = document.get("text")
    if not isinstance(text, str) or not text.strip():
        LOGGER.warning("본문이 없어 건너뜀: %s", source.name)
        return []
    url = document.get("url") or None
    doc_key = str(url or source.name)
    doc_id = "doc-" + hashlib.sha256(doc_key.encode("utf-8")).hexdigest()[:12]
    dates = {field: _date_or_none(document.get(field), field, source) for field in DATE_FIELDS}
    metadata = {
        "doc_id": doc_id,
        "title": title,
        "url": url,
        "source_type": document.get("source_type") or "other",
        "evidence_type": document.get("evidence_type") or "retrospective",
        "region": document.get("region"),
        "topic": document.get("topic") or [],
        "license": document.get("license") or "unknown",
        "attribution": document.get("attribution"),
        "ocr_reviewed": document.get("ocr_reviewed"),
        **dates,
    }
    chunks: list[Chunk] = []
    for heading, section in _sections(text):
        for chunk_text in _split_section(section):
            index = len(chunks) + 1
            embed_text = "\n".join(part for part in (title, heading, chunk_text) if part)
            chunks.append(
                Chunk(
                    chunk_id=f"{doc_id}-{index:03d}",
                    text=chunk_text,
                    section_title=heading,
                    embed_text=embed_text,
                    **metadata,
                )
            )
    return chunks


def build_chunks(raw_dir: Path, output_path: Path) -> list[Chunk]:
    """로컬 원문을 청킹하고 JSONL 파일을 기록한다."""
    chunks = [chunk for source, doc in load_documents(raw_dir) for chunk in chunk_document(source, doc)]
    if not chunks:
        raise ValueError(f"청킹할 원문이 없습니다: {raw_dir}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as stream:
        for chunk in chunks:
            stream.write(chunk.model_dump_json() + "\n")
    return chunks


def main() -> None:
    config = load_config()
    output_path = config.processed_data_dir / "chunks.jsonl"
    chunks = build_chunks(config.raw_data_dir, output_path)
    print(f"{len(chunks)} chunks written to {output_path}")


if __name__ == "__main__":
    main()
