"""공급자에 종속되지 않는 구조화 출력 LLM 인터페이스."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import os
from typing import Any
from typing import TypeVar

import streamlit as st
from dotenv import dotenv_values
from pydantic import BaseModel
from openai import OpenAI

from src.config import PROJECT_ROOT, load_config


ModelT = TypeVar("ModelT", bound=BaseModel)


@dataclass(frozen=True)
class UsageRecord:
    schema: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cached_tokens: int | None = None


class LLMClient(ABC):
    """후속 단계의 공급자 구현이 따를 호출 경계."""

    @abstractmethod
    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        """프롬프트 결과를 요청한 Pydantic 스키마로 반환한다."""
        raise NotImplementedError


UPSTAGE_BASE_URL = "https://api.upstage.ai/v1"


def _upstage_api_key() -> str | None:
    """환경변수, 프로젝트 .env, 배포 Streamlit Secrets에서 키를 읽는다."""
    value = os.getenv("UPSTAGE_API_KEY")
    if value and value.strip():
        return value.strip()
    local_value = dotenv_values(PROJECT_ROOT / ".env").get("UPSTAGE_API_KEY")
    if isinstance(local_value, str) and local_value.strip():
        return local_value.strip()
    try:
        secret_value = st.secrets.get("UPSTAGE_API_KEY")
    except Exception:
        return None
    return secret_value.strip() if isinstance(secret_value, str) and secret_value.strip() else None


def _strict_schema(value: Any) -> Any:
    """Pydantic 스키마의 모든 객체를 Upstage 구조화 출력 규칙에 맞춘다."""
    if isinstance(value, dict):
        result = {key: _strict_schema(item) for key, item in value.items()}
        if result.get("type") == "object":
            result["additionalProperties"] = False
        return result
    if isinstance(value, list):
        return [_strict_schema(item) for item in value]
    return value


class UpstageLLM(LLMClient):
    """프로젝트 .env의 Upstage 키만 사용해 Solar 구조화 출력을 요청한다."""

    def __init__(self, model: str | None = None, client: OpenAI | None = None) -> None:
        self.model = model or load_config().llm_model
        self.temperature = 0.0
        self.usage_records: list[UsageRecord] = []
        if client is not None:
            self.client = client
        else:
            api_key = _upstage_api_key()
            if not api_key:
                raise RuntimeError("환경변수, .env 또는 Streamlit Secrets에 UPSTAGE_API_KEY를 설정해야 Upstage를 호출할 수 있습니다.")
            self.client = OpenAI(
                api_key=api_key, base_url=UPSTAGE_BASE_URL,
                max_retries=0, timeout=60.0,
            )

    def generate_structured(self, prompt: str, schema: type[ModelT]) -> ModelT:
        # 요청별 토큰 수만 기록하며 본문과 인증 정보는 저장하지 않는다.
        self.usage_records.append(UsageRecord(schema=schema.__name__))
        response = self.client.chat.completions.create(
            model=self.model,
            temperature=self.temperature,
            messages=[{"role": "user", "content": prompt}],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": _strict_schema(schema.model_json_schema()),
                },
            },
        )
        usage = getattr(response, "usage", None)
        if usage is not None:
            details = getattr(usage, "prompt_tokens_details", None)
            self.usage_records[-1] = UsageRecord(
                schema=schema.__name__,
                prompt_tokens=getattr(usage, "prompt_tokens", None),
                completion_tokens=getattr(usage, "completion_tokens", None),
                cached_tokens=getattr(details, "cached_tokens", None),
            )
        choice = response.choices[0]
        if choice.finish_reason != "stop" or not choice.message.content:
            raise ValueError("Upstage가 완성된 구조화 결과를 반환하지 않았습니다")
        return schema.model_validate_json(choice.message.content)
