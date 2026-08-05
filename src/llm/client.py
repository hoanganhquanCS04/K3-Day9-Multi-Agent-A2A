"""Async OpenAI client with retry and a deterministic failure mode.

`complete_json` returns None once retries are exhausted instead of raising.
Every caller has a rule-engine fallback, so a dead LLM degrades the run's
confidence rather than aborting a case.

The model name is declared here, in source, as the grading rules require;
only the API key (and an optional OpenAI-compatible base URL) belong in .env.

The legacy synchronous adapter used by the earlier LangGraph pipeline now
lives in `src/llm/sync_client.py`.
"""

import asyncio
import os

from openai import AsyncOpenAI
from pydantic import BaseModel

DEFAULT_MODEL = "gpt-4o-mini"

MODEL_PARAMETER_SIZE = "not disclosed by provider (community estimate ~8B)"
MODEL_PARAMETER_SIZE_NOTE = (
    "OpenAI has not disclosed a parameter count for gpt-4o-mini. The figure "
    "recorded here is a community estimate, not an official specification."
)


class LLMClient:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        client: object | None = None,
        max_retries: int = 3,
        base_delay: float = 0.5,
    ) -> None:
        self.model = model
        self._client = client or AsyncOpenAI(
            api_key=os.environ.get("OPENAI_API_KEY"),
            # Optional: the key in .env may belong to an OpenAI-compatible proxy.
            base_url=os.environ.get("OPENAI_BASE_URL") or None,
        )
        self._max_retries = max_retries
        self._base_delay = base_delay

    async def complete_json(
        self, system: str, user: str, schema: type[BaseModel]
    ) -> BaseModel | None:
        for attempt in range(self._max_retries):
            try:
                completion = await self._client.chat.completions.parse(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    response_format=schema,
                    temperature=0,
                )
                parsed = completion.choices[0].message.parsed
                if parsed is not None:
                    return parsed
            except Exception:  # noqa: BLE001 - any provider failure is retryable here
                pass
            if attempt < self._max_retries - 1 and self._base_delay:
                await asyncio.sleep(self._base_delay * (2**attempt))
        return None
