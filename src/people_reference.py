"""근현대 인물 인명록에서 날짜가 명시된 활동을 별도 로컬 검색 자료로 제공한다."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import re
import sqlite3
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Iterator, Sequence
from zipfile import ZipFile

from src.config import load_config
from src.retrieve import _lower, _upper
from src.schemas import Chunk, PeriodRange
from src.term_aliases import normalize_hanja


DATASET_URL = "https://www.data.go.kr/data/15053626/fileData.do"
INDEX_NAME = "people_reference.sqlite3"
DATE_PREFIX = re.compile(r"^\s*(\d{4})\s*(?:년|年)(?:\s*(\d{1,2})\s*(?:월|月)(?:\s*(\d{1,2})\s*(?:일|日))?)?")
ISO_PREFIX = re.compile(r"^\s*(\d{4})[-.](\d{1,2})(?:[-.](\d{1,2}))?(?!\d)")
OTHER_YEAR = re.compile(r"(?<!\d)(?:18\d{2}|19\d{2}|20\d{2})(?!\d)")
ACTIVITY_KINDS = {"careerList": "경력", "schoolingList": "학력", "jobList": "직업"}


def _lines(paragraph: ET.Element) -> Iterator[str]:
    """XML의 명시된 행 경계를 보존하고 인라인 태그의 텍스트만 읽는다."""
    pieces: list[str] = []

    def visit(node: ET.Element) -> None:
        pieces.append(node.text or "")
        for child in node:
            if child.tag == "br":
                pieces.append("\n")
            else:
                visit(child)
            pieces.append(child.tail or "")

    visit(paragraph)
    for line in "".join(pieces).splitlines():
        if line.strip():
            yield line.strip()


def activity_date(line: str, period: PeriodRange) -> str | None:
    """명시된 연·월·일을 읽으며 다른 연대를 한 행에서 추정하지 않는다."""
    match = DATE_PREFIX.match(line) or ISO_PREFIX.match(line)
    if not match:
        return None
    year, month, day = match.groups()
    if any(value != year for value in OTHER_YEAR.findall(line[match.end():])):
        return None
    try:
        date(int(year), int(month or 1), int(day or 1))
    except ValueError:
        return None
    value = year + (f"-{int(month):02d}" if month else "") + (f"-{int(day):02d}" if day else "")
    return value if _lower(period.start) <= _lower(value) and _upper(value) <= _upper(period.end) else None


def person_chunks(zip_path: Path, period: PeriodRange) -> Iterator[Chunk]:
    csv.field_size_limit(10_000_000)
    with ZipFile(zip_path) as archive:
        path = next(name for name in archive.namelist() if name.endswith(".csv"))
        with io.TextIOWrapper(archive.open(path), encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                person_id = row.get("level_id", "").strip()
                name = row.get("main_title", "").strip()
                if not re.fullmatch(r"im_\d+_\d+", person_id) or not name or not row.get("level_xml"):
                    continue
                root = ET.fromstring(row["level_xml"])
                name_chi = (row.get("name_chi") or "").strip()
                title = f"{name} ({name_chi})" if name_chi else name
                seen: set[tuple[str, str]] = set()
                for group in root.findall("./history/*"):
                    if group.tag not in ACTIVITY_KINDS:
                        continue
                    for item in group:
                        source = (item.findtext("source") or "").strip()
                        for paragraph in item.findall("p"):
                            for line in _lines(paragraph):
                                occurred = activity_date(line, period)
                                if not occurred or len(line) > 800 or (occurred, line) in seen:
                                    continue
                                seen.add((occurred, line))
                                key = hashlib.sha256(f"{person_id}|{occurred}|{line}".encode()).hexdigest()[:16]
                                yield Chunk(
                                    chunk_id=f"people-{key}", doc_id=person_id,
                                    title=title, text=line, embed_text=f"{title}\n{line}",
                                    url=f"https://db.history.go.kr/id/{person_id}", source_type="other", evidence_type="retrospective",
                                    event_date_start=occurred, event_date_end=occurred,
                                    valid_from=None, valid_to=None, published_at=None, region=None,
                                    topic=["인물", ACTIVITY_KINDS[group.tag]],
                                    license="공공데이터포털 등록 자료(해당 파일판 이용조건 확인 필요)",
                                    attribution=f"국사편찬위원회, 한국근현대인물자료; 원 인명록: {source or '미상'}; {DATASET_URL}",
                                )


def build_people_index(zip_path: Path, output: Path, period: PeriodRange) -> tuple[int, int]:
    """원문 행과 정규화된 검색 사본을 SQLite에 원자적으로 보관한다."""
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".building.sqlite3")
    if temporary.exists():
        raise FileExistsError(f"이전 작업의 임시 인덱스가 남아 있습니다: {temporary}")
    count = 0
    people: set[str] = set()
    try:
        with closing(sqlite3.connect(temporary)) as db:
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("BEGIN")
            db.execute("CREATE TABLE people (id TEXT PRIMARY KEY, person_id TEXT NOT NULL, date_start TEXT NOT NULL, date_end TEXT NOT NULL, searchable TEXT NOT NULL, document TEXT NOT NULL)")
            db.execute("CREATE INDEX people_date ON people(date_start, date_end)")
            for chunk in person_chunks(zip_path, period):
                searchable = chunk.embed_text + "\n" + normalize_hanja(chunk.embed_text)
                # 단순 부분 문자열 검색에 공백·기호 차이도 대응한다.
                searchable = re.sub(r"\s+", "", searchable).lower()
                db.execute("INSERT OR IGNORE INTO people VALUES (?, ?, ?, ?, ?, ?)",
                           (chunk.chunk_id, chunk.doc_id, _lower(chunk.event_date_start).isoformat(), _upper(chunk.event_date_end).isoformat(), searchable, chunk.model_dump_json()))
                count += 1
                people.add(chunk.doc_id)
            db.commit()
        temporary.replace(output)
    finally:
        if temporary.exists():
            temporary.unlink()
    return count, len(people)


class PeopleReference:
    def __init__(self, path: Path) -> None:
        self.path = path

    def search(self, terms: Sequence[str], period: PeriodRange | None, top_k: int = 2) -> list[Chunk]:
        if not self.path.is_file() or top_k < 1:
            return []
        normalized = list(dict.fromkeys(re.sub(r"\s+", "", term).lower() for term in terms if len(term.strip()) >= 2 and not re.search(r"\d|[？?]", term)))[:6]
        if not normalized:
            return []
        filters = ["instr(searchable, ?) > 0" for _ in normalized]
        score = " + ".join(f"CASE WHEN {expression} THEN 1 ELSE 0 END" for expression in filters)
        where = " OR ".join(filters)
        args: list[str | int] = [*normalized, *normalized]
        if period:
            where = f"({where}) AND date_start <= ? AND date_end >= ?"
            args.extend([_upper(period.end).isoformat(), _lower(period.start).isoformat()])
        args.append(top_k * 8)
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute(f"SELECT document, {score} AS matched FROM people WHERE {where} ORDER BY matched DESC, date_start, id LIMIT ?", args).fetchall()
        result: list[Chunk] = []
        seen: set[str] = set()
        for document, matched in rows:
            # 수식어가 여러 개여도 단일 직업·활동어 일치 후보를 버리지 않는다.
            chunk = Chunk.model_validate_json(document)
            if chunk.doc_id in seen:
                continue
            result.append(chunk)
            seen.add(chunk.doc_id)
            if len(result) == top_k:
                break
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description="일제강점기 인물 자료의 날짜 명시 활동 검색 DB 생성")
    parser.add_argument("zip_path", type=Path)
    args = parser.parse_args()
    config = load_config()
    output = config.processed_data_dir / INDEX_NAME
    count, people = build_people_index(args.zip_path, output, PeriodRange(start=config.period_start, end=config.period_end))
    print(f"{count} activity records, {people} people, {output}")


if __name__ == "__main__":
    main()
