"""LangGraph로 고증 점검 단계를 조립한다."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from src.config import PROJECT_ROOT, load_config
from src.guardrails import verify
from src.llm import LLMClient
from src.nodes.extract import ClaimDraft, extract_claims
from src.nodes.grade import grade_evidence
from src.nodes.judge import Judgment, judge
from src.nodes.period import outside_scope, resolve_period
from src.schemas import AssessmentItem, CheckResult, Chunk, Claim, Clarification, Evidence, Period, PeriodRange, Summary
from src.search_plan import initial_candidates, expanded_candidates, shared_candidates


class PipelineState(TypedDict, total=False):
    synopsis: str
    period_hint: str | None
    tool_context: str | None
    drafts: list[ClaimDraft]
    extraction_failed: bool
    period: Period
    questions: list[Clarification]
    retrieved: dict[str, list[Chunk]]
    evidence: dict[str, list[Evidence]]
    judgments: dict[str, Judgment]
    claims: list[Claim]
    result: CheckResult




def _log(node: str, **counts: int) -> None:
    """본문·키를 제외한 노드별 개수만 JSONL로 기록한다."""
    path = PROJECT_ROOT / "logs" / "pipeline.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({
            "at": datetime.now(timezone.utc).isoformat(), "node": node, **counts,
        }, ensure_ascii=False) + "\n")


def _twice(call: Any) -> Any:
    try:
        return call()
    except Exception:
        return call()


def outside_scope_result(synopsis: str, period: Period) -> CheckResult:
    config = load_config()
    return CheckResult(
        synopsis=synopsis, period=period, needs_clarification=[], claims=[],
        summary=Summary(**dict.fromkeys(Summary.model_fields, 0)), out_of_scope=True,
        overall_assessment=f"입력 시기는 자료 범위({config.period_start}~{config.period_end}) 밖이므로 역사 고증을 제공할 수 없습니다.",
    )


def _overall_assessment(claims: list[Claim]) -> str:
    """개별 판정만 요약하고, 근거가 없는 설정은 가능·불가능으로 과장하지 않는다."""
    if not claims:
        return "검증 가능한 역사 설정을 추출하지 못했습니다. 시놉시스의 시대 배경이나 핵심 설정을 구체화해 주세요."
    counts = {verdict: sum(claim.verdict == verdict for claim in claims) for verdict in Summary.model_fields}
    parts = [f"전체 {len(claims)}개 설정 중 자료로 뒷받침된 항목 {counts['possible']}개"]
    if counts["conditional"]:
        parts.append(f"조건 확인이 필요한 항목 {counts['conditional']}개")
    if counts["anachronism"]:
        parts.append(f"시대 자료와 충돌한 항목 {counts['anachronism']}개")
    unresolved = counts["insufficient"] + counts["clarify"]
    if unresolved:
        parts.append(f"현재 자료만으로 판단을 보류한 항목 {unresolved}개")
    if counts["exempt"]:
        parts.append(f"사실 판정에서 제외한 허구 설정 {counts['exempt']}개")

    caution = " 근거 부족은 설정이 불가능하다는 뜻이 아닙니다." if unresolved else ""
    return " · ".join(parts) + "." + caution


def _assessment_items(claims: list[Claim]) -> list[AssessmentItem]:
    """안전장치를 통과한 판정과 인용에서만 요약 항목을 만든다."""
    items: list[AssessmentItem] = []
    for claim in claims:
        if claim.verdict == "exempt":
            continue
        evidence_ids = []
        for relation in ("supports", "contradicts"):
            item = next((item for item in claim.evidence if item.supports == relation), None)
            if item:
                evidence_ids.append(item.chunk_id)
        if claim.verdict in {"possible", "conditional", "anachronism"}:
            text = claim.reason.strip()
            if claim.conditions and claim.verdict == "conditional":
                text += " 조건은 " + "; ".join(claim.conditions) + "."
        elif claim.verdict == "clarify":
            text = claim.text + " — 세부 설정 확인이 필요합니다."
        else:
            text = claim.text.rstrip(".") + " — 직접 판단할 자료를 추가 확인해야 합니다."
        if len(text) > 360:
            text = text[:357].rstrip() + "…"
        items.append(AssessmentItem(claim_id=claim.claim_id, text=text, evidence_chunk_ids=list(dict.fromkeys(evidence_ids))))
    return items


def build_graph(llm: LLMClient, index: Any, *, mode: str = "rag_filter"):
    """주입된 모델·검색 인덱스로 실행 가능한 그래프를 만든다."""
    config = load_config()
    if mode not in {"llm_only", "rag", "rag_filter"}:
        raise ValueError(f"unknown evaluation mode: {mode}")

    def extract(state: PipelineState) -> dict[str, Any]:
        if outside_scope(state["period"]):
            return {"drafts": [], "extraction_failed": False}
        try:
            drafts = _twice(lambda: extract_claims(state["synopsis"], llm, state.get("tool_context")))
            failed = False
        except Exception:
            drafts = [ClaimDraft(
                claim_id="C1", text=state["synopsis"], category="기타",
                fictional_exempt=False, assumptions=[],
            )]
            failed = True
        _log("extract_claims", claims=len(drafts), errors=int(failed))
        return {"drafts": drafts, "extraction_failed": failed}

    def period(state: PipelineState) -> dict[str, Any]:
        resolved, questions = resolve_period(state["synopsis"], state.get("period_hint"))
        _log("resolve_period", questions=len(questions))
        return {"period": resolved, "questions": questions}

    def retrieve(state: PipelineState) -> dict[str, Any]:
        results: dict[str, list[Chunk]] = {}
        if mode != "llm_only" and not state["questions"] and not state["extraction_failed"]:
            period_range = PeriodRange(start=state["period"].start, end=state["period"].end)
            for draft in state["drafts"]:
                if draft.fictional_exempt:
                    continue
                results[draft.claim_id] = initial_candidates(
                    index, draft, period_range if mode == "rag_filter" else None, config.top_k,
                )
        _log("retrieve", chunks=sum(map(len, results.values())))
        return {"retrieved": results}

    def grade(state: PipelineState) -> dict[str, Any]:
        graded: dict[str, list[Evidence]] = {}
        retrieved = dict(state["retrieved"])
        expanded = 0
        wiki_used = 0
        for draft in state["drafts"]:
            if draft.fictional_exempt or state["questions"] or state["extraction_failed"]:
                continue
            chunks = retrieved.get(draft.claim_id, [])
            try:
                evidence = _twice(lambda: grade_evidence(draft.text, chunks, llm))
            except Exception:
                graded[draft.claim_id] = []
                continue
            if mode != "llm_only" and not any(
                item.supports in {"supports", "contradicts"} for item in evidence
            ):
                period_range = PeriodRange(start=state["period"].start, end=state["period"].end)
                extra = expanded_candidates(index, draft, period_range if mode == "rag_filter" else None, config.top_k, chunks)
                extra.extend(shared_candidates(draft, state["drafts"], retrieved, {chunk.chunk_id for chunk in [*chunks, *extra]}))
                if extra:
                    try:
                        evidence.extend(_twice(lambda: grade_evidence(draft.text, extra, llm)))
                        chunks = [*chunks, *extra]
                        retrieved[draft.claim_id] = chunks
                        expanded += 1
                    except Exception:
                        pass
            if mode != "llm_only" and not any(
                item.supports in {"supports", "contradicts"} for item in evidence
            ):
                wiki_search = getattr(index, "search_wikipedia", None)
                if wiki_search is not None:
                    wiki_query = " ".join(draft.search_terms).strip() or draft.text
                    wiki_hits = wiki_search(wiki_query, 2)
                    wiki_chunks = [hit.chunk for hit in wiki_hits]
                    if wiki_chunks:
                        try:
                            evidence.extend(_twice(lambda: grade_evidence(draft.text, wiki_chunks, llm)))
                            retrieved[draft.claim_id] = [*chunks, *wiki_chunks]
                            wiki_used += 1
                        except Exception:
                            pass
            graded[draft.claim_id] = evidence
        _log("grade_evidence", evidence=sum(map(len, graded.values())), expanded=expanded, wiki_used=wiki_used)
        return {"evidence": graded, "retrieved": retrieved}

    def judge_claims(state: PipelineState) -> dict[str, Any]:
        judgments: dict[str, Judgment] = {}
        if not state["questions"] and not state["extraction_failed"]:
            period_range = PeriodRange(start=state["period"].start, end=state["period"].end)
            for draft in state["drafts"]:
                if draft.fictional_exempt:
                    continue
                evidence = state["evidence"].get(draft.claim_id, [])
                try:
                    judgments[draft.claim_id] = _twice(
                        lambda: judge(draft.text, period_range, evidence, llm)
                    )
                except Exception:
                    judgments[draft.claim_id] = Judgment(
                        verdict="insufficient", reason="판정 모델의 응답을 확인하지 못했습니다.",
                        conditions=[], limitations=["모델 응답 오류"], alternatives=[],
                    )
        _log("judge", judgments=len(judgments))
        return {"judgments": judgments}

    def guardrails(state: PipelineState) -> dict[str, Any]:
        claims: list[Claim] = []
        period_range = PeriodRange(start=state["period"].start, end=state["period"].end)
        for draft in state["drafts"]:
            evidence = state["evidence"].get(draft.claim_id, [])
            if draft.fictional_exempt:
                judgment = Judgment(
                    verdict="exempt", reason="허구 설정이므로 역사적 사실로 판정하지 않습니다.",
                    conditions=[], limitations=[], alternatives=[],
                )
            elif state["questions"]:
                judgment = Judgment(
                    verdict="clarify", reason="시기를 확인해야 판정할 수 있습니다.",
                    conditions=[], limitations=[], alternatives=[],
                )
            elif state["extraction_failed"]:
                judgment = Judgment(
                    verdict="insufficient", reason="주장을 구조화하지 못해 판정을 보류합니다.",
                    conditions=[], limitations=["주장 추출 오류"], alternatives=[],
                )
            else:
                judgment = state["judgments"][draft.claim_id]
            claim = Claim(
                claim_id=draft.claim_id, text=draft.text, category=draft.category,
                period=period_range, verdict=judgment.verdict, reason=judgment.reason,
                conditions=[*judgment.conditions, *draft.assumptions],
                limitations=judgment.limitations, evidence=evidence,
                alternatives=judgment.alternatives, check_type=draft.check_type,
            )
            chunks = {chunk.chunk_id: chunk for chunk in state["retrieved"].get(draft.claim_id, [])}
            claims.append(verify(claim, chunks, fictional_exempt=draft.fictional_exempt))
        _log("verify_guardrails", claims=len(claims))
        return {"claims": claims}

    def compose(state: PipelineState) -> dict[str, Any]:
        if outside_scope(state["period"]):
            return {"result": outside_scope_result(state["synopsis"], state["period"])}
        counts = {field: sum(claim.verdict == field for claim in state["claims"]) for field in Summary.model_fields}
        result = CheckResult(
            synopsis=state["synopsis"], period=state["period"],
            needs_clarification=state["questions"], claims=state["claims"],
            summary=Summary(**counts), overall_assessment=_overall_assessment(state["claims"]),
            assessment_items=_assessment_items(state["claims"]),
        )
        _log("compose_report", claims=len(result.claims))
        return {"result": result}

    graph = StateGraph(PipelineState)
    for name, function in (
        ("extract_claims", extract), ("resolve_period", period),
        ("retrieve", retrieve), ("grade_evidence", grade),
        ("judge", judge_claims), ("verify_guardrails", guardrails),
        ("compose_report", compose),
    ):
        graph.add_node(name, function)
    graph.add_edge(START, "resolve_period")
    graph.add_edge("resolve_period", "extract_claims")
    graph.add_edge("extract_claims", "retrieve")
    graph.add_edge("retrieve", "grade_evidence")
    graph.add_edge("grade_evidence", "judge")
    graph.add_edge("judge", "verify_guardrails")
    graph.add_edge("verify_guardrails", "compose_report")
    graph.add_edge("compose_report", END)
    return graph.compile()
