"""PDF OCR 초안에 사용자가 제공한 개요 본문을 쪽별로 덮어쓴다."""

from __future__ import annotations

import json
import re
from pathlib import Path

from src.import_nh import FIRST_CONTENT_PAGE


# 권: (쪽 범위, 페이지 머리말, 붙여넣기 파일명)
MANUAL_SOURCES: dict[int, tuple[range, str, str]] = {
    37: (range(1, 15), "서세 동점과 문호개방", "nh_037_overview_printed_1-14.txt"),
    38: (range(1, 12), "개화와 수구의 갈등", "nh_038_overview_printed_1-11.txt"),
    39: (range(1, 10), "제국주의의 침투와 동학농민전쟁", "nh_039_overview_printed_1-9.txt"),
    40: (range(1, 12), "청일전쟁과 갑오개혁", "nh_040_overview_printed_1-11.txt"),
    41: (range(1, 15), "열강의 이권침탈과 독립협회", "nh_041_overview_printed_1-14.txt"),
    42: (range(1, 11), "大韓帝國", "nh_042_overview_printed_1-10.txt"),
    43: (range(1, 11), "국권회복운동", "nh_043_overview_printed_1-10.txt"),
    44: (range(1, 10), "갑오개혁 이후의 사회․경제적 변동", "nh_044_overview_printed_1-9.txt"),
    45: (range(1, 11), "신문화 운동Ⅰ", "nh_045_overview_printed_1-10.txt"),
    46: (range(1, 10), "신문화운동 Ⅱ", "nh_046_overview_printed_1-9.txt"),
    47: (range(1, 18), "일제의 무단통치와 3․1운동", "nh_047_overview_printed_1-17.txt"),
    48: (range(1, 15), "임시정부의 수립과 독립전쟁", "nh_048_overview_printed_1-14.txt"),
    49: (range(1, 15), "민족운동의 분화와 대중운동", "nh_049_overview_printed_1-14.txt"),
    50: (range(1, 11), "전시체제와 민족운동", "nh_050_overview_printed_1-10.txt"),
    51: (range(1, 12), "민족문화의 수호와 발전", "nh_051_overview_printed_1-11.txt"),
}


def _page_header(page: int, title: str) -> re.Pattern[str]:
    if page == 1:
        return re.compile(
            r"(?m)(?:^1\r?\n개[ \t]*요(?:\r?\n|$)"
            r"|^1[ \t]+개[ \t]*요(?:\r?\n|$)"
            r"|^개[ \t]*요\r?\n(?=[ⅠI]))"
        )
    if page % 2:
        return re.compile(rf"(?m)^개\s*요\s*{page}(?=\s|$)")
    title_pattern = r"국권\s*회복운동" if title == "국권회복운동" else re.escape(title)
    return re.compile(rf"(?m)^{page}\s+{title_pattern}(?=\s|$)")


def split_manual_pages(text: str, pages: range, title: str) -> dict[int, str]:
    """쪽 머리말로 분리하고 빠진 쪽이나 비정상적으로 짧은 쪽을 거부한다."""
    text = re.sub(r'^<pasted_content id="[^"]+">\s*', "", text)
    text = re.sub(r'\s*</pasted_content id="[^"]+">\s*$', "", text)
    markers: list[tuple[int, int]] = []
    position = 0
    for page in pages:
        match = _page_header(page, title).search(text, position)
        if match is None:
            raise ValueError(f"붙여넣기에서 {page}쪽 머리말을 찾지 못했습니다")
        markers.append((page, match.start()))
        position = match.end()
    result: dict[int, str] = {}
    for index, (page, start) in enumerate(markers):
        end = markers[index + 1][1] if index + 1 < len(markers) else len(text)
        body = text[start:end].strip()
        if len(body) < 100:
            raise ValueError(f"붙여넣기 {page}쪽 본문이 너무 짧습니다")
        result[page] = body
    return result


def curate(
    ocr_path: Path, manual_dir: Path, output_path: Path
) -> tuple[int, int]:
    """목차 페이지를 빼고 수기 제공 본문을 교체한다. (전체 쪽, 교체 쪽)"""
    records = [
        json.loads(line)
        for line in ocr_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    curated: dict[tuple[int, int], dict[str, object]] = {}
    for record in records:
        volume = int(re.search(r"nh_(\d{3})_0010\.pdf", str(record["pdf_file"])).group(1))
        pdf_page = int(record["pdf_page"])
        if pdf_page >= FIRST_CONTENT_PAGE.get(volume, 8):
            curated[(volume, pdf_page)] = record
    replaced = 0
    for volume, (printed_pages, title, filename) in MANUAL_SOURCES.items():
        path = manual_dir / filename
        if not path.exists():
            continue
        pages = split_manual_pages(path.read_text(encoding="utf-8"), printed_pages, title)
        for printed_page, text in pages.items():
            pdf_page = printed_page + FIRST_CONTENT_PAGE.get(volume, 8) - 1
            record = curated.get((volume, pdf_page))
            if record is None:
                raise ValueError(f"{volume}권 PDF {pdf_page}쪽 OCR 레코드가 없습니다")
            record["text"] = text
            record["ocr_reviewed"] = True
            record["attribution"] = (
                f"국사편찬위원회, 『신편 한국사』 {volume}권 개요, "
                f"PDF {pdf_page}쪽 (사용자 제공 본문 텍스트; 인용 전 PDF 대조 필요)"
            )
            replaced += 1
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as stream:
        for record in curated.values():
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    return len(curated), replaced


def main() -> None:
    raw = Path("data/raw")
    total, replaced = curate(
        raw / "ocr" / "nh_overview_ocr.jsonl",
        raw / "manual",
        raw / "reference" / "nh_overview_curated.jsonl",
    )
    print(f"{total} pages written; {replaced} pages replaced with pasted text")


if __name__ == "__main__":
    main()
