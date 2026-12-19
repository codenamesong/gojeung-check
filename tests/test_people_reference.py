from __future__ import annotations

import csv
import io
from pathlib import Path
from zipfile import ZipFile

from src.people_reference import PeopleReference, activity_date, build_people_index
from src.schemas import PeriodRange


PERIOD = PeriodRange(start="1910-08", end="1945-08")


def test_activity_uses_explicit_date_and_excludes_mixed_years() -> None:
    assert activity_date("1932年 7月 26日 通譯官 就任", PERIOD) == "1932-07-26"
    assert activity_date("1924년 조선일보 기자", PERIOD) == "1924"
    assert activity_date("1910년 관리 재직", PERIOD) is None
    assert activity_date("1945년 8월 교사", PERIOD) == "1945-08"
    assert activity_date("1945년 관리 재직", PERIOD) is None
    assert activity_date("1943년 입사, 1950년 사임", PERIOD) is None
    assert activity_date("교사로 재직", PERIOD) is None


def test_people_records_keep_source_and_explicit_date(tmp_path: Path) -> None:
    source = tmp_path / "people.zip"
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["level_id", "main_title", "name_chi", "level_xml"])
    writer.writeheader()
    writer.writerow({"level_id": "im_101_00001", "main_title": "시험 인물", "name_chi": "", "level_xml": '<person><history><careerList><career><p>1924년 경성 기자<br/>1946년 교사<br/>1945년 임명<br/>재직</p><source>시험 인명록, 5</source></career></careerList></history></person>'})
    with ZipFile(source, "w") as archive:
        archive.writestr("people.csv", buffer.getvalue())
    index_path = tmp_path / "people.sqlite3"
    assert build_people_index(source, index_path, PERIOD) == (1, 1)
    index = PeopleReference(index_path)
    hits = index.search(["경성", "기자"], PeriodRange(start="1924-01", end="1924-12"))
    assert len(hits) == 1 and hits[0].text == "1924년 경성 기자"
    # "유명한 기자"처럼 꾸밈말이 별도로 있어도 직업어로 후보를 찾는다.
    assert index.search(["유명한", "기자"], PeriodRange(start="1924-01", end="1924-12"))[0].text == "1924년 경성 기자"
    assert "시험 인명록, 5" in hits[0].attribution
    assert not index.search(["기자"], PeriodRange(start="1930-01", end="1930-12"))
