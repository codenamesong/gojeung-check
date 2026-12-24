"""UI·CLI·평가가 공유하는 시놉시스 점검 진입점."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from src.config import load_config
from src.graph import build_graph, outside_scope_result
from src.llm import LLMClient, UpstageLLM
from src.nodes.period import outside_scope, resolve_period
from src.people_reference import INDEX_NAME
from src.schemas import CheckResult
from src.supabase_history import get_historical_index
from src.wiki_reference import with_wikipedia


@lru_cache(maxsize=1)
def _runtime() -> tuple[LLMClient, Any]:
    config = load_config()
    llm = UpstageLLM(model=config.llm_model)
    index = get_historical_index()
    index = with_wikipedia(index, config.raw_data_dir / "reference" / "wikipedia.jsonl", config.processed_data_dir / INDEX_NAME)
    return llm, index


def check(
    synopsis: str,
    period_hint: str | None = None,
    *,
    llm: LLMClient | None = None,
    index: Any | None = None,
    mode: str = "rag_filter",
    tool_context: str | None = None,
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
    state = build_graph(llm, index, mode=mode).invoke({"synopsis": synopsis, "period_hint": period_hint, "tool_context": tool_context})
    return CheckResult.model_validate(state["result"])
