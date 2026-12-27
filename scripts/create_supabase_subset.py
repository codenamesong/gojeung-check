"""연도·주제 분포를 유지하는 배포용 역사 청크 축소본을 만든다."""

from __future__ import annotations

import argparse
import hashlib
from collections import defaultdict
from pathlib import Path
from typing import Iterator

from src.config import load_config
from src.schemas import Chunk


DEFAULT_TARGET = 10_000
DEFAULT_OUTPUT_NAME = "chunks_supabase_10k.jsonl"
ALWAYS_INCLUDE_ATTRIBUTIONS = {
    "국가보훈부 공훈전자사료관, 이달의 독립운동가 정보",
}


def _batches(path: Path) -> Iterator[list[Chunk]]:
    with path.open(encoding="utf-8") as stream:
        batch: list[Chunk] = []
        for line in stream:
            if not line.strip():
                continue
            batch.append(Chunk.model_validate_json(line))
            if len(batch) == 512:
                yield batch
                batch = []
        if batch:
            yield batch


def _year(chunk: Chunk) -> str:
    for value in (chunk.event_date_start, chunk.event_date_end, chunk.valid_from, chunk.valid_to):
        if value:
            return value[:4]
    return "unknown"


def _cell(chunks: list[Chunk]) -> tuple[str, str]:
    chunk = chunks[0]
    topic = chunk.topic[0] if chunk.topic else "기타"
    return _year(chunk), topic


def _quotas(counts: dict[tuple[str, str], int], target: int) -> dict[tuple[str, str], int]:
    if target <= 0:
        return {key: 0 for key in counts}
    total = sum(counts.values())
    raw = {key: target * count / total for key, count in counts.items()}
    quotas = {key: min(counts[key], max(1, int(value))) for key, value in raw.items()}
    while sum(quotas.values()) > target:
        candidates = [key for key in quotas if quotas[key] > 1]
        if not candidates:
            break
        key = max(candidates, key=lambda item: quotas[item] - raw[item])
        quotas[key] -= 1
    remaining = target - sum(quotas.values())
    order = sorted(counts, key=lambda key: (-(raw[key] - int(raw[key])), key))
    for key in order:
        if remaining <= 0:
            break
        if quotas[key] < counts[key]:
            quotas[key] += 1
            remaining -= 1
    return quotas


def create_subset(
    source: Path | None = None,
    output: Path | None = None,
    target_chunks: int = DEFAULT_TARGET,
) -> tuple[int, int]:
    """문서 그룹을 유지하고 연도·주제별 비례 추출을 결정적으로 수행한다."""
    config = load_config()
    source_path = source or config.processed_data_dir / "chunks.jsonl"
    output_path = output or config.processed_data_dir / DEFAULT_OUTPUT_NAME
    if target_chunks < 1:
        raise ValueError("target_chunks must be at least 1")
    if not source_path.is_file():
        raise FileNotFoundError(f"역사 청크 파일이 없습니다: {source_path}")

    documents: dict[str, list[Chunk]] = defaultdict(list)
    for batch in _batches(source_path):
        for chunk in batch:
            documents[chunk.doc_id].append(chunk)
    if not documents:
        raise ValueError(f"역사 청크가 없습니다: {source_path}")

    fixed_docs = {
        doc_id: chunks
        for doc_id, chunks in documents.items()
        if any(
            chunk.evidence_type == "direct_record"
            or chunk.attribution in ALWAYS_INCLUDE_ATTRIBUTIONS
            for chunk in chunks
        )
    }
    selected: dict[str, list[Chunk]] = dict(fixed_docs)
    remaining_docs = {doc_id: chunks for doc_id, chunks in documents.items() if doc_id not in fixed_docs}
    fixed_count = sum(len(chunks) for chunks in fixed_docs.values())
    target_sample = max(0, target_chunks - fixed_count)

    cells: dict[tuple[str, str], list[tuple[str, list[Chunk]]]] = defaultdict(list)
    for doc_id, chunks in remaining_docs.items():
        cells[_cell(chunks)].append((doc_id, chunks))
    cell_sizes = {cell: sum(len(chunks) for _, chunks in values) for cell, values in cells.items()}
    quotas = _quotas(cell_sizes, min(target_sample, sum(cell_sizes.values())))

    for cell, groups in cells.items():
        groups.sort(key=lambda item: hashlib.sha256(f"gojeung-deploy-v1|{cell}|{item[0]}".encode()).digest())
        selected_size = 0
        for doc_id, chunks in groups:
            if selected_size >= quotas[cell]:
                break
            selected[doc_id] = chunks
            selected_size += len(chunks)

    result = sorted(
        (chunk for chunks in selected.values() for chunk in chunks),
        key=lambda chunk: (chunk.doc_id, chunk.chunk_id),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="\n") as stream:
        for chunk in result:
            stream.write(chunk.model_dump_json() + "\n")

    print(
        f"축소본 생성: {len(result):,}/{sum(len(chunks) for chunks in documents.values()):,}개 청크, "
        f"{len(selected):,}/{len(documents):,}개 문서, 당대 기록 {fixed_count:,}개 포함",
        flush=True,
    )
    print(f"파일: {output_path}", flush=True)
    return len(result), len(selected)


def main() -> None:
    parser = argparse.ArgumentParser(description="Supabase 배포용 청크 축소본을 만듭니다.")
    parser.add_argument("--target-chunks", type=int, default=DEFAULT_TARGET)
    parser.add_argument("--source", type=Path, help="기본: data/processed/chunks.jsonl")
    parser.add_argument("--output", type=Path, help="기본: data/processed/chunks_supabase_10k.jsonl")
    args = parser.parse_args()
    create_subset(args.source, args.output, args.target_chunks)


if __name__ == "__main__":
    main()
