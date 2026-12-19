"""편년체 XML에서 날짜 미상 표기를 실제 날짜로 오인하지 않는지 확인한다."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from src.import_su import iter_records


def test_iter_records_preserves_date_precision_and_compilation_type(tmp_path: Path) -> None:
    def item(item_id: str, event: str) -> str:
        return (
            f'<level5 id="{item_id}"><front><biblioData><title>'
            f'<mainTitle>항목 {item_id}</mainTitle></title><date>'
            f'<dateOccured date="{event}"/></date><subjectClass>'
            '경제 ＞ 산업</subjectClass></biblioData></front><text><content>'
            f'<paragraph>본문 {item_id}</paragraph></content></text></level5>'
        )

    xml = (
        '<level1 id="su_001"><front><biblioData><title><mainTitle>1권</mainTitle>'
        '</title><publication><dateIssued date="1978"/></publication>'
        '</biblioData></front>'
        + item("day", "1910-08-29")
        + item("month", "1910-08-99")
        + item("before_start", "1910-07-31")
        + item("unknown_1910", "1910-99-99")
        + item("year", "1911-99-99")
        + item("august_unknown_day", "1945-08-99")
        + item("after_cutoff", "1945-09-01")
        + item("unknown_1945", "1945-99-99")
        + item("outside", "1946-01-01")
        + '</level1>'
    )
    zip_path = tmp_path / "su.zip"
    with ZipFile(zip_path, "w") as archive:
        archive.writestr("su_001.xml", xml)

    records = list(iter_records(zip_path))
    assert [record["event_date_start"] for record in records] == [
        "1910-08-29", "1910-08", "1911", "1945-08"
    ]
    assert all(record["evidence_type"] == "retrospective" for record in records)
    assert records[0]["published_at"] == "1978"
    assert records[0]["topic"] == ["경제"]
    assert records[0]["url"] == "https://db.history.go.kr/id/day"
