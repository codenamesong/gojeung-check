"""일제강점기 한국사 학습 도우미 Streamlit 화면."""

from __future__ import annotations

from functools import lru_cache

import streamlit as st

from src.history_tutor import TutorTurn, answer_history_question
from src.llm import UpstageLLM


@lru_cache(maxsize=1)
def _runtime() -> UpstageLLM:
    return UpstageLLM()


def _render_turn(turn: TutorTurn) -> None:
    st.markdown(turn.answer)
    if turn.sources:
        st.markdown("**참고 자료**")
        seen_sources: set[tuple[str, str | None]] = set()
        for hit in turn.sources:
            source = hit.chunk
            source_key = (source.title, source.url)
            if source_key in seen_sources:
                continue
            seen_sources.add(source_key)
            label = f"{source.title} · {source.attribution or source.source_type}"
            if source.url:
                st.markdown(f"- [{label}]({source.url})")
            else:
                st.markdown(f"- {label}")
    report = turn.tool_report
    if report is None:
        st.caption("도구 호출: 없음")
        return
    st.caption(f"도구 호출: `{report.name}`")
    with st.expander("도구 결과 보기", expanded=True):
        st.caption(f"검색어: {report.query}")
        if not report.hits:
            st.info("검색 결과가 없습니다.")
        for hit in report.hits:
            st.markdown(f"**{hit.chunk.title}** · `{hit.chunk.chunk_id}`")
            st.write(hit.chunk.text)
            if hit.chunk.url:
                st.markdown(f"[원문 출처]({hit.chunk.url})")


def main() -> None:
    st.set_page_config(page_title="일제강점기 한국사 학습 도우미", page_icon="📚", layout="centered")
    st.title("일제강점기 한국사 학습 도우미")
    st.caption("1910년 8월부터 1945년 8월까지의 한국사를 질문하고, 자료 근거를 확인하며 공부해 보세요.")
    st.write("예: `유관순의 3·1운동 활동을 설명해 줘` · `김마리아가 참여한 독립운동은 무엇이야?`")

    if "tutor_messages" not in st.session_state:
        st.session_state.tutor_messages = []

    for message in st.session_state.tutor_messages:
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                st.markdown(message["content"])
            else:
                _render_turn(message["turn"])

    question = st.chat_input("일제강점기 한국사에 대해 질문해 보세요")
    if not question:
        return

    st.session_state.tutor_messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        try:
            llm = _runtime()
            with st.spinner("질문과 관련된 역사 자료를 찾고 있어요..."):
                turn = answer_history_question(question, llm)
            _render_turn(turn)
            st.session_state.tutor_messages.append({"role": "assistant", "turn": turn})
        except Exception as exc:
            st.error(f"답변을 만드는 중 문제가 생겼어요: {exc}")


if __name__ == "__main__":
    main()
