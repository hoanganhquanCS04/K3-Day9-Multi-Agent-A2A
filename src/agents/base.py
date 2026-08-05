"""Shared shape for the three domain agents.

All three do the same thing over a different scope and fact builder: compute
deterministic facts with a tool, then ask the LLM only for qualitative
observations and a confidence score. The LLM never sees a field it could use
to alter a number.
"""

import json

from src.a2a.card import AgentCard
from src.a2a.message import Message
from src.domain.loader import Dataset
from src.domain.scope import AGENT_SCOPES, DataScope
from src.llm.schemas import DomainAssessment
from src.models import Finding


class DomainAgent:
    name: str = ""
    description: str = ""
    inputs: str = "{'order_id': str}"
    outputs: str = "Finding"
    system_prompt: str = ""

    def __init__(self, dataset: Dataset, llm) -> None:
        self.scope = DataScope(dataset, AGENT_SCOPES[self.name])
        self._llm = llm
        self.card = AgentCard(
            name=self.name,
            description=self.description,
            data_scope=sorted(AGENT_SCOPES[self.name]),
            inputs=self.inputs,
            outputs=self.outputs,
            uses_llm=llm is not None,
            model=getattr(llm, "model", None) if llm else None,
        )

    def build_facts(self, order_id: str) -> dict:
        raise NotImplementedError

    def build_evidence(self, order_id: str, facts: dict) -> list[str]:
        raise NotImplementedError

    async def handle(self, message: Message) -> dict:
        order_id = message.payload["order_id"]
        facts = self.build_facts(order_id)
        observations, confidence = await self._assess(facts)
        return Finding(
            agent=self.name,
            facts=facts,
            observations=observations,
            domain_confidence=confidence,
            evidence_ids=self.build_evidence(order_id, facts),
        ).model_dump()

    async def _assess(self, facts: dict) -> tuple[list[str], float]:
        """Ask the LLM to judge the domain. Any failure degrades to full confidence."""
        if self._llm is None:
            return [], 1.0
        result = await self._llm.complete_json(
            self.system_prompt,
            json.dumps(facts, ensure_ascii=False, indent=2),
            DomainAssessment,
        )
        if result is None:
            return [], 1.0
        # The score only moves when the agent actually found something wrong.
        # A hedged number on a record it just declared clean is not evidence of
        # doubt, and it would otherwise leak straight into the case confidence.
        confidence = result.domain_confidence if result.anomaly_detected else 1.0
        return list(result.observations), confidence
