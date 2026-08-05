"""Routes a case through the agent network.

Holds no data scope: it assigns work, collects findings, and hands them on.
It raises on any error envelope rather than inventing a result, because it
cannot read data and therefore cannot build a trustworthy fallback. That
responsibility belongs to run_all, which can.
"""

import asyncio

from src.a2a.card import AgentCard
from src.a2a.message import Message, new_message
from src.a2a.registry import AgentRegistry

DOMAIN_AGENTS = ("order_seller", "payment", "delivery")


class Coordinator:
    name = "coordinator"

    def __init__(self, registry: AgentRegistry) -> None:
        self._registry = registry
        self.card = AgentCard(
            name=self.name,
            description="Fans work out to the domain agents, collects findings, then routes them to policy and verification.",
            data_scope=[],
            inputs="{'case': <input JSON>}",
            outputs="{'output', 'case_id', 'claim_type', 'conflict', 'verified', 'rebuilt', 'issues'}",
            uses_llm=False,
            model=None,
        )

    async def handle(self, message: Message) -> dict:
        case = message.payload["case"]
        case_id = case["case_id"]
        order_id = case["customer_request"]["claimed_order_id"]

        intake = self._unwrap(
            await self._send(case_id, "intake", {"message": case["customer_request"]["message"]})
        )

        responses = await asyncio.gather(
            *[self._send(case_id, agent, {"order_id": order_id}) for agent in DOMAIN_AGENTS]
        )
        findings = {
            agent: self._unwrap(response)
            for agent, response in zip(DOMAIN_AGENTS, responses)
        }

        policy = self._unwrap(
            await self._send(
                case_id, "policy",
                {"case_id": case_id, "order_id": order_id, "findings": findings},
            )
        )

        verified = self._unwrap(
            await self._send(
                case_id, "verifier",
                {"case_id": case_id, "order_id": order_id, "output": policy["output"]},
            )
        )

        return {
            "case_id": case_id,
            "output": verified["output"],
            "claim_type": intake["claim_type"],
            "conflict": policy["conflict"],
            "verified": verified["verified"],
            "rebuilt": verified["rebuilt"],
            "issues": verified["issues"],
        }

    async def _send(self, case_id: str, to_agent: str, payload: dict) -> Message:
        return await self._registry.dispatch(
            new_message(case_id, self.name, to_agent, "request", payload)
        )

    @staticmethod
    def _unwrap(response: Message) -> dict:
        if response.role == "error":
            raise RuntimeError(f"{response.from_agent} failed: {response.payload['error']}")
        return response.payload
