"""환경변수와 .env에서 재현 가능한 실행 설정을 읽는다."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Config:
    llm_model: str
    embedding_model: str
    top_k: int
    seed: int
    period_start: str
    period_end: str
    raw_data_dir: Path
    processed_data_dir: Path
    chroma_dir: Path
    gold_path: Path
    results_dir: Path


def _project_path(value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def load_config() -> Config:
    """셸 환경변수를 우선하고, 없는 값만 프로젝트의 .env에서 읽는다."""
    load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)
    top_k = int(os.getenv("TOP_K", "8"))
    if top_k < 1:
        raise ValueError("TOP_K must be at least 1")
    period_start = os.getenv("PERIOD_START", "1910-08")
    period_end = os.getenv("PERIOD_END", "1945-08")
    if not all(re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", value) for value in (period_start, period_end)):
        raise ValueError("PERIOD_START and PERIOD_END must use YYYY-MM")
    if period_start > period_end:
        raise ValueError("PERIOD_START must not be after PERIOD_END")

    return Config(
        llm_model=os.getenv("LLM_MODEL") or "solar-pro-4",
        embedding_model=os.getenv("EMBEDDING_MODEL") or "intfloat/multilingual-e5-small",
        top_k=top_k,
        seed=int(os.getenv("SEED", "42")),
        period_start=period_start,
        period_end=period_end,
        raw_data_dir=_project_path(os.getenv("RAW_DATA_DIR", "data/raw")),
        processed_data_dir=_project_path(os.getenv("PROCESSED_DATA_DIR", "data/processed")),
        chroma_dir=_project_path(os.getenv("CHROMA_DIR", "data/processed/chroma")),
        gold_path=_project_path(os.getenv("GOLD_PATH", "eval/gold/gold_draft.jsonl")),
        results_dir=_project_path(os.getenv("RESULTS_DIR", "eval/results")),
    )
