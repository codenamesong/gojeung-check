"""대표 시놉시스의 실제 로컬 검색 후보를 비교한다. LLM·gold·holdout을 사용하지 않는다."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from src.config import load_config
from src.embeddings import LocalE5Embeddings
from src.nodes.extract import ClaimDraft
from src.retrieve import build_index
from src.schemas import PeriodRange
from src.search_plan import initial_candidates, expanded_candidates


CASES = [
    ("S02", "1930년대 경성에서 여성의 항일 활동이 존재했다", "정치", "1930-01", "1939-12", ["경성", "독립운동", "여성"], ["su_009_1930_01_16_1210", "su_009_1930_03_18_1120", "su_009_1930_03_22_1300"]),
    ("S03", "1932년 경성 조선총독부에 통역관 직무가 존재했다", "제도", "1932-01", "1932-12", ["통역관", "조선총독부", "관제"], ["su_010_1932_07_26_1100"]),
    ("S04", "1911년 노비 신분이 법적으로 유지됐다", "신분제", "1911-01", "1911-12", ["노비", "신분제"], ["su_001_1910_08_99_0320"]),
    ("S05", "1914년 1월 일본·조선·만주·러시아 기관 간 화물 연락운수가 시작되었다", "경제", "1914-01", "1914-01", ["화물 연락운수", "일만화물연락운송규칙", "철도"], ["su_002_1914_01_01_0020"]),
    ("S06", "1919년 3월 평양에서 여학생이 만세시위에 참여했다", "정치", "1919-03", "1919-03", ["평양", "여학생", "만세시위"], ["su_004_1919_03_01_0020"]),
    ("S07", "1920년대 경성에서 신문 검열이 시행되었다", "정치", "1920-01", "1929-12", ["경성", "신문 검열", "신문"], ["su_006_1922_01_26_0500", "su_008_1926_04_09_0650"]),
    ("S08", "1924년 경성에 정규 라디오 방송국이 존재했다", "제도", "1924-01", "1924-12", ["경성", "방송국", "라디오 방송"], ["su_008_1926_11_30_1820", "su_008_1927_02_16_0470"]),
    ("S09", "1943년 11월 조선인 일본 유학생이 학도지원병 모집 대상이었다", "군사", "1943-11", "1943-11", ["학도지원병", "유학생", "일본"], ["su_013_1943_11_04_0030", "su_013_1943_11_18_0150"]),
    ("S10", "1935년 부산 시장에서 여성이 상인으로 활동했다", "생활사", "1935-01", "1935-12", ["부산", "시장", "여성 상인"], []),
]


def _data(chunks):
    return [{"rank": n, "id": chunk.chunk_id, "url": chunk.url, "date": chunk.event_date_start, "title": chunk.title, "text": chunk.text} for n, chunk in enumerate(chunks, 1)]


def _matches(chunks, targets):
    return {target: next((i for i, chunk in enumerate(chunks, 1) if target in (chunk.url or "")), None) for target in targets}


def main() -> None:
    config = load_config()
    index = build_index(LocalE5Embeddings(), embedding_model=config.embedding_model)
    output = config.results_dir / f"{datetime.now():%Y%m%d_%H%M%S}_search_review.json"
    rows = []
    print(f"RESULT_FILE {output}", flush=True)
    for case_id, text, category, start, end, terms, targets in CASES:
        draft = ClaimDraft(claim_id="C1", text=text, category=category, fictional_exempt=False, assumptions=[], search_terms=terms)
        period = PeriodRange(start=start, end=end)
        plain = [hit.chunk for hit in index.search(text, period, config.top_k)]
        planned = initial_candidates(index, draft, period, config.top_k)
        expanded = [*planned, *expanded_candidates(index, draft, period, config.top_k, planned)]
        row = {"case": case_id, "claim": text, "terms": terms, "period": period.model_dump(), "targets": targets,
               "plain": _data(plain), "planned": _data(planned), "expanded": _data(expanded),
               "plain_ranks": _matches(plain, targets), "planned_ranks": _matches(planned, targets), "expanded_ranks": _matches(expanded, targets)}
        rows.append(row)
        output.write_text(json.dumps({"method": "현재 색인의 단일 질의 top-k와 새 초기·확장 후보 비교; 타깃은 검색 확인용 알려진 자료 URL이며 판정 라벨이 아님", "cases": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"case": case_id, "plain": row["plain_ranks"], "planned": row["planned_ranks"], "expanded": row["expanded_ranks"], "counts": [len(plain), len(planned), len(expanded)]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
