"""시놉시스 고증 결과를 표시하는 Streamlit 화면."""

from __future__ import annotations

import inspect

import streamlit as st

from src.api import check, _runtime
from src.period_tool import PeriodToolReport, run_period_tool
from src.rag_qa import render_qa_page
from src.schemas import CheckResult, Claim


st.set_page_config(page_title="근대 한국사 고증 점검", page_icon="📚", layout="wide")

LABELS = {
    "possible": "✅ 가능",
    "conditional": "⚠️ 조건부",
    "anachronism": "❌ 시대착오",
    "insufficient": "❓ 근거 부족",
    "clarify": "🔎 확인 필요",
    "exempt": "⬜ 검증 제외",
}
EXAMPLES = (
    "1910년 8월, 타임슬립한 주인공이 노비로 양반집에서 일한다.",
    "1945년 8월, 경성의 학생이 전쟁이 끝났다는 소식을 듣는다.",
    "1931년 봄, 평양의 특정 주막에서 주인장이 매일 파인애플 잼을 판다.",
)
SOURCE_LABELS = {
    "wikipedia": "위키백과 · 보조 자료",
    "law": "법령 자료",
    "newspaper": "신문 자료",
    "paper": "연구 자료",
    "encyclopedia": "백과사전 · 해설",
    "other": "편찬·기타 자료",
}
EVIDENCE_LABELS = {
    "legal": "법령 기록", "direct_record": "당대 기록 발췌",
    "scholarly": "연구·해설", "personal": "개인 기록",
    "retrospective": "후대 서술",
}


def render_claim(claim: Claim) -> None:
    with st.container(border=True):
        st.subheader(f"{claim.claim_id} · {LABELS[claim.verdict]}")
        st.write(claim.text)
        kind = "역사 사실" if claim.check_type == "fact" else "창작 설정의 개연성"
        st.caption(f"{kind} · {claim.category} · {claim.period.start} ~ {claim.period.end}")
        if claim.reason:
            st.write(claim.reason)
        if claim.conditions:
            st.markdown("**조건**")
            for value in claim.conditions:
                st.write(f"- {value}")
        if claim.limitations:
            st.markdown("**한계**")
            for value in claim.limitations:
                st.write(f"- {value}")
        st.markdown("**근거**")
        if not claim.evidence:
            st.info("근거 없음")
        for item in claim.evidence:
            st.caption(f"{SOURCE_LABELS[item.source_type]} · {EVIDENCE_LABELS[item.evidence_type]} · {item.supports}")
            st.markdown(f"> {item.quote}")
            if item.url:
                st.markdown(f"[{item.title}]({item.url})")
            else:
                st.caption(item.title)
            if item.source_type == "wikipedia":
                st.caption(item.attribution or "위키백과 기여자")
                st.caption("[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)")
        if claim.alternatives:
            st.markdown("**대체안**")
            for alternative in claim.alternatives:
                st.write(f"- {alternative.text}")


def render_result(result: CheckResult) -> None:
    st.caption(f"판정 기간: {result.period.start} ~ {result.period.end} ({result.period.precision})")
    if result.out_of_scope:
        st.warning(result.overall_assessment)
        return
    if result.overall_assessment:
        with st.container(border=True):
            st.subheader("시놉시스 전체 요약")
            st.write(result.overall_assessment)
            claims = {claim.claim_id: claim for claim in result.claims}
            for heading, verdicts in (
                ("근거로 확인된 배경", {"possible"}),
                ("조건 또는 수정이 필요한 설정", {"conditional", "anachronism"}),
                ("추가 고증이 필요한 설정", {"insufficient", "clarify"}),
            ):
                selected = [item for item in result.assessment_items if item.claim_id in claims and claims[item.claim_id].verdict in verdicts]
                if not selected:
                    continue
                st.markdown(f"**{heading}**")
                for item in selected:
                    st.write(item.text)
                    for evidence_id in item.evidence_chunk_ids:
                        evidence = next((e for e in claims[item.claim_id].evidence if e.chunk_id == evidence_id and e.url), None)
                        if evidence:
                            st.markdown(f"[{evidence.title}]({evidence.url})")
    summary = result.summary
    columns = st.columns(6)
    for column, verdict in zip(columns, LABELS, strict=True):
        column.metric(LABELS[verdict], getattr(summary, verdict))
    if result.needs_clarification:
        st.warning("판정에 필요한 정보를 확인해 주세요.")
        for item in result.needs_clarification:
            st.write(f"**{item.question}** — {item.why_it_matters}")
    for claim in result.claims:
        render_claim(claim)


def main() -> None:
    st.title("근대 한국사 고증 점검")
    st.caption("자료 범위: 1910년 8월 ~ 1945년 8월. 입력한 시놉시스의 주장을 나누어 근거와 함께 확인합니다.")
    if "synopsis" not in st.session_state:
        st.session_state.synopsis = ""
    st.markdown("**예시 입력**")
    cols = st.columns(3)
    for index, (column, example) in enumerate(zip(cols, EXAMPLES, strict=True), 1):
        if column.button(f"예시 {index}", use_container_width=True):
            st.session_state.synopsis = example
    synopsis = st.text_area("시놉시스", key="synopsis", height=140, placeholder="예: 1923년 진주에서 형평사 창립 소식을 듣는다.")
    period_hint = st.text_input("시기 힌트 (선택)", placeholder="예: 1923-05")
    if st.button("고증 점검", type="primary", use_container_width=True):
        if not synopsis.strip():
            st.error("시놉시스를 입력해 주세요.")
            render_qa_page()
            return
        try:
            llm, index = _runtime()
            with st.spinner("원문을 검색하고 근거를 확인하는 중입니다..."):
                tool_report = run_period_tool(synopsis, llm)
                check_args = {"llm": llm, "index": index}
                if "tool_context" in inspect.signature(check).parameters:
                    check_args["tool_context"] = tool_report.context_for_model if tool_report else None
                result = check(synopsis, period_hint.strip() or None, **check_args)
        except Exception as exc:
            st.error(f"점검 중 오류가 발생했습니다: {exc}")
            render_qa_page()
            return
        st.session_state.result = result
        st.session_state.tool_report = tool_report
    if "result" in st.session_state:
        render_result(st.session_state.result)
        report: PeriodToolReport | None = st.session_state.get("tool_report")
        if report:
            st.markdown("**도구 호출**")
            st.code(report.name, language=None)
            st.write(report.result)
    st.divider()
    render_qa_page()


if __name__ == "__main__":
    main()
