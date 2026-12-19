"""현재 코퍼스의 검색 인덱스를 배치로 구축하거나 중단 지점부터 재개한다."""

from __future__ import annotations

import argparse

from src.config import load_config
from src.embeddings import LOCAL_MODEL_ID, LocalE5Embeddings
from src.retrieve import build_index


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args()
    config = load_config()
    if config.embedding_model != LOCAL_MODEL_ID:
        raise ValueError(f"지원하지 않는 로컬 임베딩 모델: {config.embedding_model}")
    embedder = LocalE5Embeddings()
    index = build_index(
        embedder,
        batch_size=args.batch_size,
        embedding_model=config.embedding_model,
        progress=lambda done, total: print(f"indexed {done}/{total}", flush=True),
    )
    print(f"indexed {index.collection.count()} chunks")


if __name__ == "__main__":
    main()
