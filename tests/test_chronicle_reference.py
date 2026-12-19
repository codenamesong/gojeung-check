from __future__ import annotations

import io
import sqlite3
from pathlib import Path
from zipfile import ZipFile

from src.chronicle_reference import build_chronicle_index, search_local


def test_chronicle_preserves_text_without_declaring_event_date(tmp_path: Path) -> None:
    workbook = io.BytesIO()
    with ZipFile(workbook, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row><c r="A1" t="inlineStr"><is><t>레벨아이디</t></is></c></row><row><c r="A2" t="inlineStr"><is><t>kc_i400010_0020</t></is></c><c r="B2" t="inlineStr"><is><t>kc_i400010</t></is></c><c r="F2" t="inlineStr"><is><t>신문</t></is></c><c r="J2" t="inlineStr"><is><t>1926년 기사와 1950년 기사</t></is></c></row></sheetData></worksheet>')
    source = tmp_path / "chronicle.zip"
    with ZipFile(source, "w") as archive:
        archive.writestr("chronicle.xlsx", workbook.getvalue())
    output = tmp_path / "chronicle.sqlite3"
    assert build_chronicle_index(source, output, 1910, 1945) == (1, 1)
    result = search_local(output, ["신문", "1926"])
    assert len(result) == 1 and result[0]["mentioned_years"] == "[1926]"
    assert "event_date_start" not in result[0]
    with sqlite3.connect(output) as db:
        assert db.execute("SELECT body FROM chronicle").fetchone()[0] == "1926년 기사와 1950년 기사"
