"""과제용 RAG 문단 분리와 인용 검증 테스트."""

from pathlib import Path
from types import SimpleNamespace

from langchain_core.documents import Document

from src.rag_qa import (
    EXAMPLE_QUESTIONS,
    PASSAGE_EMBEDDING_MODEL,
    QUERY_EMBEDDING_MODEL,
    UpstageEmbeddingService,
    answer_question,
    load_paragraph_documents,
    split_paragraphs,
)


def test_data_document_is_split_into_numbered_paragraph_chunks() -> None:
    chunks = load_paragraph_documents()

    assert len(chunks) == 3
    assert [chunk.metadata["paragraph_number"] for chunk in chunks] == [1, 2, 3]
    assert all(chunk.metadata["source_url"].startswith("https://db.history.go.kr/") for chunk in chunks)
    assert "前記 三大國은 朝鮮人民의 노예상태에 유의하여" in chunks[2].page_content


def test_split_paragraphs_ignores_repeated_blank_lines(tmp_path: Path) -> None:
    document = tmp_path / "sample.txt"
    document.write_text("첫 문단\n\n\n둘째 문단\n", encoding="utf-8")

    assert split_paragraphs(document.read_text(encoding="utf-8")) == ["첫 문단", "둘째 문단"]


def test_upstage_embedding_uses_passage_and_query_models() -> None:
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[0.1, 0.2])])

    service = UpstageEmbeddingService.__new__(UpstageEmbeddingService)
    service.client = SimpleNamespace(embeddings=SimpleNamespace(create=create))

    assert service.embed_documents(["문단"]) == [[0.1, 0.2]]
    assert service.embed_query("질문") == [0.1, 0.2]
    assert calls[0]["model"] == PASSAGE_EMBEDDING_MODEL
    assert calls[1]["model"] == QUERY_EMBEDDING_MODEL


def test_answer_includes_only_source_paragraphs_selected_by_model() -> None:
    selected = Document(
        page_content="조선을 적당한 시기에 자주독립시킬 결의를 갖는다.",
        metadata={"paragraph_number": 3, "title": "카이로선언문", "source_url": "https://example.org/source"},
    )
    store = SimpleNamespace(similarity_search=lambda query, k: [selected])

    class LLM:
        def generate_structured(self, prompt, schema):
            return schema(answerable=True, answer="조선을 적당한 시기에 자주독립시키기로 결의했습니다.", paragraph_numbers=[3])

    result = answer_question(EXAMPLE_QUESTIONS[0], store=store, llm=LLM())

    assert result["answerable"] is True
    assert result["sources"] == [selected]
    assert "자주독립" in result["answer"]


def test_answer_rejects_model_citation_not_in_retrieved_chunks() -> None:
    selected = Document(page_content="카이로에서 공동 성명을 발표하였다.", metadata={"paragraph_number": 2})
    store = SimpleNamespace(similarity_search=lambda query, k: [selected])

    class LLM:
        def generate_structured(self, prompt, schema):
            return schema(answerable=True, answer="근거를 벗어난 답", paragraph_numbers=[99])

    result = answer_question("문서 내용은?", store=store, llm=LLM())

    assert result == {"answerable": False, "answer": "", "sources": []}
