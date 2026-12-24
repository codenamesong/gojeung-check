"""Upstage 연결이 지정 주소와 프로젝트 키만 사용하며 응답을 검증하는지 확인한다."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.llm import UPSTAGE_BASE_URL, UpstageLLM
from src.nodes.judge import Judgment


def test_upstage_requires_key_in_project_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "unused-openai-key")
    monkeypatch.delenv("UPSTAGE_API_KEY", raising=False)
    with patch("src.llm.dotenv_values", return_value={}), patch("src.llm.OpenAI") as client:
        with pytest.raises(RuntimeError, match="UPSTAGE_API_KEY"):
            UpstageLLM(model="solar-pro-4")
        client.assert_not_called()


def test_upstage_uses_only_upstage_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "unused-openai-key")
    monkeypatch.delenv("UPSTAGE_API_KEY", raising=False)
    with patch("src.llm.dotenv_values", return_value={"UPSTAGE_API_KEY": "upstage-test-key"}), patch(
        "src.llm.OpenAI"
    ) as client:
        UpstageLLM(model="solar-pro-4")
        client.assert_called_once_with(
            api_key="upstage-test-key", base_url=UPSTAGE_BASE_URL,
            max_retries=0, timeout=60.0,
        )


def test_upstage_structured_response_is_validated() -> None:
    calls: list[dict[str, object]] = []

    def create(**kwargs: object) -> SimpleNamespace:
        calls.append(kwargs)
        return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=100, completion_tokens=40, prompt_tokens_details=SimpleNamespace(cached_tokens=20)), choices=[SimpleNamespace(
            finish_reason="stop",
            message=SimpleNamespace(content=(
                '{"verdict":"possible","reason":"근거 있음","conditions":[],"limitations":[],"alternatives":[]}'
            )),
        )])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    llm = UpstageLLM(model="solar-pro-4", client=client)
    result = llm.generate_structured("판정", Judgment)
    assert llm.usage_records[0].prompt_tokens == 100
    assert llm.usage_records[0].completion_tokens == 40
    assert llm.usage_records[0].cached_tokens == 20
    assert result.verdict == "possible"
    assert calls[0]["model"] == "solar-pro-4"
    assert calls[0]["temperature"] == 0.0
    response_format = calls[0]["response_format"]
    assert response_format["json_schema"]["strict"] is True
    schema = response_format["json_schema"]["schema"]
    assert schema["additionalProperties"] is False
    assert schema["$defs"]["Alternative"]["additionalProperties"] is False


def test_upstage_rejects_truncated_response() -> None:
    response = SimpleNamespace(choices=[SimpleNamespace(
        finish_reason="length", message=SimpleNamespace(content="{}"),
    )])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kwargs: response,
    )))
    with pytest.raises(ValueError, match="완성된"):
        UpstageLLM(model="solar-pro-4", client=client).generate_structured("판정", Judgment)
