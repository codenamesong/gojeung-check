"""로컬 중추원 XML 변환에서 본문·날짜·출처가 유지되는지 검증한다."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

import pytest

from src.import_ju import _issued_date, convert_selected


SOURCE_ID = "ju_003_0020_0020_0040"


def _zip_with_xml(path: Path, material_type: str, body: str) -> None:
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<level1 id="ju_003"><front><biblioData type="{material_type}">
<title><mainTitle>공주 조사보고서</mainTitle></title>
<creator><author><name>작성자</name></author></creator>
<publication><dateIssued date="1910-05-99">1910년 5월</dateIssued></publication>
</biblioData></front><level2 id="ju_003_0020">
<front><biblioData><title><mainTitle>소작</mainTitle></title></biblioData></front>
<level4 id="{SOURCE_ID}"><front><biblioData><title><mainTitle>작물과 지주</mainTitle>
</title></biblioData></front><text><content>{body}</content></text></level4>
</level2></level1>"""
    with ZipFile(path, "w") as archive:
        archive.writestr("ju_003.xml", xml)


def test_convert_selected_preserves_record_and_separates_dates(tmp_path: Path) -> None:
    zip_path = tmp_path / "source.zip"
    _zip_with_xml(
        zip_path,
        "번역문제공자료",
        "<paragraph>소작인의 <index>수확</index>을 조사했다."
        "<annotation>편집자 설명</annotation> 다음 문장.</paragraph>",
    )

    records = convert_selected(zip_path, {"ju_003.xml": (SOURCE_ID,)})

    assert len(records) == 1
    record = records[0]
    assert record["url"] == f"https://db.history.go.kr/id/{SOURCE_ID}"
    assert "소작 / 작물과 지주" in str(record["title"])
    assert record["text"] == "소작인의 수확을 조사했다. 다음 문장."
    assert record["published_at"] == "1910-05"
    assert record["event_date_start"] is None
    assert record["evidence_type"] == "direct_record"


def test_convert_selected_rejects_toc_only(tmp_path: Path) -> None:
    zip_path = tmp_path / "toc.zip"
    _zip_with_xml(
        zip_path, "목차제공자료", "<paragraph>※ 목차만 제공되는 자료입니다.</paragraph>"
    )

    with pytest.raises(ValueError, match="번역 본문 자료가 아닙니다"):
        convert_selected(zip_path, {"ju_003.xml": (SOURCE_ID,)})


def test_auto_mode_keeps_only_text_bearing_section(tmp_path: Path) -> None:
    zip_path = tmp_path / "all.zip"
    _zip_with_xml(zip_path, "번역문제공자료", "<paragraph>공주의 소작 관습 본문.</paragraph>")

    records = convert_selected(zip_path, {"ju_003.xml": ()})

    assert len(records) == 1
    assert records[0]["source_id"] == SOURCE_ID


def test_auto_mode_skips_placeholder(tmp_path: Path) -> None:
    zip_path = tmp_path / "placeholder.zip"
    _zip_with_xml(
        zip_path, "번역문제공자료", "<paragraph>※ 목차만 제공되는 자료입니다.</paragraph>"
    )

    assert convert_selected(zip_path, {"ju_003.xml": ()}) == []


def test_auto_mode_skips_short_cross_reference(tmp_path: Path) -> None:
    zip_path = tmp_path / "reference.zip"
    _zip_with_xml(zip_path, "번역문제공자료", "<paragraph>앞의 郡과 같음.</paragraph>")

    assert convert_selected(zip_path, {"ju_003.xml": ()}) == []


def test_issued_date_keeps_only_known_precision() -> None:
    assert _issued_date("1908-12-30") == "1908-12-30"
    assert _issued_date("1910-05-99") == "1910-05"
    assert _issued_date("1909-99-99") == "1909"
