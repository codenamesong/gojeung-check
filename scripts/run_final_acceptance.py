"""최종 수동 승인 검증 사례를 각각 한 번 실행하고 API 토큰 사용량을 기록한다."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from eval.run_eval import GOLD_DIR, load_gold
from src.api import _runtime, check
from src.config import load_config


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "eval" / "results" / "final_acceptance_2026-12-19.json"
INPUT_PRICE = 0.30
CACHED_INPUT_PRICE = 0.06
OUTPUT_PRICE = 1.20
CASES = [
    {"id": "G03", "gold_id": "G03"},
    {"id": "G06", "gold_id": "G06"},
    {"id": "G14", "gold_id": "G14"},
    {"id": "G20", "gold_id": "G20"},
    {"id": "G28", "gold_id": "G28"},
    {
        "id": "N01",
        "synopsis": "1932년 경성, 조선총독부에 100일 동안 위장 잠입한 소매치기 출신 밀정과 엘리트 통역관의 첩보·로맨스.",
    },
    {
        "id": "N02",
        "synopsis": "1911년 경성, 양반집 딸과 그 집안의 노비 남자가 서로를 지키며 사랑을 키운다.",
    },
    {
        "id": "N03",
        "synopsis": "1924년 경성, 여성 기자가 만세운동 관련 기사를 쓰려다 신문 검열을 피하려고 가명을 쓴다.",
    },
    {
        "id": "N04",
        "synopsis": "1938년 경성, 방직공장 여성 노동자가 국가총동원법 아래에서 강제 동원될 위기에 처해 동료들과 대응책을 찾는다.",
    },
    {
        "id": "N05",
        "synopsis": "1943년 경성, 보통학교 졸업반 학생이 학도지원병 모집을 거부하고 친구를 만주로 피신시키려 한다.",
    },
]


def _save(payload: dict[str, Any]) -> None:
    temporary = OUTPUT.with_suffix(".building.json")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(OUTPUT)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--confirm-paid-calls", action="store_true",
        help="각 synopsis를 한 번씩 Upstage API로 실행합니다.",
    )
    args = parser.parse_args()
    if not args.confirm_paid_calls:
        parser.error("유료 모델 실행을 확인하려면 --confirm-paid-calls를 지정하세요")
    if OUTPUT.exists():
        parser.error(f"검증 결과가 이미 있어 중복 실행하지 않습니다: {OUTPUT}")

    config = load_config()
    gold_path = GOLD_DIR / "gold_draft.jsonl"
    gold = {item["id"]: item for item in load_gold(gold_path, "dev", final=False)}
    llm, index = _runtime()
    results: list[dict[str, Any]] = []
    payload: dict[str, Any] = {
        "started_at": datetime.now().astimezone().isoformat(),
        "scope": "dev gold 5건 + 신규 synopsis 5건, 각 1회, rag_filter",
        "llm_model": getattr(llm, "model", config.llm_model),
        "embedding_model": config.embedding_model,
        "temperature": getattr(llm, "temperature", None),
        "cases": results,
        "usage": {},
        "price_usd_per_million_tokens": {
            "input": INPUT_PRICE,
            "cached_input": CACHED_INPUT_PRICE,
            "output": OUTPUT_PRICE,
            "vat_percent": 10,
            "source": "https://www.upstage.ai/pricing/api",
        },
    }
    _save(payload)

    for position, case in enumerate(CASES, 1):
        gold_record = gold.get(case.get("gold_id", ""))
        if case.get("gold_id") and gold_record is None:
            raise ValueError(f"dev 골드 사례를 찾지 못했습니다: {case['gold_id']}")
        synopsis = case.get("synopsis") or gold_record["input"]
        usage_start = len(getattr(llm, "usage_records", []))
        print(f"{position}/{len(CASES)} {case['id']}", flush=True)
        try:
            checked = check(synopsis, llm=llm, index=index, mode="rag_filter")
            case_result: dict[str, Any] = {
                "id": case["id"],
                "gold_id": case.get("gold_id"),
                "expected_verdict": gold_record["claims"][0]["expected_verdict"] if gold_record else None,
                "synopsis": synopsis,
                "status": "ok",
                "period": checked.period.model_dump(),
                "summary": checked.summary.model_dump(),
                "claims": [
                    {
                        "claim_id": claim.claim_id,
                        "text": claim.text,
                        "verdict": claim.verdict,
                        "reason": claim.reason,
                        "conditions": claim.conditions,
                        "limitations": claim.limitations,
                        "evidence": [
                            {
                                "title": evidence.title,
                                "url": evidence.url,
                                "source_type": evidence.source_type,
                                "evidence_type": evidence.evidence_type,
                                "supports": evidence.supports,
                                "quote": evidence.quote,
                            }
                            for evidence in claim.evidence
                        ],
                    }
                    for claim in checked.claims
                ],
                "needs_clarification": [item.model_dump() for item in checked.needs_clarification],
                "overall_assessment": checked.overall_assessment,
            }
        except Exception as exc:  # 실패 사례도 기록하고 재호출하지 않는다.
            case_result = {
                "id": case["id"],
                "gold_id": case.get("gold_id"),
                "expected_verdict": gold_record["claims"][0]["expected_verdict"] if gold_record else None,
                "synopsis": synopsis,
                "status": "error",
                "error_type": type(exc).__name__,
            }
        case_result["usage"] = [
            asdict(record) for record in getattr(llm, "usage_records", [])[usage_start:]
        ]
        results.append(case_result)
        _save(payload)
        print(f"  status={case_result['status']} llm_calls={len(case_result['usage'])}", flush=True)

    records = [usage for case in results for usage in case.get("usage", [])]
    prompt_tokens = sum(item["prompt_tokens"] or 0 for item in records)
    completion_tokens = sum(item["completion_tokens"] or 0 for item in records)
    cached_tokens = sum(item["cached_tokens"] or 0 for item in records)
    billable_input = max(prompt_tokens - cached_tokens, 0)
    estimated_before_tax = (
        billable_input * INPUT_PRICE + cached_tokens * CACHED_INPUT_PRICE
        + completion_tokens * OUTPUT_PRICE
    ) / 1_000_000
    payload["finished_at"] = datetime.now().astimezone().isoformat()
    payload["usage"] = {
        "synopses": len(results),
        "successful": sum(item["status"] == "ok" for item in results),
        "failed": sum(item["status"] != "ok" for item in results),
        "llm_calls": len(records),
        "prompt_tokens": prompt_tokens,
        "cached_prompt_tokens": cached_tokens,
        "completion_tokens": completion_tokens,
        "estimated_usd_before_tax": round(estimated_before_tax, 8),
        "estimated_usd_with_10_percent_vat": round(estimated_before_tax * 1.1, 8),
    }
    _save(payload)
    print(json.dumps(payload["usage"], ensure_ascii=True))
    print(f"saved {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
