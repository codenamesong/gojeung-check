from pathlib import Path

from scripts.create_supabase_subset import ALWAYS_INCLUDE_ATTRIBUTIONS, create_subset
from src.schemas import Chunk


def _chunk(chunk_id: str, doc_id: str, *, evidence_type: str, attribution: str | None = None) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        doc_id=doc_id,
        title=doc_id,
        text=f"text for {chunk_id}",
        url=None,
        source_type="other",
        evidence_type=evidence_type,
        event_date_start=None,
        event_date_end=None,
        valid_from=None,
        valid_to=None,
        published_at=None,
        region=None,
        topic=["3.1운동"],
        license="이용허락범위 제한 없음",
        attribution=attribution,
        embed_text=f"{doc_id}\ntext for {chunk_id}",
    )


def test_subset_keeps_all_monthly_activist_records(tmp_path: Path) -> None:
    source = tmp_path / "chunks.jsonl"
    output = tmp_path / "subset.jsonl"
    monthly_source = next(iter(ALWAYS_INCLUDE_ATTRIBUTIONS))
    chunks = [
        _chunk("activist-1", "activist", evidence_type="retrospective", attribution=monthly_source),
        _chunk("activist-2", "activist", evidence_type="retrospective", attribution=monthly_source),
        _chunk("ordinary-1", "ordinary", evidence_type="retrospective"),
    ]
    source.write_text("".join(f"{chunk.model_dump_json()}\n" for chunk in chunks), encoding="utf-8")

    count, documents = create_subset(source, output, target_chunks=1)

    selected = [Chunk.model_validate_json(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert count == 2
    assert documents == 1
    assert [chunk.chunk_id for chunk in selected] == ["activist-1", "activist-2"]
