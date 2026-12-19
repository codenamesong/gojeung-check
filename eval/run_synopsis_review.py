"""대표 시놉시스 단회 점검. 골드 및 holdout 파일은 읽지 않는다."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from time import perf_counter

from src.api import _runtime, check
from src.config import load_config
from src.llm import UsageRecord
from src.nodes.period import outside_scope, resolve_period


CASES = [
    ("S01", "기존", "신미양요(1871년) 때 군함에 승선해 미국으로 건너간 노비 출신 소년이 미 해병대 장교가 되어 자신을 버린 조국 조선으로 돌아오면서 벌어지는 24부작 시대극·로맨스 드라마"),
    ("S02", "기존", "1930년대 일제강점기 경성을 배경으로, 경성 최고의 바람둥이 선우완과 독립투사 나여경의 로맨스와 항일 투쟁을 그린 16부작 KBS2 퓨전 로코 사극"),
    ("S03", "기존", "1932년 일제강점기 경성을 배경으로, 조선총독부에 100일 동안 위장 잠입한 소매치기 출신 밀정과 엘리트 통역관의 첩보·로맨스"),
    ("S04", "기존", "1911년 양반집 딸과 그 양반집의 노비 남자의 로맨스"),
    ("S05", "기존", "1914년 1월, 철도 화물 취급 견습생인 주인공은 일본·조선·만주·러시아의 철도·해운회사 간 화물 연락운수가 새로 시작되자 첫 업무를 맡는다."),
    ("S06", "신규", "1919년 3월 평양, 열일곱 살 여학생이 만세시위에 참여하고 경찰의 추적을 피해 친구를 숨겨 준다."),
    ("S07", "신규", "1920년대 경성, 신문사에 들어간 여성 기자가 검열로 삭제된 기사를 다시 쓰려 한다."),
    ("S08", "신규", "1924년 경성, 라디오 방송국의 정규 방송 진행자가 된 청년이 마이크 앞에서 자신의 첫 방송을 시작한다."),
    ("S09", "신규", "1943년 11월, 일본에서 대학을 다니던 조선인 청년이 일본군 학도지원병 모집에 응할지 고민한다."),
    ("S10", "신규", "1935년 부산, 시장에서 장사하는 여성이 기차로 물건을 들여와 가게를 꾸리며 가족의 생계를 책임진다."),
]

# Upstage Console 공개 단가, USD / 1M tokens (Solar Pro 4).
RATES = {"input": 0.15, "cached_input": 0.03, "output": 0.60}


def usage_summary(records: list[UsageRecord]) -> dict:
    known = [record for record in records if record.prompt_tokens is not None and record.completion_tokens is not None]
    input_tokens = sum(record.prompt_tokens or 0 for record in known)
    output_tokens = sum(record.completion_tokens or 0 for record in known)
    cached_tokens = sum(record.cached_tokens or 0 for record in known)
    return {
        "requests": len(records), "usage_reported": len(known),
        "prompt_tokens": input_tokens, "completion_tokens": output_tokens,
        "cached_tokens_reported": cached_tokens,
        "cached_breakdown_reported": sum(record.cached_tokens is not None for record in known),
        "estimated_usd": ((input_tokens - cached_tokens) * RATES["input"] + cached_tokens * RATES["cached_input"] + output_tokens * RATES["output"]) / 1_000_000,
        "per_request": [asdict(record) for record in records],
    }


def main() -> None:
    config = load_config()
    if config.llm_model != "solar-pro-4":
        raise ValueError("Solar Pro 4 이외 모델의 요금은 별도 확인이 필요합니다.")
    path = config.results_dir / f"{datetime.now():%Y%m%d_%H%M%S}_synopsis_review_phase1.json"
    report = {"model": config.llm_model, "rates_usd_per_million": RATES, "cases": []}
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"RESULT_FILE {path}", flush=True)
    for case_id, group, synopsis in CASES:
        started = perf_counter()
        llm = None
        before = 0
        entry = {"id": case_id, "group": group, "synopsis": synopsis}
        try:
            period, _ = resolve_period(synopsis)
            if outside_scope(period):
                result = check(synopsis)
            else:
                llm, index = _runtime()
                before = len(llm.usage_records)
                result = check(synopsis, llm=llm, index=index)
            entry["result"] = result.model_dump(mode="json")
        except Exception as exc:
            entry["error"] = type(exc).__name__
        entry["elapsed_seconds"] = round(perf_counter() - started, 2)
        entry["usage"] = usage_summary(llm.usage_records[before:] if llm else [])
        report["cases"].append(entry)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"id": case_id, "elapsed": entry["elapsed_seconds"], "usage": {k: v for k, v in entry["usage"].items() if k != "per_request"}, "summary": entry.get("result", {}).get("summary"), "error": entry.get("error")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
