"""역사 설정의 개념·지역·제도 변동을 기준으로 근거 후보를 검색한다."""

from __future__ import annotations

import re
from typing import Any

from src.config import load_config
from src.nodes.extract import ClaimDraft
from src.schemas import Chunk, PeriodRange
from src.retrieve import _lower, _upper


PLACES = ("경성", "평양", "부산", "인천", "대구", "진주", "광주", "원산", "함흥", "신의주", "서울", "만주", "상하이", "일본")
CONCEPTS = (
    ("독립운동", "항일운동", "민족운동", "만세시위", "항일투쟁"),
    ("방송국", "무선방송", "라디오방송", "무선전화"),
    ("신문검열", "검열", "발행금지", "기사차압"),
    ("여학생", "여학교", "학생"),
    ("학도지원병", "학도병", "지원병", "학도"),
)
LIFECYCLE_TERMS = ("창립", "설립", "개설", "개국", "개교", "개통", "개시", "제정", "공포", "시행", "폐지", "해산", "종료", "개정", "철폐", "혁파", "해방")
CHANGE_PATTERN = re.compile(r"창립|설립|공포|시행|제정|조직|개교|개통|개국|개설|폐지|해산|발족|개정|시작")
EXISTENCE_PATTERN = re.compile(r"존재|운영|근무|활동|유효|유지|존속|적용|직제|직무|자격|허용|금지|가능")
INSTITUTION_PATTERN = re.compile(r"방송국|학교|대학|기관|단체|회사|협회|신문사|경찰|관제|총독부|법령|규정|규칙|제도|신분|직업|정원|병역|모집|조직|통역관|노비")
_GENERIC = {"존재", "활동", "직무", "직업", "가능", "당시", "시기", "개연성", "제도", "지역", "기관", "조선", *LIFECYCLE_TERMS}


def _groups(draft: ClaimDraft) -> tuple[list[str], list[list[str]]]:
    text = draft.text + " " + " ".join(draft.search_terms)
    regions = [place for place in PLACES if place in text]
    if "서울" in regions or "경성" in regions:
        regions = [place for place in regions if place not in {"서울", "경성"}] + ["경성", "서울"]
    concepts: list[list[str]] = []
    # LLM이 정한 핵심어를 활용하되, 사료에서 널리 쓰이는 관련 표현도 함께 찾는다.
    for concept in CONCEPTS:
        if any(term in text for term in concept):
            concepts.append(list(concept))
    for term in draft.search_terms:
        term = term.strip()
        if len(term) < 2 or term in _GENERIC or term in regions or re.search(r"\d", term):
            continue
        if any(term in group or any(word in term for word in group) for group in concepts):
            continue
        if any(place in term for place in regions):
            continue
        concepts.append([term])
    # 모델이 핵심어를 제공하지 않은 경우에도 명시된 기관 표현을 검색할 수 있다.
    for value in INSTITUTION_PATTERN.findall(draft.text):
        if not any(value in group for group in concepts):
            concepts.append([value])
    return regions, concepts[:3]


def _append_unique(target: list[Chunk], hits: Any, limit: int) -> None:
    seen = {chunk.chunk_id for chunk in target}
    for hit in hits:
        if len(target) >= limit:
            return
        if hit.chunk.chunk_id not in seen:
            target.append(hit.chunk)
            seen.add(hit.chunk.chunk_id)


def _shift_month(value: str, step: int) -> str:
    point = _lower(value)
    year, month = divmod(point.year * 12 + point.month - 1 + step, 12)
    return f"{year:04d}-{month + 1:02d}"


