"""로컬 《일제침략하 한국36년사》 ZIP의 날짜별 항목을 JSONL로 변환한다."""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import Iterator
from zipfile import ZipFile


START_YEAR = 1910
START_MONTH = 8
END_YEAR = 1945
END_MONTH = 8
DATASET_URL = "https://www.data.go.kr/data/15100189/fileData.do"
LICENSE = "이용조건 재확인 필요: 공공데이터포털 제1유형 표기와 설명문 상충"


def _event_date(raw: str | None) -> str | None:
    """XML의 99(미상 월·일)를 빼고 확인 가능한 정밀도까지만 남긴다."""
    if raw is None:
        return None
    parts = raw.split("-")
    if len(parts) != 3 or any(not re.fullmatch(r"\d{2,4}", part) for part in parts):
        return None
    year, month, day = (int(part) for part in parts)
    if not START_YEAR <= year <= END_YEAR:
        return None
    if month == 99 and day == 99:
        return str(year) if START_YEAR < year < END_YEAR else None
    if not 1 <= month <= 12:
        return None
    if year == START_YEAR and month < START_MONTH:
        return None
    if year == END_YEAR and month > END_MONTH:
        return None
    if day == 99:
        return f"{year:04d}-{month:02d}"
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _paragraph_text(node: ET.Element) -> str:
    return re.sub(r"\s+", " ", "".join(node.itertext())).strip()


def iter_records(zip_path: Path) -> Iterator[dict[str, object]]:
    """13권의 본문 항목만 순서대로 읽어 후대 편찬물로 표시한다."""
    with ZipFile(zip_path) as archive:
        names = sorted(
            name
            for name in archive.namelist()
            if re.fullmatch(r"su_\d{3}\.xml", name)
        )
        if not names:
            raise ValueError("ZIP에 su_###.xml이 없습니다")
        for xml_name in names:
            root = ET.fromstring(archive.read(xml_name))
            volume = root if root.tag == "level1" else root.find("level1")
            if volume is None:
                raise ValueError(f"권 본문이 없습니다: {xml_name}")
            volume_title = volume.findtext("./front/biblioData/title/mainTitle") or xml_name
            issued = volume.find("./front/biblioData/publication/dateIssued")
            raw_issued = issued.get("date") if issued is not None else None
            published_at = raw_issued if raw_issued and re.fullmatch(r"\d{4}", raw_issued) else None

            for item in volume.iter("level5"):
                occurred = item.find("./front/biblioData/date/dateOccured")
                event_date = _event_date(occurred.get("date") if occurred is not None else None)
                if event_date is None:
                    continue
                item_id = item.get("id")
                title = item.findtext("./front/biblioData/title/mainTitle")
                if not item_id or not title:
                    raise ValueError(f"항목 ID 또는 제목 누락: {xml_name}")
                paragraphs = [
                    _paragraph_text(node) for node in item.findall("./text/content/paragraph")
                ]
                body = "\n\n".join(paragraph for paragraph in paragraphs if paragraph)
                if not body:
                    raise ValueError(f"항목 본문 누락: {item_id}")
                topics = list(
                    dict.fromkeys(
                        (node.text or "").split("＞", 1)[0].strip()
                        for node in item.findall("./front/biblioData/subjectClass")
                        if (node.text or "").strip()
                    )
                )
                yield {
                    "title": title.strip(),
                    "text": body,
                    "url": f"https://db.history.go.kr/id/{item_id}",
                    "source_type": "other",
                    "evidence_type": "retrospective",
                    "event_date_start": event_date,
                    "event_date_end": event_date,
                    "valid_from": None,
                    "valid_to": None,
                    "published_at": published_at,
                    "region": None,
                    "topic": topics,
                    "license": LICENSE,
                    "attribution": f"국사편찬위원회, 《{volume_title}》; 데이터셋: {DATASET_URL}",
                }


def main() -> None:
    parser = argparse.ArgumentParser(description="일제침략하 한국36년사 ZIP 변환")
    parser.add_argument("zip_path", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/raw/su_through_1945_08.jsonl"))
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with args.output.open("w", encoding="utf-8") as stream:
        for record in iter_records(args.zip_path):
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    print(f"{count} records written to {args.output}")


if __name__ == "__main__":
    main()
