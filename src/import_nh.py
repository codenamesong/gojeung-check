"""사용자가 제공한 신편 한국사 PDF ZIP을 로컬 Windows OCR로 변환한다.

실행: uv run --with winrt-ocr-python python -m src.import_nh data/raw/한국사문서.zip
pdftoppm 명령과 Windows 한국어 OCR 언어팩이 필요하다.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile


MIN_VOLUME = 37
MAX_VOLUME = 51
FIRST_CONTENT_PAGE = {
    39: 10,
    41: 10,
    42: 9,
    43: 9,
    48: 9,
    49: 9,
    50: 9,
    51: 12,
}
MIN_TEXT_CHARS = 100


def _pdf_entries(archive: ZipFile) -> list[tuple[int, str]]:
    """시대 범위와 겹치는 권의 개요 PDF만 고른다. 중복 파일은 제외한다."""
    entries: list[tuple[int, str]] = []
    for name in archive.namelist():
        match = re.fullmatch(r"nh_(\d{3})_0010\.pdf", Path(name).name)
        if match and MIN_VOLUME <= int(match.group(1)) <= MAX_VOLUME:
            entries.append((int(match.group(1)), name))
    return sorted(entries)


def _ocr_page(engine: object, image_path: Path) -> str:
    """한 페이지의 인식 줄을 저장한다. OCR 결과는 원문 대조 전까지 미검수다."""
    result = asyncio.run(engine.ocr(str(image_path), lang="ko", detail_level="line"))
    lines = [text.strip() for text, _ in result if text.strip()]
    return "\n".join(lines)


def convert_zip(zip_path: Path, output_path: Path, dpi: int = 300) -> tuple[int, int]:
    """개요 본문 페이지를 JSONL로 저장하고 (문서 수, 페이지 수)를 반환한다."""
    if shutil.which("pdftoppm") is None:
        raise RuntimeError("pdftoppm 명령을 찾지 못했습니다")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from winrtocr import WinRTOCR

    engine = WinRTOCR()
    volume_count = 0
    page_count = 0
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(zip_path) as archive, output_path.open("w", encoding="utf-8") as output:
        entries = _pdf_entries(archive)
        if not entries:
            raise ValueError("신편 한국사 37~51권 개요 PDF가 없습니다")
        for volume, name in entries:
            with tempfile.TemporaryDirectory(prefix="gojeung-nh-") as temporary:
                work = Path(temporary)
                pdf_path = work / Path(name).name
                with archive.open(name) as source, pdf_path.open("wb") as target:
                    shutil.copyfileobj(source, target)
                prefix = work / "page"
                subprocess.run(
                    [
                        "pdftoppm", "-f", str(FIRST_CONTENT_PAGE.get(volume, 8)),
                        "-r", str(dpi), "-png", str(pdf_path), str(prefix),
                    ],
                    check=True,
                    capture_output=True,
                    timeout=180,
                )
                images = sorted(
                    work.glob("page-*.png"),
                    key=lambda image: int(re.search(r"-(\d+)\.png$", image.name).group(1)),
                )
                if not images:
                    raise ValueError(f"본문 페이지를 렌더링하지 못했습니다: {name}")
                kept = 0
                for image in images:
                    match = re.search(r"-(\d+)\.png$", image.name)
                    assert match is not None
                    pdf_page = int(match.group(1))
                    text = _ocr_page(engine, image)
                    if len(text) < MIN_TEXT_CHARS:
                        continue
                    pdf_name = f"nh_{volume:03d}_0010.pdf"
                    record = {
                        "title": f"신편 한국사 {volume}권 개요 (PDF {pdf_page}쪽)",
                        "text": text,
                        "url": f"https://contents.history.go.kr/data/pdf/nh/{pdf_name}#page={pdf_page}",
                        "source_type": "paper",
                        "evidence_type": "scholarly",
                        "event_date_start": None,
                        "event_date_end": None,
                        "valid_from": None,
                        "valid_to": None,
                        "published_at": None,
                        "region": None,
                        "topic": ["근대 한국사", "신편 한국사"],
                        "license": "이용조건 확인 필요",
                        "attribution": (
                            f"국사편찬위원회, 『신편 한국사』 {volume}권 개요, "
                            f"{pdf_name} PDF {pdf_page}쪽 (Windows OCR 미검수)"
                        ),
                        "pdf_file": pdf_name,
                        "pdf_page": pdf_page,
                        "ocr_reviewed": False,
                    }
                    output.write(json.dumps(record, ensure_ascii=False) + "\n")
                    kept += 1
                    page_count += 1
                volume_count += 1
                print(f"{volume}권: {kept}쪽 변환", flush=True)
    return volume_count, page_count


def main() -> None:
    parser = argparse.ArgumentParser(description="로컬 신편 한국사 PDF ZIP을 OCR로 변환")
    parser.add_argument("zip_path", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/raw/ocr/nh_overview_ocr.jsonl"))
    parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    volumes, pages = convert_zip(args.zip_path, args.output, args.dpi)
    print(f"{volumes}권, {pages}쪽 written to {args.output}")


if __name__ == "__main__":
    main()
