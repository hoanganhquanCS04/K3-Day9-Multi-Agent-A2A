"""Agent capability descriptor. architecture.md is generated from these."""

from pydantic import BaseModel, ConfigDict


class AgentCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    data_scope: list[str]
    inputs: str
    outputs: str
    uses_llm: bool
    model: str | None = None
