"""골든셋 JSONL의 구조, 범위, 근거 상태를 검사한다."""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_config


GOLD_DIR = ROOT / "eval" / "gold"
DEFAULT_PATH = next(
    (GOLD_DIR / name for name in ("gold_draft.jsonl", "gold.jsonl", "gold_public_dev.jsonl") if (GOLD_DIR / name).is_file()),
    GOLD_DIR / "gold_public_dev.jsonl",
)
DEV_EXTENSION_PATH = ROOT / "eval" / "gold" / "dev_extension.jsonl"
CHUNKS_PATH = ROOT / "data" / "processed" / "chunks.jsonl"
VERDICTS = {"possible", "conditional", "anachronism", "insufficient", "clarify", "exempt"}
STATUSES = {"draft", "reviewing", "verified", "disputed", "insufficient_evidence"}
PERIOD_RE = re.compile(r"^\d{4}(?:-\d{2})?$")


def _error(errors: list[str], line: int, message: str) -> None:
    errors.append(f"line {line}: {message}")


def validate(path: Path, *, expected_records: int | None = 30) -> list[str]:
    config = load_config()
    errors: list[str] = []
    ids: set[str] = set()
    fact_splits: dict[str, set[str]] = defaultdict(set)
    record_count = 0

    try:
        stream = path.open(encoding="utf-8")
    except OSError as exc:
        return [f"cannot open {path}: {exc}"]

    with stream:
        for line_number, raw_line in enumerate(stream, 1):
            if not raw_line.strip():
                continue
            try:
                record: Any = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                _error(errors, line_number, f"invalid JSON: {exc.msg}")
                continue
            record_count += 1
            if not isinstance(record, dict):
                _error(errors, line_number, "record must be an object")
                continue

            record_id = record.get("id")
            if not isinstance(record_id, str) or not record_id:
                _error(errors, line_number, "id must be a non-empty string")
            elif record_id in ids:
                _error(errors, line_number, f"duplicate id {record_id}")
            else:
                ids.add(record_id)

            split = record.get("split")
            if not isinstance(split, str) or split not in {"dev", "holdout"}:
                _error(errors, line_number, "split must be dev or holdout")
            fact_group = record.get("fact_group")
            if not isinstance(fact_group, str) or not fact_group:
                _error(errors, line_number, "fact_group must be a non-empty string")
            elif split in {"dev", "holdout"}:
                fact_splits[fact_group].add(split)

            period = record.get("period")
            if not isinstance(period, dict):
                _error(errors, line_number, "period must be an object")
            else:
                start, end = period.get("start"), period.get("end")
                precision = period.get("precision")
                if not all(isinstance(value, str) and PERIOD_RE.fullmatch(value) for value in (start, end)):
                    _error(errors, line_number, "period start/end must use YYYY or YYYY-MM")
                elif (start if len(start) == 7 else start + "-01") > (
                    end if len(end) == 7 else end + "-12"
                ):
                    _error(errors, line_number, "period start must not be after end")
                elif (start if len(start) == 7 else start + "-01") < config.period_start or (
                    end if len(end) == 7 else end + "-12"
                ) > config.period_end:
                    _error(
                        errors,
                        line_number,
                        f"period is outside prototype range {config.period_start}..{config.period_end}",
                    )
                if not isinstance(precision, str) or precision not in {"year", "month", "decade", "range"}:
                    _error(errors, line_number, "period precision must be year, month, decade, or range")

            claims = record.get("claims")
            if not isinstance(claims, list) or not claims:
                _error(errors, line_number, "claims must be a non-empty list")
                continue
            claim_ids: set[str] = set()
            for claim in claims:
                if not isinstance(claim, dict):
                    _error(errors, line_number, "each claim must be an object")
                    continue
                claim_id = claim.get("claim_id")
                if not isinstance(claim_id, str) or not claim_id:
                    _error(errors, line_number, "claim_id must be a non-empty string")
                elif claim_id in claim_ids:
                    _error(errors, line_number, f"duplicate claim_id {claim_id} in record")
                else:
                    claim_ids.add(claim_id)
                for field in ("text", "claim_scope", "category"):
                    if not isinstance(claim.get(field), str) or not claim[field]:
                        _error(errors, line_number, f"claim {claim_id or '?'}: {field} must be a non-empty string")
                verdict = claim.get("expected_verdict")
                if verdict is not None and (not isinstance(verdict, str) or verdict not in VERDICTS):
                    _error(errors, line_number, f"claim {claim_id or '?'}: invalid expected_verdict {verdict!r}")
                status = claim.get("adjudication_status")
                if not isinstance(status, str) or status not in STATUSES:
                    _error(errors, line_number, f"claim {claim_id or '?'}: invalid adjudication_status")
                evidence_items = claim.get("evidence")
                if not isinstance(evidence_items, list):
                    _error(errors, line_number, f"claim {claim_id or '?'}: evidence must be a list")
                if status == "verified":
                    if verdict is None:
                        _error(errors, line_number, f"claim {claim_id or '?'}: verified claim needs a verdict")
                    if verdict in {"possible", "conditional", "anachronism"} and (
                        not isinstance(evidence_items, list) or not evidence_items
                    ):
                        _error(errors, line_number, f"claim {claim_id or '?'}: factual verdict needs evidence")
                    if isinstance(evidence_items, list):
                        relations = {
                            item["claim_relation"]
                            for item in evidence_items
                            if isinstance(item, dict) and isinstance(item.get("claim_relation"), str)
                        }
                        if verdict == "anachronism" and "contradicts" not in relations:
                            _error(errors, line_number, f"claim {claim_id or '?'}: anachronism needs contradicting evidence")
                        if verdict == "possible" and "supports" not in relations:
                            _error(errors, line_number, f"claim {claim_id or '?'}: possible needs supporting evidence")
                        for evidence in evidence_items:
                            if not isinstance(evidence, dict):
                                _error(errors, line_number, f"claim {claim_id or '?'}: evidence must be an object")
                                continue
                            for field in ("source_id", "title", "url", "source_type", "claim_relation", "quote"):
                                if not isinstance(evidence.get(field), str) or not evidence[field]:
                                    _error(errors, line_number, f"claim {claim_id or '?'}: verified evidence needs {field}")
                            if evidence.get("quote_verified") is not True:
                                _error(errors, line_number, f"claim {claim_id or '?'}: verified evidence needs quote_verified=true")

    if expected_records is not None and record_count != expected_records:
        errors.append(f"expected {expected_records} synopsis records, found {record_count}")
    for fact_group, splits in fact_splits.items():
        if len(splits) > 1:
            errors.append(f"fact_group {fact_group} appears in both dev and holdout")
    return errors


