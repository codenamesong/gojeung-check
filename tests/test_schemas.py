"""명세의 예시 결과와 청크가 스키마를 통과하는지 확인한다."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.schemas import CheckResult, Chunk


def test_check_result_example() -> None:
    result = CheckResult.model_validate(
        {
            "synopsis": "1910년, 주인공은 노비 신분이다.",
            "period": {"start": "1910-01", "end": "1910-12", "precision": "year"},
            "needs_clarification": [
                {
                    "field": "month",
                    "question": "1910년 몇 월인가요?",
                    "why_it_matters": "8월 한일병합 전후로 국호와 통치 주체가 다름",
                }
            ],
            "claims": [
                {
                    "claim_id": "C1",
                    "text": "주인공은 노비 신분이다",
                    "category": "신분제",
                    "period": {"start": "1910-01", "end": "1910-12"},
                    "verdict": "clarify",
                    "reason": "월 정보가 필요하다",
                    "conditions": [],
                    "limitations": [],
                    "evidence": [
                        {
                            "doc_id": "doc-1",
                            "chunk_id": "doc-1-001",
                            "title": "노비제",
                            "url": "https://example.org/source",
                            "source_type": "encyclopedia",
                            "evidence_type": "scholarly",
                            "quote": "인용 원문",
                            "supports": "context",
                            "event_date": "1894-07",
                        }
                    ],
                    "alternatives": [{"text": "머슴", "evidence_chunk_ids": ["doc-1-001"]}],
                }
            ],
            "summary": {
                "possible": 0,
                "conditional": 0,
                "anachronism": 0,
                "insufficient": 0,
                "clarify": 1,
                "exempt": 0,
            },
        }
    )
    assert result.claims[0].evidence[0].chunk_id == "doc-1-001"
    assert result.model_dump()["summary"]["clarify"] == 1


def test_chunk_example() -> None:
    chunk = Chunk.model_validate(
        {
            "chunk_id": "wiki-갑오개혁-003",
            "doc_id": "wiki-갑오개혁",
            "title": "갑오개혁",
            "text": "…",
            "url": "https://example.org/article",
            "source_type": "wikipedia",
            "evidence_type": "retrospective",
            "event_date_start": "1894-07",
            "event_date_end": "1896-02",
            "valid_from": "1894-07",
            "valid_to": None,
            "published_at": None,
            "region": "조선",
            "topic": ["신분제", "제도"],
            "license": "CC BY-SA 4.0",
            "embed_text": "갑오개혁\n…",
        }
    )
    assert chunk.valid_to is None
    assert chunk.topic == ["신분제", "제도"]


def test_unknown_verdict_is_rejected() -> None:
    with pytest.raises(ValidationError):
        CheckResult.model_validate(
            {
                "synopsis": "예시",
                "period": {"start": "1900-01", "end": "1900-12", "precision": "year"},
                "needs_clarification": [],
                "claims": [
                    {
                        "claim_id": "C1",
                        "text": "예시 주장",
                        "category": "기타",
                        "period": {"start": "1900-01", "end": "1900-12"},
                        "verdict": "mixed",
                        "reason": "예시",
                        "conditions": [],
                        "limitations": [],
                        "evidence": [],
                        "alternatives": [],
                    }
                ],
                "summary": {
                    "possible": 0,
                    "conditional": 0,
                    "anachronism": 0,
                    "insufficient": 0,
                    "clarify": 0,
                    "exempt": 0,
                },
            }
        )
