"""UI·CLI·평가가 공유하는 시놉시스 점검 진입점."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from src.config import load_config
from src.embeddings import LOCAL_MODEL_ID, LocalE5Embeddings
from src.graph import build_graph, outside_scope_result
from src.llm import LLMClient, UpstageLLM
from src.nodes.period import outside_scope, resolve_period
from src.people_reference import INDEX_NAME
from src.retrieve import build_index
from src.schemas import CheckResult
from src.wiki_reference import with_wikipedia


@lru_cache(maxsize=1)
def _runtime() -> tuple[LLMClient, Any]:
    config = load_config()
    if config.embedding_model != LOCAL_MODEL_ID:
        raise ValueError(f"지원하지 않는 로컬 임베딩 모델: {config.embedding_model}")
    llm = UpstageLLM(model=config.llm_model)
    embedder = LocalE5Embeddings()
    index = build_index(embedder, embedding_model=config.embedding_model)
    index = with_wikipedia(index, config.raw_data_dir / "reference" / "wikipedia.jsonl", config.processed_data_dir / INDEX_NAME)
    return llm, index


def check(
    synopsis: str,
    period_hint: str | None = None,
    *,
    llm: LLMClient | None = None,
    index: Any | None = None,
    mode: str = "rag_filter",
) -> CheckResult:
    """한 시놉시스의 원자적 주장별 판정과 인용 근거를 반환한다."""
    if not synopsis.strip():
        raise ValueError("synopsis must not be empty")
    period, _ = resolve_period(synopsis, period_hint)
    if outside_scope(period):
        return outside_scope_result(synopsis, period)
    if llm is None or index is None:
        runtime_llm, runtime_index = _runtime()
        llm = llm or runtime_llm
        index = index or runtime_index
    state = build_graph(llm, index, mode=mode).invoke({"synopsis": synopsis, "period_hint": period_hint})
    return CheckResult.model_validate(state["result"])
