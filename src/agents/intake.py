"""Reads the customer's Vietnamese message and classifies the claim.

This is the one place an LLM does work no deterministic code can: natural
language understanding. It holds no data scope - it reads the customer's
words, never the database.

The 50 cases contain only 3 distinct messages, so results are cached by
message hash. The cache stores the in-flight task, so concurrent cases with
the same text share a single call rather than racing into duplicates.
"""

import asyncio
import hashlib

from src.a2a.card import AgentCard
from src.a2a.message import Message
from src.llm.schemas import IntakeResult

SYSTEM_PROMPT = """You triage customer support claims for a Brazilian e-commerce marketplace.

The customer message is in Vietnamese. Classify what the customer is claiming:
- late_delivery: the customer believes the order arrived after the promised date
- order_not_completed: the customer paid but the order was never fulfilled
- duplicate_payment_concern: the customer sees multiple payment rows and fears a double charge
- other: anything else

Also state, in one short sentence each, what the customer expects and what the
message says. Classify the claim only - you have no access to order data and must
not speculate about whether the claim is justified."""

FALLBACK = {"claim_type": "other", "customer_expectation": "", "summary": ""}


class IntakeAgent:
    name = "intake"

    def __init__(self, llm) -> None:
        self._llm = llm
        self._cache: dict[str, asyncio.Task] = {}
        self.card = AgentCard(
            name=self.name,
            description="Classifies the Vietnamese customer message into a claim type. Cached by message hash.",
            data_scope=[],
            inputs="{'message': str}",
            outputs="{'claim_type', 'customer_expectation', 'summary', 'cached'}",
            uses_llm=llm is not None,
            model=getattr(llm, "model", None) if llm else None,
        )

    async def handle(self, message: Message) -> dict:
        text = message.payload["message"]
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()

        cached = key in self._cache
        if not cached:
            # No await between the check and the insert, so this is race-free.
            self._cache[key] = asyncio.create_task(self._classify(text))

        result = await self._cache[key]
        return {**result, "cached": cached}

    async def _classify(self, text: str) -> dict:
        if self._llm is None:
            return dict(FALLBACK)
        result = await self._llm.complete_json(SYSTEM_PROMPT, text, IntakeResult)
        if result is None:
            return dict(FALLBACK)
        return result.model_dump()
