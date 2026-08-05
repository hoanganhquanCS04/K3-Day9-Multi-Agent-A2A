"""Thin OpenAI-compatible adapter.

Groq / Cerebras / OpenRouter all speak the OpenAI wire format, so switching
provider is a one-line change in `src/config.py` and nothing here moves.
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass
from typing import Any

from openai import APIConnectionError, APIStatusError, OpenAI, RateLimitError

from src.config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MAX_RETRIES,
    LLM_MAX_TOKENS,
    LLM_TEMPERATURE,
    LLM_TIMEOUT_S,
    MODEL_NAME,
)


@dataclass
class LLMResult:
    data: dict[str, Any]
    tokens: int
    latency_ms: float
    error: str | None = None


_client: OpenAI | None = None


def get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=LLM_API_KEY,
            base_url=LLM_BASE_URL,
            timeout=LLM_TIMEOUT_S,
            max_retries=0,  # retries are handled below so we can log each attempt
        )
    return _client


def complete_json(system_prompt: str, user_prompt: str) -> LLMResult:
    """One JSON-mode call with bounded retry on 429 / 5xx / connection errors.

    Never raises: a failed call returns `LLMResult(data={}, error=...)` and the
    caller falls back to the deterministic verdict.
    """
    started = time.perf_counter()
    last_error = "unknown error"

    for attempt in range(LLM_MAX_RETRIES):
        try:
            response = get_client().chat.completions.create(
                model=MODEL_NAME,
                temperature=LLM_TEMPERATURE,
                max_tokens=LLM_MAX_TOKENS,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            content = response.choices[0].message.content or "{}"
            usage = getattr(response, "usage", None)
            tokens = int(getattr(usage, "total_tokens", 0) or 0)
            latency = (time.perf_counter() - started) * 1000.0

            try:
                data = json.loads(content)
            except json.JSONDecodeError as exc:
                last_error = f"invalid JSON: {exc}"
                continue
            if not isinstance(data, dict):
                last_error = "model returned a non-object JSON value"
                continue
            return LLMResult(data=data, tokens=tokens, latency_ms=latency)

        except (RateLimitError, APIConnectionError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        except APIStatusError as exc:
            last_error = f"HTTP {exc.status_code}: {exc}"
            if exc.status_code < 500 and exc.status_code != 429:
                break  # 4xx other than rate limiting will not fix itself
        except Exception as exc:  # noqa: BLE001 - the pipeline must never die here
            last_error = f"{type(exc).__name__}: {exc}"

        if attempt < LLM_MAX_RETRIES - 1:
            time.sleep((2**attempt) * 0.5 + random.uniform(0, 0.3))

    return LLMResult(
        data={},
        tokens=0,
        latency_ms=(time.perf_counter() - started) * 1000.0,
        error=last_error,
    )
