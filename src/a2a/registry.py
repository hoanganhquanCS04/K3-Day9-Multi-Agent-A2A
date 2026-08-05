"""Agent registry and the single permitted inter-agent call path.

Agents never invoke one another's methods directly; everything goes through
`dispatch`, which is also what makes the trace complete by construction.
"""

from typing import Protocol

from src.a2a.card import AgentCard
from src.a2a.message import Message, new_message
from src.a2a.trace import TraceWriter


class Agent(Protocol):
    card: AgentCard

    async def handle(self, message: Message) -> dict: ...


class AgentRegistry:
    def __init__(self, trace: TraceWriter) -> None:
        self._agents: dict[str, Agent] = {}
        self._trace = trace

    def register(self, agent: Agent) -> None:
        self._agents[agent.card.name] = agent

    def get(self, name: str) -> Agent:
        return self._agents[name]

    def cards(self) -> list[AgentCard]:
        return [self._agents[name].card for name in sorted(self._agents)]

    async def dispatch(self, message: Message) -> Message:
        agent = self._agents[message.to_agent]
        self._trace.write(message)
        try:
            payload = await agent.handle(message)
            role = "response"
        except Exception as exc:  # noqa: BLE001 - surfaced as an error envelope
            payload = {"error": f"{type(exc).__name__}: {exc}"}
            role = "error"
        response = new_message(
            task_id=message.task_id,
            from_agent=message.to_agent,
            to_agent=message.from_agent,
            role=role,
            payload=payload,
        )
        self._trace.write(response)
        return response
