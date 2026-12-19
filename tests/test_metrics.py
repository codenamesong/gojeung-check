"""작은 손계산 사례로 평가 지표의 분모를 확인한다."""

from __future__ import annotations

from eval.metrics import EvalRow, compute_metrics


def test_metrics_use_atomic_claims_and_known_denominators() -> None:
    metrics = compute_metrics([
        EvalRow("possible", "possible", True, ("a",), ("a", "b")),
        EvalRow("conditional", "anachronism", False),
        EvalRow("anachronism", "anachronism", True, ("c",), ("x", "c")),
        EvalRow("clarify", "clarify", clarification_asked=True),
    ])
    assert metrics["claims"] == 4
    assert metrics["anachronism_precision"] == 0.5
    assert metrics["anachronism_recall"] == 1.0
    assert metrics["false_positive_rate"] == 0.5
    assert metrics["evidence_recall_at_5"] == 1.0
    assert metrics["unsupported_claim_rate"] == 1 / 3
    assert metrics["clarification_accuracy"] == 1.0
    assert metrics["macro_f1"] == (1 + 0 + 2 / 3 + 0 + 1 + 0) / 6
    assert metrics["macro_f1_observed"] == (1 + 0 + 2 / 3 + 1) / 4
    assert metrics["observed_labels"] == 4


def test_empty_denominators_are_null() -> None:
    metrics = compute_metrics([])
    assert metrics["claims"] == 0
    assert metrics["evidence_recall_at_5"] is None
    assert metrics["clarification_accuracy"] is None
    assert metrics["macro_f1_observed"] is None


def test_pipeline_coverage_is_separate_from_top_five_and_exact_chunk_match() -> None:
    metrics = compute_metrics([
        EvalRow(
            "anachronism", "anachronism", True,
            gold_chunk_ids=("doc-a-001",),
            retrieved_chunk_ids=("doc-b-001", "doc-c-001"),
            pipeline_chunk_ids=("doc-a-004",),
            gold_doc_ids=("doc-a",),
            pipeline_doc_ids=("doc-a", "doc-b"),
        ),
        EvalRow(
            "possible", "possible", True,
            gold_chunk_ids=("doc-d-001",),
            retrieved_chunk_ids=("doc-d-001",),
            pipeline_chunk_ids=("doc-d-001",),
            gold_doc_ids=("doc-d",),
            pipeline_doc_ids=("doc-d",),
        ),
    ])
    assert metrics["evidence_recall_at_5"] == 0.5
    assert metrics["pipeline_evidence_recall"] == 0.5
    assert metrics["pipeline_source_doc_recall"] == 1.0
