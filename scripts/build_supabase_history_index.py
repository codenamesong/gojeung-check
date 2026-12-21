"""로컬 역사 청크를 Upstage 임베딩으로 전용 Supabase pgvector 테이블에 적재한다."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterator

from src.config import load_config
from src.rag_qa import _postgres_url, _secret
from src.schemas import Chunk
from src.supabase_history import (
    TABLE_NAME,
    document_for_chunk,
    existing_chunk_hashes,
    get_historical_index,
)


BATCH_SIZE = 64
DEFAULT_SOURCE_NAME = "chunks_supabase_10k.jsonl"


def _batches(path: Path) -> Iterator[list[Chunk]]:
    batch: list[Chunk] = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            batch.append(Chunk.model_validate_json(line))
            if len(batch) == BATCH_SIZE:
                yield batch
                batch = []
    if batch:
        yield batch


def build_index(chunks_path: Path | None = None) -> tuple[int, int]:
    """청크를 결정적 ID로 적재해 재실행 시 같은 행을 중복 생성하지 않는다."""
    config = load_config()
    source = chunks_path or config.processed_data_dir / DEFAULT_SOURCE_NAME
    if not source.is_file():
        raise FileNotFoundError(
            f"배포용 축소 청크 파일이 없습니다: {source}. "
            "먼저 `uv run python -m scripts.create_supabase_subset`를 실행해 주세요."
        )
    raw_url = _secret("SUPABASE_DB_URL")
    if not raw_url:
        raise ValueError("프로젝트 .env에 SUPABASE_DB_URL을 설정해 주세요.")
    _, plain_url = _postgres_url(raw_url)
    index = get_historical_index(create_if_missing=True)
    existing = existing_chunk_hashes(plain_url)
    inserted_or_updated = 0
    unchanged = 0
    processed = 0
    selected_ids: set[str] = set()

    for chunks in _batches(source):
        prepared = [document_for_chunk(chunk) for chunk in chunks]
        docs = [item[0] for item in prepared]
        ids = [item[1] for item in prepared]
        hashes = [item[2] for item in prepared]
        selected_ids.update(ids)
        changed_ids = [chunk_id for chunk_id, digest in zip(ids, hashes, strict=True)
                       if chunk_id in existing and existing[chunk_id] != digest]
        if changed_ids:
            index.store.delete(ids=changed_ids)
        new_positions = [position for position, chunk_id in enumerate(ids) if chunk_id not in existing or chunk_id in changed_ids]
        unchanged += len(chunks) - len(new_positions)
        if new_positions:
            index.store.add_documents(
                [docs[position] for position in new_positions],
                ids=[ids[position] for position in new_positions],
            )
            inserted_or_updated += len(new_positions)
            for position in new_positions:
                existing[ids[position]] = hashes[position]
        processed += len(chunks)
        print(f"{processed}개 확인 · {inserted_or_updated}개 추가/갱신 · {unchanged}개 변경 없음", flush=True)

    stale_ids = [chunk_id for chunk_id in existing if chunk_id not in selected_ids]
    for offset in range(0, len(stale_ids), BATCH_SIZE):
        index.store.delete(ids=stale_ids[offset : offset + BATCH_SIZE])
    if stale_ids:
        print(f"축소본에 없는 이전 청크 {len(stale_ids)}개 정리", flush=True)
    print(f"완료: {TABLE_NAME}에 {processed}개 청크 확인", flush=True)
    return inserted_or_updated, unchanged


def main() -> None:
    parser = argparse.ArgumentParser(description="역사 자료를 Supabase pgvector에 적재합니다.")
    parser.add_argument("--chunks", type=Path, help="chunks.jsonl 경로 (기본: 설정의 data/processed/chunks.jsonl)")
    args = parser.parse_args()
    build_index(args.chunks)


if __name__ == "__main__":
    main()
