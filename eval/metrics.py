"""원자적 주장 단위의 순수 평가 지표."""

from __future__ import annotations

from dataclasses import dataclass


LABELS = ("possible", "conditional", "anachronism", "insufficient", "clarify", "exempt")
FACTUAL = {"possible", "conditional", "anachronism"}


@dataclass(frozen=True)
class EvalRow:
    expected: str
    predicted: str
    evidence_supported: bool = False
    gold_chunk_ids: tuple[str, ...] = ()
    retrieved_chunk_ids: tuple[str, ...] = ()
    pipeline_chunk_ids: tuple[str, ...] = ()
    gold_doc_ids: tuple[str, ...] = ()
    pipeline_doc_ids: tuple[str, ...] = ()
    claim_matched: bool = True
    clarification_asked: bool = False


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def compute_metrics(rows: list[EvalRow]) -> dict[str, float | int | None]:
    """검증 완료된 주장만 입력받아 6종 판정과 근거 지표를 계산한다."""
    scores: list[float] = []
    observed_scores: list[float] = []
    for label in LABELS:
        tp = sum(row.expected == label and row.predicted == label for row in rows)
        fp = sum(row.expected != label and row.predicted == label for row in rows)
        fn = sum(row.expected == label and row.predicted != label for row in rows)
        score = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 0.0
        scores.append(score)
        if tp + fn:
            observed_scores.append(score)
    anachronism_tp = sum(row.expected == row.predicted == "anachronism" for row in rows)
    predicted_anachronism = sum(row.predicted == "anachronism" for row in rows)
    actual_anachronism = sum(row.expected == "anachronism" for row in rows)
    possible_or_conditional = [row for row in rows if row.expected in {"possible", "conditional"}]
    with_gold_chunks = [row for row in rows if row.gold_chunk_ids]
    with_pipeline_chunks = [row for row in rows if row.gold_chunk_ids]
    factual_predictions = [row for row in rows if row.predicted in FACTUAL]
    clarification = [row for row in rows if row.expected == "clarify"]
    return {
        "claims": len(rows),
        "claim_match_rate": _ratio(sum(row.claim_matched for row in rows), len(rows)),
        "macro_f1": sum(scores) / len(LABELS),
        "macro_f1_observed": _ratio(sum(observed_scores), len(observed_scores)),
        "observed_labels": len(observed_scores),
        "anachronism_precision": _ratio(anachronism_tp, predicted_anachronism),
        "anachronism_recall": _ratio(anachronism_tp, actual_anachronism),
        "false_positive_rate": _ratio(
            sum(row.predicted == "anachronism" for row in possible_or_conditional),
            len(possible_or_conditional),
        ),
        "evidence_recall_at_5": _ratio(
            sum(bool(set(row.gold_chunk_ids) & set(row.retrieved_chunk_ids[:5])) for row in with_gold_chunks),
            len(with_gold_chunks),
        ),
        "pipeline_evidence_recall": _ratio(
            sum(bool(set(row.gold_chunk_ids) & set(row.pipeline_chunk_ids)) for row in with_pipeline_chunks),
            len(with_pipeline_chunks),
        ),
        "pipeline_source_doc_recall": _ratio(
            sum(bool(set(row.gold_doc_ids) & set(row.pipeline_doc_ids)) for row in with_pipeline_chunks),
            len(with_pipeline_chunks),
        ),
        "unsupported_claim_rate": _ratio(
            sum(not row.evidence_supported for row in factual_predictions),
            len(factual_predictions),
        ),
        "clarification_accuracy": _ratio(
            sum(row.predicted == "clarify" and row.clarification_asked for row in clarification),
            len(clarification),
        ),
    }