def _boundary_candidates(index: Any, draft: ClaimDraft, period: PeriodRange, regions: list[str], concepts: list[list[str]], chunks: list[Chunk]) -> list[Chunk]:
    if not (CHANGE_PATTERN.search(draft.text) or (INSTITUTION_PATTERN.search(draft.text) and EXISTENCE_PATTERN.search(draft.text))):
        return []
    search = getattr(index, "search_concepts", None)
    if search is None:
        # 주입된 이전 검색기와 테스트용 검색기에도 기존 형태의 후일 검색을 제공한다.
        return [hit.chunk for hit in index.search(draft.text, None, 8)
                if hit.chunk.event_date_start and _lower(hit.chunk.event_date_start) > _upper(period.end)][:2]
    config = load_config()
    start, end = period.start[:7], period.end[:7]
    before_end = _shift_month(start, -1)
    after_start = _shift_month(end, 1)
    ranges = []
    if config.period_start <= before_end:
        ranges.append(PeriodRange(start=config.period_start, end=before_end))
    if after_start <= config.period_end:
        ranges.append(PeriodRange(start=after_start, end=config.period_end))
    result: list[Chunk] = []
    for boundary in ranges:
        group = concepts[0] if concepts else []
        # 정규 운영·시작·종료를 나타내는 명시적 문구를 후보로 찾는다.
        groups = [group, list(LIFECYCLE_TERMS)] if group else []
        if regions and groups:
            groups.append(regions)
        hits = search(groups, boundary, 4) if groups else []
        _append_unique(result, [hit for hit in hits if hit.chunk.chunk_id not in {chunk.chunk_id for chunk in chunks}], len(result) + 2)
    return result


def initial_candidates(index: Any, draft: ClaimDraft, period: PeriodRange | None, top_k: int) -> list[Chunk]:
    regions, concepts = _groups(draft)
    base = index.search(draft.text, period, top_k)
    chunks: list[Chunk] = []
    search = getattr(index, "search_concepts", None)
    if search and concepts:
        groups = [*concepts[:2], regions] if regions else concepts[:2]
        hits = search(groups, period, 3)
        if len(hits) < 3:
            _append_unique(chunks, hits, min(top_k, 3))
            hits = search([concepts[0], regions] if regions else [concepts[0]], period, 3)
        _append_unique(chunks, hits, min(top_k, 3))
        if draft.search_terms:
            query = " ".join(dict.fromkeys([*regions, *draft.search_terms]))
            _append_unique(chunks, index.search(query, period, 3), min(top_k, len(chunks) + 3))
    _append_unique(chunks, base, top_k)
    people_search = getattr(index, "search_people", None)
    specific = [term for term in draft.search_terms if term.strip() not in _GENERIC and term.strip() not in regions and len(term.strip()) >= 2]
    if people_search and specific:
        for chunk in people_search(list(dict.fromkeys([*specific, *regions])), period, 2):
            if chunk.chunk_id not in {item.chunk_id for item in chunks}:
                chunks.append(chunk)
    if period is not None:
        for chunk in _boundary_candidates(index, draft, period, regions, concepts, chunks):
            if chunk.chunk_id not in {item.chunk_id for item in chunks}:
                chunks.append(chunk)
    return chunks


def expanded_candidates(index: Any, draft: ClaimDraft, period: PeriodRange | None, top_k: int, previous: list[Chunk]) -> list[Chunk]:
    regions, concepts = _groups(draft)
    seen = {chunk.chunk_id for chunk in previous}
    extra: list[Chunk] = []
    search = getattr(index, "search_concepts", None)
    if search and concepts:
        for concept in concepts:
            groups = [concept, regions] if regions else [concept]
            _append_unique(extra, [hit for hit in search(groups, period, top_k + 4) if hit.chunk.chunk_id not in seen], 4)
            if len(extra) == 4:
                break
    query = " ".join(dict.fromkeys([*regions, *draft.search_terms])).strip() or draft.text
    if len(extra) < 4:
        _append_unique(extra, [hit for hit in index.search(query, period, top_k + 4) if hit.chunk.chunk_id not in seen], 4)
    if query != draft.text and len(extra) < 4:
        _append_unique(extra, [hit for hit in index.search(draft.text, period, top_k + 4) if hit.chunk.chunk_id not in seen], 4)
    return extra


def shared_candidates(draft: ClaimDraft, drafts: list[ClaimDraft], retrieved: dict[str, list[Chunk]], seen: set[str]) -> list[Chunk]:
    """같은 구체적 역사 용어의 후보를 재사용하고 관계 판단은 다시 수행한다."""
    terms = {term.strip() for term in draft.search_terms if len(term.strip()) >= 3 and term.strip() not in _GENERIC}
    shared: list[Chunk] = []
    for other in drafts:
        if other.claim_id == draft.claim_id or other.fictional_exempt or not terms.intersection(other.search_terms):
            continue
        for chunk in retrieved.get(other.claim_id, []):
            if chunk.chunk_id not in seen:
                shared.append(chunk)
                seen.add(chunk.chunk_id)
            if len(shared) == 2:
                return shared
    return shared
