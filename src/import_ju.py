"""사용자가 받은 중추원조사자료 ZIP에서 선택한 번역 본문만 로컬 JSONL로 옮긴다."""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Mapping
from zipfile import ZipFile


SELECTED: dict[str, tuple[str, ...]] = {
    "ju_003.xml": (
        "ju_003_0020_0020_0040",  # 작물과 지주
        "ju_003_0020_0020_0090",  # 병작 계약
        "ju_003_0020_0030_0050",  # 소작료
        "ju_003_0020_0030_0100",  # 흉작과 소작료
    ),
    "ju_008.xml": (
        "ju_008_0030_0010_0010",  # 상호
        "ju_008_0030_0010_0020",  # 상업 장부
        "ju_008_0030_0010_0030",  # 상업 사용인
    ),
}
PERIOD_FILES = (
    "ju_022.xml",  # 1907 황해도
    "ju_008.xml",  # 1908 안성
    "ju_037.xml",  # 1908 동래
    "ju_044.xml",  # 1908 국유지
    "ju_006.xml",  # 1909 대구
    "ju_009.xml",  # 1909 평안북도
    "ju_013.xml",  # 1909 법전조사국 보고서
    "ju_003.xml",  # 1910 공주
    "ju_027.xml",  # 1910 제례
    "ju_030.xml",  # 1910 인삼 재배지
    "ju_039.xml",  # 1910 보(洑)
    "ju_045.xml",  # 1910 영급전
)
REGIONS = {
    "ju_003.xml": "공주",
    "ju_006.xml": "대구",
    "ju_008.xml": "안성",
    "ju_009.xml": "평안북도",
    "ju_022.xml": "황해도",
    "ju_030.xml": "개성·풍덕·장단",
    "ju_037.xml": "동래",
    "ju_045.xml": "개성·풍덕·장단·파주",
}
TOPICS = {
    "ju_003.xml": ["경제", "소작", "생활사"],
    "ju_008.xml": ["경제", "상업", "생활사"],
    "ju_006.xml": ["생활사", "관습"],
    "ju_009.xml": ["생활사", "관습"],
    "ju_013.xml": ["생활사", "관습"],
    "ju_022.xml": ["경제", "토지", "관습"],
    "ju_027.xml": ["풍속", "제례"],
    "ju_030.xml": ["경제", "농업"],
    "ju_037.xml": ["생활사", "관습"],
    "ju_039.xml": ["경제", "농업", "수리"],
    "ju_044.xml": ["경제", "토지"],
    "ju_045.xml": ["경제", "토지"],
}
LICENSE = (
    "공공누리 제4유형(출처표시·비상업·변경금지): "
    "https://www.data.go.kr/data/15153233/fileData.do"
)
OMIT_TAGS = {"annotation", "number"}


def _visible_text(node: ET.Element) -> str:
    """본문과 색인 표기를 보존하고 편집 주석·쪽수는 제외한다."""
    parts = [node.text or ""]
    for child in node:
        if child.tag not in OMIT_TAGS:
            parts.append(_visible_text(child))
        parts.append(child.tail or "")
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _issued_date(value: str | None) -> str | None:
    """XML의 99 표시를 미상 월·일로 취급한다."""
    if not value:
        return None
    parts = value.split("-")
    if not parts[0].isdigit() or len(parts[0]) != 4:
        return None
    known = [parts[0]]
    for part in parts[1:]:
        if part == "99":
            break
        if not part.isdigit() or len(part) != 2:
            break
        known.append(part)
    return "-".join(known)


def convert_selected(
    zip_path: Path, selections: Mapping[str, tuple[str, ...]] = SELECTED
) -> list[dict[str, object]]:
    """지정 ID를 읽는다. ID 목록이 비면 해당 XML의 본문 항목을 모두 읽는다."""
    records: list[dict[str, object]] = []
    with ZipFile(zip_path) as archive:
        for xml_name, selected_ids in selections.items():
            root = ET.fromstring(archive.read(xml_name))
            biblio = root.find("./front/biblioData")
            if biblio is None or biblio.get("type") != "번역문제공자료":
                raise ValueError(f"번역 본문 자료가 아닙니다: {xml_name}")
            volume_title = root.findtext("./front/biblioData/title/mainTitle") or xml_name
            author = root.findtext("./front/biblioData/creator/author/name") or "작성자 미상"
            issued = root.find("./front/biblioData/publication/dateIssued")
            published_at = _issued_date(issued.get("date") if issued is not None else None)
            if not published_at:
                raise ValueError(f"발행일 미상: {xml_name}")
            nodes = {node.get("id"): node for node in root.iter() if node.get("id")}
            parents = {child: parent for parent in root.iter() for child in parent}
            source_ids = selected_ids or tuple(
                node.get("id")
                for node in root.iter()
                if node.tag.startswith("level")
                and node.get("id")
                and "$" not in (node.get("id") or "")
                and node.findall("./text/content/paragraph")
            )

            for source_id in source_ids:
                assert source_id is not None
                node = nodes.get(source_id)
                if node is None:
                    raise ValueError(f"사료 ID가 없습니다: {source_id}")
                paragraphs = [
                    _visible_text(paragraph)
                    for paragraph in node.findall("./text/content/paragraph")
                ]
                text = "\n\n".join(paragraph for paragraph in paragraphs if paragraph)
                if not text or text == "※ 목차만 제공되는 자료입니다.":
                    if selected_ids:
                        raise ValueError(f"본문이 없는 사료입니다: {source_id}")
                    continue
                if not selected_ids and len(text) < 100 and re.search(
                    r"같음|上同|同前|前郡|앞과 동일", text
                ):
                    # 앞 항목을 보지 않으면 뜻이 정해지지 않는 짧은 참조문은 독립 근거에서 제외한다.
                    continue

                headings: list[str] = []
                current: ET.Element | None = node
                while current is not None and current is not root:
                    heading = current.findtext("./front/biblioData/title/mainTitle")
                    if heading:
                        headings.append(heading.strip())
                    current = parents.get(current)
                headings.reverse()
                records.append(
                    {
                        "title": f"{volume_title} (번역) / {' / '.join(headings)}",
                        "text": text,
                        "url": f"https://db.history.go.kr/id/{source_id}",
                        "source_type": "other",
                        "evidence_type": "direct_record",
                        "event_date_start": None,
                        "event_date_end": None,
                        "valid_from": None,
                        "valid_to": None,
                        "published_at": published_at,
                        "region": REGIONS.get(xml_name),
                        "topic": TOPICS.get(xml_name, []),
                        "license": LICENSE,
                        "attribution": (
                            f"{author}, 『{volume_title}』, {published_at or '발행일 미상'}, "
                            "국사편찬위원회 한국사데이터베이스(번역문)"
                        ),
                        "source_id": source_id,
                    }
                )
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="로컬 중추원조사자료 ZIP에서 지정한 번역 본문 추출")
    parser.add_argument("zip_path", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/raw/nih_ju_selected.jsonl"))
    args = parser.parse_args()
    records = convert_selected(args.zip_path, {name: () for name in PERIOD_FILES})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"{len(records)} documents written to {args.output}")


if __name__ == "__main__":
    main()