def validate_dev_extension(
    extension_path: Path = DEV_EXTENSION_PATH,
    base_path: Path = DEFAULT_PATH,
    chunks_path: Path = CHUNKS_PATH,
) -> list[str]:
    """dev 보강 사례가 기존 split과 겹치지 않고 원문 인용에 맞는지 확인한다."""
    errors = validate(extension_path, expected_records=12)
    dev_ids: set[str] = set()
    dev_groups: set[str] = set()
    with base_path.open(encoding="utf-8") as stream:
        for raw_line in stream:
            if not raw_line.strip() or re.search(r'"split"\s*:\s*"holdout"', raw_line):
                continue
            record = json.loads(raw_line)
            if record.get("split") == "dev":
                dev_ids.add(record.get("id", ""))
                dev_groups.add(record.get("fact_group", ""))

    source_ids: set[str] = set()
    extension_records: list[dict[str, Any]] = []
    with extension_path.open(encoding="utf-8") as stream:
        for raw_line in stream:
            if raw_line.strip():
                record = json.loads(raw_line)
                extension_records.append(record)
                if record.get("id") in dev_ids:
                    errors.append(f"duplicate ID in base dev split: {record['id']}")
                if record.get("fact_group") in dev_groups:
                    errors.append(f"fact_group already exists in base dev split: {record['fact_group']}")
                for claim in record.get("claims", []):
                    for evidence in claim.get("evidence", []):
                        source_ids.add(evidence["source_id"])

    chunks: dict[str, str] = {}
    with chunks_path.open(encoding="utf-8") as stream:
        for raw_line in stream:
            if not raw_line.strip():
                continue
            chunk = json.loads(raw_line)
            if chunk.get("chunk_id") in source_ids:
                chunks[chunk["chunk_id"]] = chunk["text"]
    for record in extension_records:
        for claim in record.get("claims", []):
            for evidence in claim.get("evidence", []):
                source_id = evidence["source_id"]
                text = chunks.get(source_id)
                if text is None:
                    errors.append(f"source_id not found in chunks: {source_id}")
                    continue
                normalize = lambda value: re.sub(r"\s+", " ", value).strip()
                if normalize(evidence["quote"]) not in normalize(text):
                    errors.append(f"quote not present in source chunk {source_id}")
    return errors


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH
    errors = validate(path)
    if errors:
        print("Gold dataset validation failed:")
        print("\n".join(f"- {error}" for error in errors))
        return 1
    print(f"Gold dataset validation passed ({path})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
