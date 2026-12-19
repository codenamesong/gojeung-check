"""사용자 제공 역사 용어 시소러스에서 한글·한자 대응을 읽는다."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from src.config import load_config


THESAURUS_NAME = "한국역사용어시소러스_20260827.zip"
HANJA_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
HANGUL_RE = re.compile(r"[가-힣]+")
VERIFIED_CORE_ALIASES = {
    "양반": "兩班",
    "노비": "奴婢",
    "통역": "通譯",
    "통역관": "通譯官",
    "통역생": "通譯生",
    "경성": "京城", "평양": "平壤", "부산": "釜山", "인천": "仁川",
    "대구": "大邱", "진주": "晋州", "광주": "光州", "원산": "元山",
    "독립운동": "獨立運動", "항일운동": "抗日運動", "만세시위": "萬歲示威",
    "민족운동": "民族運動", "여학생": "女學生", "방송국": "放送局",
    "국민학교령": "國民學校令", "국민학교": "國民學校", "보통학교": "普通學校",
    "개국": "開局", "개시": "開始", "창립": "創立", "설립": "設立",
    "폐지": "廢止", "해산": "解散", "시행": "施行", "공포": "公布", "철폐": "撤廢", "혁파": "革罷", "해방": "解放",
    "검열": "檢閱", "신문": "新聞", "철도": "鐵道", "화물": "貨物", "학교": "學校",
    "학도": "學徒", "지원병": "志願兵", "유학생": "留學生", "관제": "官制",
}


@lru_cache(maxsize=1)
def _load_thesaurus(path: Path) -> tuple[dict[str, str], dict[int, str]]:
    """표제어 별칭과 글자별 최빈 독음을 한 번에 읽는다."""
    terms: dict[str, str] = {}
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    with zipfile.ZipFile(path) as archive:
        csv_name = next(name for name in archive.namelist() if name.lower().endswith(".csv"))
        with archive.open(csv_name) as stream:
            rows = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig"))
            for row in rows:
                hangul = row.get("term_name", "").strip()
                hanja = row.get("term_ch", "").strip()
                if len(hangul) >= 3 and HANGUL_RE.fullmatch(hangul) and HANJA_RE.search(hanja):
                    terms.setdefault(hangul, hanja)
                if len(hangul) == len(hanja) and HANGUL_RE.fullmatch(hangul) and all(HANJA_RE.fullmatch(char) for char in hanja):
                    for char, reading in zip(hanja, hangul, strict=True):
                        counts[char][reading] += 1
    readings = {ord(char): options.most_common(1)[0][0] for char, options in counts.items()}
    return terms, readings


def _source(path: Path | None) -> Path:
    return path or load_config().raw_data_dir / THESAURUS_NAME


def term_map(path: Path | None = None) -> dict[str, str]:
    source = _source(path)
    if not source.is_file():
        return {}
    return _load_thesaurus(source)[0]


def normalize_hanja(text: str, path: Path | None = None) -> str:
    """검색 사본에서만 한자를 최빈 한글 독음으로 바꾼다. 원문은 변경하지 않는다."""
    source = _source(path)
    return text.translate(_load_thesaurus(source)[1]) if source.is_file() else text


def hanja_aliases(query: str, mapping: dict[str, str] | None = None) -> list[str]:
    """검증된 핵심어와 시소러스 표제어의 한자 대응 최대 5개를 돌려준다."""
    terms = mapping if mapping is not None else term_map()
    found: set[tuple[str, str]] = set()
    for word in HANGUL_RE.findall(query):
        for term, hanja in VERIFIED_CORE_ALIASES.items():
            if term in word:
                found.add((term, hanja))
        for start in range(len(word)):
            for end in range(start + 3, min(len(word), start + 16) + 1):
                part = word[start:end]
                if part in terms:
                    found.add((part, terms[part]))
    return [hanja for _, hanja in sorted(found, key=lambda item: (-len(item[0]), item[0]))[:5]]
