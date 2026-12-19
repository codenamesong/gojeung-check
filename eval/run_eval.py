"""원자적 주장 단위 평가. holdout 파일 접근은 --final에서만 허용한다."""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from statistics import mean, pstdev
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.metrics import EvalRow, compute_metrics
from src.api import _runtime
from src.config import load_config
from src.graph import build_graph
from src.schemas import CheckResult, Claim, PeriodRange


GOLD_DIR = ROOT / "eval" / "gold"
RESULTS_DIR = ROOT / "eval" / "results"
DEV_EXTENSION_PATH = GOLD_DIR / "dev_extension.jsonl"
SYSTEMS = ("llm_only", "rag", "rag_filter")


def load_gold(path: Path, split: str, *, final: bool) -> list[dict[str, Any]]:
    """최종 실행 확인 전에 holdout 항목을 읽지 않는다."""
    if split in {"holdout", "all"} and not final:
        raise ValueError("holdout 평가는 --final 플래그가 필요합니다")
    if split not in {"dev", "holdout", "all"}:
        raise ValueError(f"알 수 없는 split: {split}")
    if path.name == "gold_public_dev.jsonl" and split in {"holdout", "all"}:
        raise ValueError("공개 복제본에는 dev만 포함되며 holdout은 로컬 비공개 파일이 필요합니다")
    records: list[dict[str, Any]] = []
    fact_splits: dict[str, set[str]] = {}
    sources = [path]
    if (
        split == "dev"
        and path.parent.resolve() == GOLD_DIR.resolve()
        and path.name in {"gold_draft.jsonl", "gold.jsonl"}
        and DEV_EXTENSION_PATH.is_file()
    ):
        sources.append(DEV_EXTENSION_PATH)
    for source in sources:
        with source.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                if split == "dev" and re.search(r'"split"\s*:\s*"holdout"', line):
                    continue
                record = json.loads(line)
                fact_splits.setdefault(record["fact_group"], set()).add(record["split"])
                if split == "all" or record["split"] == split:
                    records.append(record)
    if any(len(splits) > 1 for splits in fact_splits.values()):
        raise ValueError("같은 fact_group이 dev와 holdout에 함께 있습니다")
    return records


def exclude_records(records: list[dict[str, Any]], ids: list[str]) -> list[dict[str, Any]]:
    """검토 보류 사례를 dev 집계에서 제외하되 원본 골드 파일은 보존한다."""
    known_ids = {record["id"] for record in records}
    missing = sorted(set(ids) - known_ids)
    if missing:
        raise ValueError("dev에 없는 제외 ID: " + ", ".join(missing))
    excluded = set(ids)
    return [record for record in records if record["id"] not in excluded]


def _claim_similarity(left: str, right: str) -> float:
    """골드 claim과 추출 claim의 문자열 유사도로 평가용 1:1 대응을 계산한다."""
    def content_text(value: str) -> str:
        value = re.sub(r"\d{4}\s*(?:년|[-/.])\s*\d{1,2}\s*(?:월|[-/.])\s*\d{1,2}\s*일?", " ", value)
        value = re.sub(r"\d{4}\s*년|\d{1,2}\s*월|\d{1,2}\s*일", " ", value)
        return re.sub(r"[^가-힣A-Za-z0-9]", "", value.lower())

    left_norm = content_text(left)
    right_norm = content_text(right)
    if not left_norm or not right_norm:
        return 0.0
    sequence_score = difflib.SequenceMatcher(None, left_norm, right_norm).ratio()
    left_tokens = set(re.findall(r"[가-힣A-Za-z0-9]+", content_text(left)))
    right_tokens = set(re.findall(r"[가-힣A-Za-z0-9]+", content_text(right)))
    token_score = len(left_tokens & right_tokens) / len(left_tokens | right_tokens)
    left_bigrams = {left_norm[i : i + 2] for i in range(len(left_norm) - 1)}
    right_bigrams = {right_norm[i : i + 2] for i in range(len(right_norm) - 1)}
    bigram_score = len(left_bigrams & right_bigrams) / len(left_bigrams | right_bigrams)
    return max(sequence_score, 0.5 * token_score + 0.5 * bigram_score)


def _align_predictions(
    gold_claims: list[dict[str, Any]], predicted_claims: list[Claim]
) -> dict[str, tuple[Claim, int, float]]:
    """추출 순서가 달라도 텍스트가 가장 가까운 주장끼리 1:1로 채점한다."""
    pairs = sorted(
        (
            (_claim_similarity(gold["text"], predicted.text), gold_index, predicted_index)
            for gold_index, gold in enumerate(gold_claims)
            for predicted_index, predicted in enumerate(predicted_claims)
        ),
        key=lambda item: (-item[0], item[1], item[2]),
    )
    used_gold: set[int] = set()
    used_predictions: set[int] = set()
    aligned: dict[str, tuple[Claim, int, float]] = {}
    for score, gold_index, predicted_index in pairs:
        # 낮은 유사도는 순서 문제를 보정하는 근거가 되지 못한다. 엉뚱한 주장을
        # 골드에 억지로 붙이면 판정 점수가 실제보다 높거나 낮아질 수 있다.
        if score < 0.4:
            break
        if gold_index in used_gold or predicted_index in used_predictions:
            continue
        gold_id = gold_claims[gold_index]["claim_id"]
        aligned[gold_id] = (predicted_claims[predicted_index], predicted_index, score)
        used_gold.add(gold_index)
        used_predictions.add(predicted_index)
    return aligned


