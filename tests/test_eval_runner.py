"""평가 실행 전에 holdout 접근을 차단한다."""

from __future__ import annotations

from types import SimpleNamespace
from pathlib import Path

import pytest

from eval.run_eval import DEV_EXTENSION_PATH, GOLD_DIR, _align_predictions, exclude_records, load_gold


def test_holdout_requires_final_before_opening_file(tmp_path: Path) -> None:
    missing = tmp_path / "must_not_open.jsonl"
    with pytest.raises(ValueError, match="--final"):
        load_gold(missing, "holdout", final=False)
    with pytest.raises(ValueError, match="--final"):
        load_gold(missing, "all", final=False)


def test_dev_run_skips_holdout_body(tmp_path: Path) -> None:
    path = tmp_path / "gold.jsonl"
    path.write_text(
        '{"split":"holdout","secret":not_json}\n'
        '{"split":"dev","fact_group":"sample","id":"G01"}\n',
        encoding="utf-8",
    )
    assert [row["id"] for row in load_gold(path, "dev", final=False)] == ["G01"]


def test_project_dev_run_includes_separate_extension() -> None:
    base_path = GOLD_DIR / "gold_draft.jsonl"
    if not base_path.is_file():
        base_path = GOLD_DIR / "gold_public_dev.jsonl"
    records = load_gold(base_path, "dev", final=False)
    extension_ids = {
        json_record["id"]
        for json_record in records
        if json_record["id"].startswith("ED")
    }
    assert len(records) == 33
    assert len(extension_ids) == 12
    if base_path.name == "gold_public_dev.jsonl":
        assert all(record["split"] == "dev" for record in records)
    else:
        assert DEV_EXTENSION_PATH.is_file()


def test_public_dev_file_cannot_be_used_as_holdout() -> None:
    public_path = GOLD_DIR / "gold_public_dev.jsonl"
    if not public_path.is_file():
        pytest.skip("공개 배포용 dev 파일이 없습니다")
    with pytest.raises(ValueError, match="공개 복제본에는 dev만"):
        load_gold(public_path, "holdout", final=True)


def test_exclude_records_does_not_mutate_gold_and_rejects_unknown_id() -> None:
    records = [{"id": "ED05"}, {"id": "ED06"}, {"id": "ED07"}]
    assert [item["id"] for item in exclude_records(records, ["ED05", "ED06"])] == ["ED07"]
    assert len(records) == 3
    with pytest.raises(ValueError, match="없는 제외 ID"):
        exclude_records(records, ["ED99"])


def test_alignment_matches_gold_to_core_claim_after_background_claim() -> None:
    gold = [{
        "claim_id": "C1",
        "text": "주인공이 주문을 외워 시간을 멈추는 초능력을 얻었다.",
    }]
    predictions = [
        SimpleNamespace(claim_id="C1", text="1931년 10월 경성에 배달원이 존재한다."),
        SimpleNamespace(claim_id="C2", text="주인공이 주문을 외우면 시간을 멈추는 능력을 가진다."),
    ]
    aligned = _align_predictions(gold, predictions)
    assert aligned["C1"][0].claim_id == "C2"


def test_alignment_does_not_force_an_unrelated_claim_match() -> None:
    gold = [{"claim_id": "C1", "text": "신간회 창립총회가 열렸다."}]
    predictions = [SimpleNamespace(claim_id="C1", text="경성에 배달원이 있었다.")]
    assert _align_predictions(gold, predictions) == {}


def test_alignment_rejects_weak_overlap_instead_of_scoring_wrong_claim() -> None:
    gold = [{"claim_id": "C1", "text": "1914년 1월 1일 일만 화물 연락 운수가 시작되었다."}]
    predictions = [SimpleNamespace(claim_id="C1", text="1914년 1월 부산의 철도 견습생이 새 업무를 맡았다.")]
    assert _align_predictions(gold, predictions) == {}


def test_alignment_prefers_shared_historical_event_over_shared_date() -> None:
    gold = [{
        "claim_id": "C1",
        "text": "교원심득은 1916년 1월 2일에 발표되었다.",
    }]
    predictions = [
        SimpleNamespace(claim_id="C1", text="1916년 1월 2일 경성에 보통학교가 존재한다."),
        SimpleNamespace(claim_id="C2", text="1916년 1월 2일 경성의 교사가 교원심득 발표 소식을 듣는다."),
    ]
    aligned = _align_predictions(gold, predictions)
    assert aligned["C1"][0].claim_id == "C2"
