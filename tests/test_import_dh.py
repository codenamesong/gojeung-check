"""자료대한민국사 로컬 변환의 시기와 출처 분리를 확인한다."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from src.import_dh import convert_volume


def test_convert_volume_filters_by_event_date_and_separates_later_sources(
    tmp_path: Path,
) -> None:
    def item(item_id: str, event: str, source: str, issued: str) -> str:
        return (
            f'<level5 id="{item_id}"><front><biblioData>'
            f'<title><mainTitle>사료 {item_id}</mainTitle></title>'
            f'<date><dateOccured date="{event}"/></date>'
            f'<source><mainTitle>{source}</mainTitle><dateIssued>{issued}</dateIssued></source>'
            f'</biblioData></front><text><content><paragraph>원문 {item_id}</paragraph>'
            '</content></text></level5>'
        )

    xml = (
        '<item><level1 id="dh_001">'
        + item("before_start", "1910-07-31", "신문", "1910년 07월 31일")
        + item("start", "1910-08-01", "신문", "1910년 08월 01일")
        + item("in", "1945-08-31", "서울신문", "1946년 01월 01일")
        + item("later", "1945-08-02", "한국일보", "1955년 08월 18일")
        + item("yearbook", "1945-08-03", "1948년 조선경제연보", "1945년 08월 03일")
        + item("september", "1945-09-01", "서울신문", "1945년 09월 01일")
        + item("out", "1946-01-01", "서울신문", "1946년 01월 01일")
        + '</level1></item>'
    )
    zip_path = tmp_path / "records.zip"
    with ZipFile(zip_path, "w") as archive:
        archive.writestr("dh_001.xml", xml)

    records = convert_volume(zip_path)
    assert len(records) == 4
    by_title = {record["title"]: record for record in records}
    assert by_title["사료 start"]["event_date_start"] == "1910-08-01"
    assert by_title["사료 in"]["event_date_start"] == "1945-08-31"
    assert by_title["사료 in"]["published_at"] == "1946-01-01"
    assert by_title["사료 in"]["source_type"] == "newspaper"
    assert by_title["사료 later"]["evidence_type"] == "retrospective"
    assert by_title["사료 yearbook"]["evidence_type"] == "retrospective"
    assert by_title["사료 yearbook"]["published_at"] is None
    assert by_title["사료 in"]["url"].endswith("levelId=in")
