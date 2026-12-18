"""Groq LLM service wrapper with JSON Mode, Pydantic validation, retry, and token tracking."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Optional, TypeVar

from groq import APIConnectionError, APIStatusError, Groq, RateLimitError
from pydantic import BaseModel, ValidationError

from src.config import DEFAULT_LLM_MODEL
from src.models.schemas import TokenUsage

T = TypeVar("T", bound=BaseModel)


class LLMServiceError(Exception):
    """User-facing LLM invocation or structured output parsing error."""


def _extract_json_string(raw_content: str) -> str:
    """Extract raw JSON object text even if wrapped in markdown code fences."""
    cleaned = raw_content.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


class LLMService:
    """Thin, quota-conscious wrapper over Groq Chat Completions."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_LLM_MODEL,
        client: Optional[Any] = None,
        usage_tracker: Optional[TokenUsage] = None,
        max_retries: int = 3,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self._client = client
        self.usage = usage_tracker if usage_tracker is not None else TokenUsage()
        self.max_retries = max_retries

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise LLMServiceError(
                "尚未設定 GROQ_API_KEY。請於專案根目錄 .env 填入，或在左側側邊欄輸入暫時金鑰。"
            )
        self._client = Groq(api_key=self.api_key)
        return self._client

    def _call_completion(
        self,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
    ) -> str:
        """Execute Groq Chat Completion with exponential backoff on 429 / transient errors."""
        client = self._get_client()
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries):
            try:
                response = client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    response_format={"type": "json_object"},
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                usage = getattr(response, "usage", None)
                if usage is not None:
                    self.usage.add(
                        int(getattr(usage, "prompt_tokens", 0) or 0),
                        int(getattr(usage, "completion_tokens", 0) or 0),
                    )
                else:
                    self.usage.api_calls += 1

                content = response.choices[0].message.content or ""
                if not content.strip():
                    raise LLMServiceError("模型回傳空白內容。")
                return content
            except RateLimitError as exc:
                last_error = exc
                if attempt < self.max_retries - 1:
                    time.sleep(1.5 * (2**attempt))
                else:
                    raise LLMServiceError(
                        "Groq API 觸發速率或每日額度限制（HTTP 429）。請稍候重試，或在側邊欄切換較省額度的模型（如 llama-3.1-8b-instant）。"
                    ) from exc
            except APIStatusError as exc:
                last_error = exc
                status = getattr(exc, "status_code", None)
                if status == 401:
                    raise LLMServiceError(
                        "GROQ_API_KEY 無效或已過期，請檢查金鑰設定。"
                    ) from exc
                if status == 404:
                    raise LLMServiceError(
                        f"模型 '{self.model}' 目前不可用或已下線，請在 .env 或側邊欄更換模型 ID。"
                    ) from exc
                if attempt < self.max_retries - 1 and status in (429, 500, 502, 503, 504):
                    time.sleep(1.2 * (2**attempt))
                else:
                    raise LLMServiceError(f"Groq API 呼叫失敗（HTTP {status}）：{exc}") from exc
            except APIConnectionError as exc:
                last_error = exc
                if attempt < self.max_retries - 1:
                    time.sleep(1.0 * (2**attempt))
                else:
                    raise LLMServiceError(f"無法連線至 Groq API，請檢查網路：{exc}") from exc
            except LLMServiceError:
                raise
            except Exception as exc:
                raise LLMServiceError(f"LLM 執行時發生未預期錯誤：{exc}") from exc

        raise LLMServiceError(f"LLM 呼叫重試後仍失敗：{last_error}")

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_tokens: int = 1800,
        temperature: float = 0.25,
    ) -> T:
        """Call Groq in JSON mode, validate with Pydantic, and attempt 1 compact auto-repair if malformed."""
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        raw_content = self._call_completion(
            messages=messages, max_tokens=max_tokens, temperature=temperature
        )

        try:
            parsed_dict = json.loads(_extract_json_string(raw_content))
            return response_model.model_validate(parsed_dict)
        except (json.JSONDecodeError, ValidationError) as first_err:
            # One compact repair pass to fix formatting without wasting large context
            repair_messages = [
                {
                    "role": "system",
                    "content": "You fix malformed JSON into valid JSON matching the required schema. Output ONLY valid JSON.",
                },
                {
                    "role": "user",
                    "content": (
                        f"Fix this JSON to satisfy the validation error.\n"
                        f"Error: {str(first_err)[:400]}\n"
                        f"Broken output:\n{raw_content[:3000]}"
                    ),
                },
            ]
            try:
                repaired_raw = self._call_completion(
                    messages=repair_messages,
                    max_tokens=max_tokens,
                    temperature=0.0,
                )
                repaired_dict = json.loads(_extract_json_string(repaired_raw))
                return response_model.model_validate(repaired_dict)
            except (json.JSONDecodeError, ValidationError, LLMServiceError) as second_err:
                raise LLMServiceError(
                    f"AI 回傳結構格式驗證失敗，請再試一次。（詳細：{str(second_err)[:180]}）"
                ) from second_err
