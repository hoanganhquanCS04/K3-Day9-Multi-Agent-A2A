import json

import pytest

from src.a2a.card import AgentCard
from src.a2a.message import Message, new_message
from src.a2a.registry import AgentRegistry
from src.a2a.trace import TraceWriter


class EchoAgent:
    def __init__(self, name: str = "echo") -> None:
        self.card = AgentCard(
            name=name,
            description="returns its input",
            data_scope=[],
            inputs="anything",
            outputs="the same thing",
            uses_llm=False,
            model=None,
        )

    async def handle(self, message: Message) -> dict:
        return {"echoed": message.payload}


class ExplodingAgent:
    def __init__(self) -> None:
        self.card = AgentCard(
            name="boom",
            description="always fails",
            data_scope=[],
            inputs="anything",
            outputs="nothing",
            uses_llm=False,
            model=None,
        )

    async def handle(self, message: Message) -> dict:
        raise RuntimeError("detonated")


@pytest.fixture
def trace(tmp_path):
    writer = TraceWriter(tmp_path / "trace.jsonl")
    yield writer
    writer.close()


def _lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_new_message_populates_identity_fields():
    message = new_message("EC_001", "coordinator", "payment", "request", {"order_id": "o1"})
    assert message.task_id == "EC_001"
    assert message.from_agent == "coordinator"
    assert message.to_agent == "payment"
    assert message.role == "request"
    assert message.msg_id
    assert message.created_at


def test_message_ids_are_unique():
    a = new_message("t", "a", "b", "request", {})
    b = new_message("t", "a", "b", "request", {})
    assert a.msg_id != b.msg_id


def test_trace_writer_truncates_on_open(tmp_path):
    path = tmp_path / "trace.jsonl"
    path.write_text("stale line\n", encoding="utf-8")
    writer = TraceWriter(path)
    writer.close()
    assert path.read_text(encoding="utf-8") == ""


def test_trace_writer_emits_one_json_object_per_line(tmp_path):
    path = tmp_path / "trace.jsonl"
    writer = TraceWriter(path)
    writer.write(new_message("EC_001", "a", "b", "request", {"k": 1}))
    writer.write(new_message("EC_001", "b", "a", "response", {"k": 2}))
    writer.close()
    lines = _lines(path)
    assert len(lines) == 2
    assert lines[0]["from_agent"] == "a"
    assert lines[1]["role"] == "response"


async def test_dispatch_returns_a_response_message(trace):
    registry = AgentRegistry(trace)
    registry.register(EchoAgent())
    response = await registry.dispatch(
        new_message("EC_001", "coordinator", "echo", "request", {"v": 7})
    )
    assert response.role == "response"
    assert response.from_agent == "echo"
    assert response.to_agent == "coordinator"
    assert response.payload == {"echoed": {"v": 7}}


async def test_dispatch_logs_both_request_and_response(tmp_path):
    path = tmp_path / "trace.jsonl"
    writer = TraceWriter(path)
    registry = AgentRegistry(writer)
    registry.register(EchoAgent())
    await registry.dispatch(new_message("EC_001", "coordinator", "echo", "request", {}))
    writer.close()
    roles = [line["role"] for line in _lines(path)]
    assert roles == ["request", "response"]


async def test_dispatch_converts_an_exception_into_an_error_message(tmp_path):
    path = tmp_path / "trace.jsonl"
    writer = TraceWriter(path)
    registry = AgentRegistry(writer)
    registry.register(ExplodingAgent())
    response = await registry.dispatch(
        new_message("EC_009", "coordinator", "boom", "request", {})
    )
    writer.close()
    assert response.role == "error"
    assert "detonated" in response.payload["error"]
    assert [line["role"] for line in _lines(path)] == ["request", "error"]


async def test_dispatch_to_an_unregistered_agent_raises(trace):
    registry = AgentRegistry(trace)
    with pytest.raises(KeyError):
        await registry.dispatch(new_message("EC_001", "coordinator", "ghost", "request", {}))


def test_registry_exposes_cards_sorted_by_name(trace):
    registry = AgentRegistry(trace)
    registry.register(EchoAgent("zulu"))
    registry.register(EchoAgent("alpha"))
    assert [card.name for card in registry.cards()] == ["alpha", "zulu"]


def test_registry_get_returns_the_agent(trace):
    registry = AgentRegistry(trace)
    agent = EchoAgent()
    registry.register(agent)
    assert registry.get("echo") is agent