def _supported(claim: Claim | None) -> bool:
    if claim is None:
        return False
    if claim.verdict not in {"possible", "conditional", "anachronism"}:
        return False
    required = "contradicts" if claim.verdict == "anachronism" else "supports"
    return any(item.supports == required and bool(item.quote.strip()) for item in claim.evidence)


def _source_doc_id(chunk_id: str) -> str:
    """청크 ID 끝의 순번을 제거해 원본 문서 ID를 반환한다."""
    return re.sub(r"-\d{3}$", "", chunk_id)


def _retrieved(index: Any, claim_text: str, period: dict[str, str], mode: str) -> tuple[str, ...]:
    if mode == "llm_only":
        return ()
    query_period = PeriodRange(start=period["start"], end=period["end"]) if mode == "rag_filter" else None
    return tuple(hit.chunk.chunk_id for hit in index.search(claim_text, query_period, top_k=5))


def run_system(
    records: list[dict[str, Any]],
    system: str,
    repeat: int,
    *,
    llm: Any,
    index: Any,
) -> dict[str, Any]:
    runs = []
    for trial in range(1, repeat + 1):
        rows: list[EvalRow] = []
        details: list[dict[str, Any]] = []
        failures: list[dict[str, str]] = []
        for index_number, record in enumerate(records, 1):
            if index_number == 1 or index_number % 5 == 0 or index_number == len(records):
                print(f"{system}: repeat {trial}/{repeat}, record {index_number}/{len(records)}", flush=True)
            verified = [
                claim for claim in record["claims"]
                if claim.get("adjudication_status") == "verified" and claim.get("expected_verdict") is not None
            ]
            if not verified:
                continue
            try:
                state = build_graph(llm, index, mode=system).invoke({
                    "synopsis": record["input"], "period_hint": None,
                })
                result = CheckResult.model_validate(state["result"])
                pipeline_retrieved = state.get("retrieved", {})
            except Exception as exc:  # 실패한 시놉시스도 집계에 남긴다.
                failures.append({"id": record["id"], "error": type(exc).__name__})
                result = None
                pipeline_retrieved = {}
            aligned = _align_predictions(verified, result.claims) if result is not None else {}
            for gold_claim in verified:
                matched = aligned.get(gold_claim["claim_id"])
                predicted = matched[0] if matched else None
                matched_index = matched[1] if matched else None
                match_score = matched[2] if matched else 0.0
                try:
                    retrieved = _retrieved(index, predicted.text, result.period.model_dump(), system) if predicted and result else ()
                except Exception as exc:
                    failures.append({"id": record["id"], "error": f"retrieval: {type(exc).__name__}"})
                    retrieved = ()
                actual_chunks = (
                    pipeline_retrieved.get(predicted.claim_id, [])
                    if predicted is not None else []
                )
                actual_chunk_ids = tuple(chunk.chunk_id for chunk in actual_chunks)
                actual_doc_ids = tuple(dict.fromkeys(chunk.doc_id for chunk in actual_chunks))
                gold_chunk_ids = tuple(item["source_id"] for item in gold_claim["evidence"])
                row = EvalRow(
                    expected=gold_claim["expected_verdict"],
                    predicted=predicted.verdict if predicted else "insufficient",
                    evidence_supported=_supported(predicted),
                    gold_chunk_ids=gold_chunk_ids,
                    retrieved_chunk_ids=retrieved,
                    pipeline_chunk_ids=actual_chunk_ids,
                    gold_doc_ids=tuple(dict.fromkeys(_source_doc_id(chunk_id) for chunk_id in gold_chunk_ids)),
                    pipeline_doc_ids=actual_doc_ids,
                    claim_matched=predicted is not None,
                    clarification_asked=bool(result and result.needs_clarification),
                )
                rows.append(row)
                details.append({
                    "id": record["id"],
                    "claim_id": gold_claim["claim_id"],
                    "expected": row.expected,
                    "predicted": row.predicted,
                    "predicted_text": predicted.text if predicted else None,
                    "matched_prediction_index": matched_index,
                    "claim_match_score": match_score,
                    "all_predicted_claims": [
                        {"claim_id": claim.claim_id, "text": claim.text, "verdict": claim.verdict}
                        for claim in result.claims
                    ] if result else [],
                    "evidence_supported": row.evidence_supported,
                    "gold_chunk_ids": row.gold_chunk_ids,
                    "retrieved_chunk_ids": row.retrieved_chunk_ids,
                    "pipeline_retrieved_chunk_ids": row.pipeline_chunk_ids,
                    "gold_doc_ids": row.gold_doc_ids,
                    "pipeline_retrieved_doc_ids": row.pipeline_doc_ids,
                    "clarification_asked": row.clarification_asked,
                })
        runs.append({"repeat": trial, "metrics": compute_metrics(rows), "details": details, "failures": failures})
    return {"system": system, "repeat": repeat, "runs": runs}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "holdout", "all"), default="dev")
    parser.add_argument("--final", action="store_true", help="holdout 읽기와 최종 평가 허용")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--system", choices=(*SYSTEMS, "all"), default="all")
    parser.add_argument("--exclude-ids", nargs="*", default=[], help="검토 보류 dev 사례를 평가에서 제외")
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat는 1 이상이어야 합니다")
    if args.split in {"holdout", "all"} and not args.final:
        parser.error("holdout 평가는 --final 플래그가 필요합니다")
    if args.exclude_ids and args.split != "dev":
        parser.error("--exclude-ids는 dev 평가에서만 사용할 수 있습니다")
    gold_path = GOLD_DIR / "gold_draft.jsonl"
    if not gold_path.exists():
        gold_path = GOLD_DIR / "gold.jsonl"
    if not gold_path.exists():
        gold_path = GOLD_DIR / "gold_public_dev.jsonl"
    if args.split in {"holdout", "all"} and gold_path.name == "gold_public_dev.jsonl":
        parser.error("공개 복제본에는 holdout이 없습니다. 비공개 로컬 골드셋을 준비하세요")
    records = load_gold(gold_path, args.split, final=args.final)
    if args.exclude_ids:
        records = exclude_records(records, args.exclude_ids)
    if args.final:
        from eval.validate_gold import validate
        errors = validate(gold_path)
        if errors:
            raise ValueError("골든셋 구조 오류: " + "; ".join(errors))
    elif args.split == "dev" and gold_path.name in {"gold_draft.jsonl", "gold.jsonl"} and DEV_EXTENSION_PATH.is_file():
        from eval.validate_gold import validate_dev_extension
        errors = validate_dev_extension(DEV_EXTENSION_PATH, gold_path)
        if errors:
            raise ValueError("dev 보강셋 구조·인용 오류: " + "; ".join(errors))
    llm, index = _runtime()
    config = load_config()
    llm_model = getattr(llm, "model", config.llm_model)
    selected = SYSTEMS if args.system == "all" else (args.system,)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    summary_lines = [f"# 평가 요약 ({args.split}, 반복 {args.repeat}회)", "", f"LLM: `{llm_model}` · 임베딩: `{config.embedding_model}` · top-k: {config.top_k}", "", "| 시스템 | 검증된 주장 | Claim Match Rate | Macro-F1 (6종) | Macro-F1 (관측 라벨) | 시대착오 정밀도 | 시대착오 재현율 | FPR | 기본 검색 Evidence Recall@5 | 실제 파이프라인 청크 재현율 | 실제 파이프라인 문서 재현율 | Unsupported Claim Rate | Clarification Accuracy |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for system in selected:
        result = run_system(records, system, args.repeat, llm=llm, index=index)
        payload = {
            "split": args.split, "gold_path": str(gold_path), "llm_model": llm_model,
            "embedding_model": config.embedding_model, "top_k": config.top_k,
            "excluded_ids": args.exclude_ids,
            "temperature": getattr(llm, "temperature", None), **result,
        }
        path = RESULTS_DIR / f"{timestamp}_{system}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        metrics = [run["metrics"] for run in result["runs"]]

        def fmt(key: str) -> str:
            values = [item[key] for item in metrics if item[key] is not None]
            if not values:
                return "—"
            if len(values) == 1:
                return f"{values[0]:.3f}"
            return f"{mean(values):.3f} ± {pstdev(values):.3f}"

        summary_lines.append("| " + " | ".join([system, str(metrics[0]["claims"]), *(fmt(key) for key in ("claim_match_rate", "macro_f1", "macro_f1_observed", "anachronism_precision", "anachronism_recall", "false_positive_rate", "evidence_recall_at_5", "pipeline_evidence_recall", "pipeline_source_doc_recall", "unsupported_claim_rate", "clarification_accuracy"))]) + " |")
        print(f"saved {path}")
    summary_text = "\n".join(summary_lines) + "\n"
    (RESULTS_DIR / f"summary_{args.split}.md").write_text(summary_text, encoding="utf-8")
    (RESULTS_DIR / "summary.md").write_text(summary_text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
