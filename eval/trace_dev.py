"""지정한 dev 사례만 다시 실행해 근거가 탈락한 단계를 기록한다."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.run_eval import GOLD_DIR, RESULTS_DIR, _align_predictions, load_gold
from src.api import _runtime
from src.graph import build_graph
from src.llm import LLMClient, ModelT
from src.prompts.grade import source_spans
from src.schemas import Chunk, Evidence


class TracingLLM(LLMClient):
    """프롬프트·키를 남기지 않고 모델의 구조화 출력만 보관한다."""

    def __init__(self, inner: LLMClient) -> None:
        self.inner = inner
        self.calls: list[dict[str, Any]] = []

    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        try:
            output = self.inner.generate_structured(prompt, schema)
        except Exception as exc:
            self.calls.append({"stage": schema.__name__, "error": type(exc).__name__})
            raise
        self.calls.append({"stage": schema.__name__, "output": output.model_dump()})
        return output


def _normalized(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _trace_record(record: dict[str, Any], llm: LLMClient, index: Any) -> dict[str, Any]:
    if len(record["claims"]) != 1:
        raise ValueError(f"단일 주장 사례만 추적합니다: {record['id']}")
    tracer = TracingLLM(llm)
    state = build_graph(tracer, index, mode="rag_filter").invoke({
        "synopsis": record["input"], "period_hint": None,
    })
    aligned = _align_predictions(record["claims"], state["claims"])
    matched = aligned.get(record["claims"][0]["claim_id"])
    final_claim = matched[0] if matched else None
    claim_id = final_claim.claim_id if final_claim else None
    draft = next((item for item in state["drafts"] if item.claim_id == claim_id), None)
    chunks: list[Chunk] = state["retrieved"].get(claim_id, [])
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    accepted: list[Evidence] = state["evidence"].get(claim_id, [])
    raw_grade: list[dict[str, Any]] = []
    for call in tracer.calls:
        if call["stage"] != "GradeResult" or "output" not in call:
            continue
        for item in call["output"]["items"]:
            chunk = by_id.get(item["chunk_id"])
            quote = source_spans(chunk).get(item["span_id"]) if chunk else None
            raw_grade.append({
                **item,
                "resolved_quote": quote,
                "quote_in_original": bool(chunk and quote and _normalized(quote) in _normalized(chunk.text)),
                "accepted": any(
                    evidence.chunk_id == item["chunk_id"]
                    and evidence.supports == item["relation"]
                    and evidence.quote == quote
                    for evidence in accepted
                ),
            })
    expected = record["claims"][0]["expected_verdict"]
    if expected not in {"anachronism", "possible", "conditional", "insufficient", "clarify", "exempt"}:
        raise ValueError(f"알 수 없는 정답 판정입니다: {record['id']}")
    required_relation = "contradicts" if expected == "anachronism" else "supports"
    gold_ids = {item["source_id"] for item in record["claims"][0]["evidence"]}
    gold_retrieved = bool(gold_ids & by_id.keys())
    raw_required = [
        item for item in raw_grade
        if item["chunk_id"] in gold_ids and item["relation"] == required_relation
    ]
    valid_required = [item for item in raw_required if item["quote_in_original"]]
    accepted_required = [
        item for item in accepted
        if item.chunk_id in gold_ids and item.supports == required_relation
    ]
    judgment = state["judgments"].get(claim_id) if claim_id else None
    if matched is None:
        drop_stage = "claim_alignment"
    elif final_claim.verdict == expected:
        drop_stage = "none"
    elif not gold_retrieved:
        drop_stage = "retrieve"
    elif not raw_required:
        drop_stage = "grade_evidence"
    elif not valid_required:
        drop_stage = "quote_validation"
    elif not accepted_required:
        drop_stage = "grade_evidence_validation"
    elif judgment is None or judgment.verdict != expected:
        drop_stage = "judge"
    elif final_claim.verdict != expected:
        drop_stage = "verify_guardrails"
    else:
        drop_stage = "none"
    return {
        "id": record["id"],
        "input": record["input"],
        "expected": expected,
        "extracted_claim": draft.text if draft else None,
        "all_extracted_claims": [
            {"claim_id": item.claim_id, "text": item.text, "fictional_exempt": item.fictional_exempt}
            for item in state["drafts"]
        ],
        "period": state["period"].model_dump(),
        "gold_chunk_ids": sorted(gold_ids),
        "retrieved": [
            {"chunk_id": chunk.chunk_id, "title": chunk.title,
             "event_date_start": chunk.event_date_start, "event_date_end": chunk.event_date_end}
            for chunk in chunks
        ],
        "model_calls": tracer.calls,
        "raw_grade_items": raw_grade,
        "accepted_evidence": [item.model_dump() for item in accepted],
        "pre_guardrail_judgment": judgment.model_dump() if judgment else None,
        "matched_claim_index": matched[1] if matched else None,
        "claim_match_score": matched[2] if matched else None,
        "final_claim": final_claim.model_dump() if final_claim else None,
        "diagnosis": {
            "gold_retrieved": gold_retrieved,
            "required_relation": required_relation,
            "gold_raw_required_relation": bool(raw_required),
            "gold_quote_valid": bool(valid_required),
            "gold_required_relation_accepted": bool(accepted_required),
            "drop_stage": drop_stage,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids", nargs="+", required=True, help="추적할 dev 레코드 ID")
    args = parser.parse_args()
    gold_path = GOLD_DIR / "gold_draft.jsonl"
    if not gold_path.exists():
        gold_path = GOLD_DIR / "gold.jsonl"
    if not gold_path.exists():
        gold_path = GOLD_DIR / "gold_public_dev.jsonl"
    records = {record["id"]: record for record in load_gold(gold_path, "dev", final=False)}
    missing = sorted(set(args.ids) - records.keys())
    if missing:
        parser.error("dev에 없는 ID: " + ", ".join(missing))
    llm, index = _runtime()
    traces = [_trace_record(records[record_id], llm, index) for record_id in args.ids]
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / f"{datetime.now():%Y%m%d_%H%M%S}_upstage_trace_dev.json"
    path.write_text(json.dumps({
        "split": "dev", "model": getattr(llm, "model", "unknown"),
        "system": "rag_filter", "temperature": getattr(llm, "temperature", None),
        "traces": traces,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    for trace in traces:
        print(f"{trace['id']}: {trace['diagnosis']['drop_stage']} -> {trace['final_claim']['verdict']}")
    print(f"saved {path}")


if __name__ == "__main__":
    main()
