"""판정 안전장치를 모델 출력과 독립적으로 강제한다."""

from __future__ import annotations

import re
from typing import Mapping

from src.schemas import Chunk, Claim, Evidence
from src.retrieve import _lower, _upper
from src.term_aliases import normalize_hanja


_EXACT_DAY = re.compile(r"(?:\d{4}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일|\d{4}-\d{2}-\d{2})")
_DATE_PARTS = re.compile(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일|(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_ACTION_GROUPS = (
    ("발표", "발포"), ("공포",), ("제정",), ("창립", "설립"),
    ("개교",), ("개통",), ("시행",), ("적용",),
)
_COMMON_EVENT_TERMS = {"조선", "총독부", "학교", "법령", "규칙", "위원"}


def _period_bound(value: str, *, upper: bool) -> str:
    """연도·월 범위를 ISO 날짜로 넓혀 비교한다."""
    if re.fullmatch(r"\d{4}", value):
        return f"{value}-12-31" if upper else f"{value}-01-01"
    if re.fullmatch(r"\d{4}-\d{2}", value):
        return f"{value}-31" if upper else f"{value}-01"
    return value


def _supported_date_inside_broad_period(claim: Claim, evidence: list) -> str | None:
    """정확한 날짜 주장이 아닌 넓은 기간 주장 안의 지지 날짜를 찾는다."""
    if _EXACT_DAY.search(claim.text):
        return None
    start = _period_bound(claim.period.start, upper=False)
    end = _period_bound(claim.period.end, upper=True)
    if start >= end:
        return None
    for item in evidence:
        date = item.event_date
        if item.supports == "supports" and date and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            if start <= date <= end:
                return date
    return None


def _exact_claim_date(text: str) -> str | None:
    """주장에 명시된 정확한 날짜를 YYYY-MM-DD로 반환한다."""
    matches = list(_DATE_PARTS.finditer(text))
    if len(matches) != 1:
        return None
    match = matches[0]
    year, month, day = match.groups()[:3]
    if year is None:
        year, month, day = match.groups()[3:]
    return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"


def _same_event_exact_date_conflict(claim: Claim, item: Evidence) -> bool:
    """정확한 날짜가 다르고 인용문이 동일 명칭·행위를 확인하는지 검사한다."""
    claimed_date = _exact_claim_date(claim.text)
    source_date = item.event_date
    if not claimed_date or not source_date or claimed_date == source_date:
        return False
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", source_date):
        return False

    claim_text = normalize_hanja(claim.text)
    source_text = normalize_hanja(f"{item.title} {item.quote}")
    if not any(any(action in claim_text for action in group)
               and any(action in source_text for action in group)
               for group in _ACTION_GROUPS):
        return False

    def terms(value: str) -> set[str]:
        tokens = re.findall(r"[가-힣]{3,}", value)
        suffixes = ("에서", "으로", "에게", "에는", "은", "는", "이", "가", "을", "를", "의", "에", "로", "와", "과", "도")
        normalized = {
            next((token[:-len(suffix)] for suffix in suffixes if token.endswith(suffix)), token)
            for token in tokens
        }
        return normalized - _COMMON_EVENT_TERMS

    claim_terms = terms(claim_text)
    source_terms = terms(source_text)
    return bool(claim_terms & source_terms)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _time_supports_claim(claim: Claim, chunk: Chunk) -> bool:
    """일치가 확인된 날짜 또는 적용 기간만 직접 지지에 사용한다."""
    start, end = _lower(claim.period.start), _upper(claim.period.end)
    if chunk.valid_from or chunk.valid_to:
        if (not chunk.valid_from or _lower(chunk.valid_from) <= end) and (not chunk.valid_to or _upper(chunk.valid_to) >= start):
            return True
    first = chunk.event_date_start or chunk.event_date_end
    last = chunk.event_date_end or first
    if first and last:
        # 연말·연도 미상 통계만으로 특정 월의 실제 존재를 확인할 수 없다.
        return start <= _lower(first) and _upper(last) <= end
    return True  # 사건일 미상의 내용 자체는 모델이 평가하되 위키 단독 판정은 제한한다.


def verify(claim: Claim, chunks: Mapping[str, Chunk], *, fictional_exempt: bool = False) -> Claim:
    """허구·인용·근거 관계·대체안 ID를 검사한 새 Claim을 반환한다."""
    if fictional_exempt:
        return claim.model_copy(update={
            "verdict": "exempt", "reason": "허구 설정이므로 역사적 사실로 판정하지 않습니다.",
            "evidence": [], "alternatives": [],
        })
    evidence = [
        item for item in claim.evidence
        if item.chunk_id in chunks
        and item.doc_id == chunks[item.chunk_id].doc_id
        and bool(_normalize(item.quote))
        and _normalize(item.quote) in _normalize(chunks[item.chunk_id].text)
    ]
    corrected_evidence = [
        item.model_copy(update={"supports": "contradicts"})
        if item.supports == "supports" and _same_event_exact_date_conflict(claim, item)
        else item.model_copy(update={"supports": "context"})
        if item.supports == "supports" and not _time_supports_claim(claim, chunks[item.chunk_id])
        else item
        for item in evidence
    ]
    exact_date_conflicts = [
        item for item in corrected_evidence
        if item.supports == "contradicts" and item.source_type != "wikipedia"
        and _same_event_exact_date_conflict(claim, item)
    ]
    evidence = corrected_evidence
    independent = [item for item in evidence if item.source_type != "wikipedia"]
    supports = any(item.supports == "supports" for item in independent)
    contradicts = any(item.supports == "contradicts" for item in independent)
    valid_ids = {item.chunk_id for item in evidence}
    alternatives = [
        item for item in claim.alternatives
        if item.evidence_chunk_ids and set(item.evidence_chunk_ids) <= valid_ids
    ]
    verdict = claim.verdict
    reason = claim.reason
    if verdict == "exempt":
        verdict = "insufficient"
        reason = "허구 설정으로 확인되지 않아 판정을 보류합니다."
    if exact_date_conflicts:
        verdict = "anachronism"
        reason = "원문이 같은 사건과 행위를 주장된 정확한 날짜와 다른 날짜로 기록해 날짜 충돌이 확인됩니다."
    elif not evidence and verdict not in {"clarify", "exempt"}:
        verdict = "insufficient"
        reason = "검증 가능한 원문 인용 근거가 없어 판정을 보류합니다."
    elif supports and contradicts and verdict == "possible":
        verdict = "conditional" if claim.conditions else "insufficient"
        reason = "서로 충돌하는 직접 근거가 있어 근거의 적용 조건과 범위를 확인해야 합니다."
    elif verdict == "anachronism" and not contradicts:
        supported_date = _supported_date_inside_broad_period(claim, independent)
        if supported_date:
            verdict = "conditional"
            condition = f"원문이 확인한 {supported_date} 이후에 한한다."
            if condition not in claim.conditions:
                claim = claim.model_copy(update={"conditions": [*claim.conditions, condition]})
            reason = "원문에 기록된 사건일은 주장된 넓은 기간 안에 있으므로 날짜 모순으로 볼 수 없습니다. 확인된 날짜에 한해 조건부로 판단합니다."
        else:
            verdict = "insufficient"
            reason = "시대착오를 입증하는 반대 근거가 없어 판정을 보류합니다."
    elif verdict == "possible" and not supports:
        verdict = "insufficient"
        reason = ("위키백과 외 독립 자료로 주장과 시기를 직접 확인할 수 없어 판정을 보류합니다."
                  if any(item.source_type == "wikipedia" and item.supports == "supports" for item in evidence)
                  else "주장과 시기를 직접 지지하는 근거가 없어 판정을 보류합니다.")
    elif verdict == "conditional" and (not claim.conditions or not (supports or contradicts)):
        verdict = "insufficient"
        reason = "성립 조건을 뒷받침하는 직접 근거가 부족해 판정을 보류합니다."
    return claim.model_copy(update={
        "evidence": evidence, "alternatives": alternatives, "verdict": verdict, "reason": reason,
    })
