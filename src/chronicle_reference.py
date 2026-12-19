"""한국사연대기 XLSX 원본을 보존한 로컬 열람 후보 목록을 생성한다."""

from __future__ import annotations

import argparse
import io
import json
import re
import sqlite3
import xml.etree.ElementTree as ET
from contextlib import closing
from pathlib import Path
from typing import Iterator
from zipfile import ZipFile

from src.config import load_config


NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
YEAR = re.compile(r"(?<!\d)(19\d{2})(?!\d)")
DATASET_URL = "https://www.data.go.kr/data/15155532/fileData.do"
INDEX_NAME = "chronicle_local_reference.sqlite3"


def rows_from_zip(path: Path) -> Iterator[dict[str, str]]:
    """제공 파일의 OOXML에서 문자열 셀을 그대로 읽는다."""
    with ZipFile(path) as archive:
        member = next(name for name in archive.namelist() if name.endswith(".xlsx"))
        with ZipFile(io.BytesIO(archive.read(member))) as workbook:
            strings: list[str] = []
            if "xl/sharedStrings.xml" in workbook.namelist():
                shared = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
                strings = ["".join(t.text or "" for t in si.findall(".//m:t", NS)) for si in shared.findall("m:si", NS)]
            root = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
            for row in root.findall("m:sheetData/m:row", NS):
                cells: dict[str, str] = {}
                for cell in row.findall("m:c", NS):
                    column = re.sub(r"\d+", "", cell.get("r", ""))
                    value = cell.findtext("m:v", default="", namespaces=NS)
                    if cell.get("t") == "s" and value:
                        value = strings[int(value)]
                    elif cell.get("t") == "inlineStr":
                        value = "".join(t.text or "" for t in cell.findall(".//m:t", NS))
                    cells[column] = value
                yield cells


def build_chronicle_index(path: Path, output: Path, first_year: int, last_year: int) -> tuple[int, int]:
    """본문 내 연도 언급만 검색 보조값으로 보관한다. 사건일로 취급하지 않는다."""
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".building.sqlite3")
    if temporary.exists():
        raise FileExistsError(f"임시 인덱스가 남아 있습니다: {temporary}")
    total = selected = 0
    try:
        with closing(sqlite3.connect(temporary)) as db:
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("BEGIN")
            db.execute("CREATE TABLE chronicle (id TEXT PRIMARY KEY, url TEXT, name TEXT, title TEXT, category TEXT, description TEXT, body TEXT, mentioned_years TEXT)")
            for row in rows_from_zip(path):
                row_id = row.get("A", "")
                if not re.fullmatch(r"kc_[inor]\d+_\d+", row_id):
                    continue
                total += 1
                body = row.get("J", "")
                years = sorted({int(year) for year in YEAR.findall(body) if first_year <= int(year) <= last_year})
                if not years:
                    continue
                link_id = row.get("B", "")
                if not re.fullmatch(r"kc_[inor]\d+", link_id):
                    continue
                db.execute("INSERT INTO chronicle VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                    row_id, f"https://contents.history.go.kr/front/kc/view.do?levelId={link_id}",
                    row.get("F", ""), row.get("I", ""), row.get("E", ""), row.get("H", ""), body,
                    json.dumps(years),
                ))
                selected += 1
            db.commit()
        temporary.replace(output)
    finally:
        if temporary.exists():
            temporary.unlink()
    return total, selected


def search_local(path: Path, terms: list[str], top_k: int = 5) -> list[dict]:
    terms = list(dict.fromkeys(term.strip() for term in terms if term.strip()))[:6]
    if not path.is_file() or not terms:
        return []
    expression = "instr(name || ' ' || title || ' ' || body, ?) > 0"
    where = " AND ".join(expression for _ in terms)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(f"SELECT id, url, name, title, category, mentioned_years FROM chronicle WHERE {where} ORDER BY id LIMIT ?", [*terms, top_k]).fetchall()
    return [dict(row) for row in rows]


def main() -> None:
    parser = argparse.ArgumentParser(description="한국사연대기 XLSX 로컬 열람 후보 변환")
    parser.add_argument("zip_path", type=Path)
    args = parser.parse_args()
    config = load_config()
    output = config.processed_data_dir / INDEX_NAME
    total, selected = build_chronicle_index(args.zip_path, output, int(config.period_start[:4]), int(config.period_end[:4]))
    print(f"{total} total sections, {selected} local research candidates, {output}")


if __name__ == "__main__":
    main()
