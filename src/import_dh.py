"""사용자가 제공한 자료대한민국사 ZIP에서 범위 내 항목을 로컬 JSONL로 변환한다."""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from zipfile import ZipFile


START_DATE = date(1910, 8, 1)
END_DATE = date(1945, 8, 31)
DATASET_URL = "https://www.data.go.kr/data/15099108/fileData.do"
LICENSE = "공공누리 제1유형(출처표시, 인공지능 학습용)"
ISSUED_RE = re.compile(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일")


def _issued_date(raw: str | None) -> str | None:
    """원출처 발행일의 첫 완전한 날짜만 기록한다."""
    match = ISSUED_RE.search(raw or "")
    if match is None:
        return None
    try:
        return date(*(int(part) for part in match.groups())).isoformat()
    except ValueError:
        return None


def _paragraph_text(node: ET.Element) -> str:
    """XML 문단의 내부 표기를 보존하면서 공백만 정리한다."""
    return re.sub(r"\s+", " ", "".join(node.itertext())).strip()


def convert_volume(zip_path: Path) -> list[dict[str, object]]:
    """제1권의 항목 중 실제 사건일이 1910년 8월~1945년 8월인 본문만 읽는다."""
    with ZipFile(zip_path) as archive:
        volume = ET.fromstring(archive.read("dh_001.xml"))

    records: list[dict[str, object]] = []
    for item in volume.iter("level5"):
        occurred = item.find("./front/biblioData/date/dateOccured")
        raw_date = occurred.get("date") if occurred is not None else None
        try:
            event_date = date.fromisoformat(raw_date) if raw_date else None
        except ValueError:
            event_date = None
        if event_date is None or not START_DATE <= event_date <= END_DATE:
            continue

        item_id = item.get("id")
        title = item.findtext("./front/biblioData/title/mainTitle")
        if not item_id or not title:
            raise ValueError("범위 내 항목에 ID 또는 제목이 없습니다")
        paragraphs = [
            _paragraph_text(node) for node in item.findall("./text/content/paragraph")
        ]
        body = "\n\n".join(paragraph for paragraph in paragraphs if paragraph)
        if not body:
            raise ValueError(f"범위 내 항목에 본문이 없습니다: {item_id}")

        source_name = item.findtext("./front/biblioData/source/mainTitle")
        source_issued = item.findtext("./front/biblioData/source/dateIssued")
        published_at = _issued_date(source_issued)
        source_year_match = re.search(r"(19\d{2})년", source_name or "")
        source_year = int(source_year_match.group(1)) if source_year_match else None
        if source_year and published_at and source_year > int(published_at[:4]):
            # 예: 《1948년 조선경제연보》에 XML 발행일이 1945년으로 기재된 경우.
            published_at = None
        publication_year = int(published_at[:4]) if published_at else None
        # 나중에 회고·재인용된 기록을 당시의 직접 기록으로 취급하지 않는다.
        retrospective = any(
            year is not None and year > event_date.year + 1
            for year in (publication_year, source_year)
        )
        source_type = (
            "newspaper"
            if source_name and ("신문" in source_name or "일보" in source_name)
            else "other"
        )
        attribution = "국사편찬위원회, 《자료대한민국사 제1권》"
        if source_name:
            attribution += f"; 원출처: {source_name}"
        if source_issued:
            attribution += f" ({source_issued.strip()})"
        records.append(
            {
                "title": title.strip(),
                "text": body,
                "url": f"https://db.history.go.kr/contemp/level.do?levelId={item_id}",
                "source_type": source_type,
                "evidence_type": "retrospective" if retrospective else "direct_record",
                "event_date_start": event_date.isoformat(),
                "event_date_end": event_date.isoformat(),
                "valid_from": None,
                "valid_to": None,
                "published_at": published_at,
                "region": None,
                "topic": [],
                "license": LICENSE,
                "attribution": f"{attribution}; 데이터셋: {DATASET_URL}",
            }
        )
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="자료대한민국사 ZIP의 범위 내 항목 변환")
    parser.add_argument("zip_path", type=Path)
    parser.add_argument(
        "--output", type=Path, default=Path("data/raw/dh_through_1945_08.jsonl")
    )
    args = parser.parse_args()
    records = convert_volume(args.zip_path)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"{len(records)} records written to {args.output}")


if __name__ == "__main__":
    main()
