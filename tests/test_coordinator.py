import json

import pytest

from src.a2a.message import new_message
from src.a2a.registry import AgentRegistry
from src.a2a.trace import TraceWriter
from src.agents.coordinator import Coordinator
from src.main import build_registry, run_all
from src.models import CaseOutput


@pytest.fixture
def trace(tmp_path):
    writer = TraceWriter(tmp_path / "trace.jsonl")
    yield writer
    writer.close()


@pytest.fixture
def registry(dataset, trace):
    return build_registry(dataset, None, trace)


def test_registry_holds_all_seven_agents(registry):
    assert [card.name for card in registry.cards()] == [
        "coordinator", "delivery", "intake", "order_seller", "payment", "policy", "verifier"
    ]


def test_coordinator_has_no_data_scope(registry):
    assert registry.get("coordinator").card.data_scope == []


async def test_coordinator_produces_a_valid_output(registry, case_by_id):
    response = await registry.dispatch(
        new_message("EC_001", "runner", "coordinator", "request", {"case": case_by_id["EC_001"]})
    )
    assert response.role == "response"
    result = response.payload
    assert result["case_id"] == "EC_001"
    assert result["verified"] is True
    CaseOutput.model_validate(result["output"])
    assert result["output"]["assessment"]["primary_issue"] == "late_delivery_seller"


async def test_coordinator_raises_when_a_domain_agent_errors(dataset, trace, case_by_id):
    registry = build_registry(dataset, None, trace)

    class Broken:
        card = registry.get("payment").card

        async def handle(self, message):
            raise RuntimeError("payment down")

    registry.register(Broken())
    with pytest.raises(RuntimeError, match="payment"):
        await Coordinator(registry).handle(
            new_message("EC_001", "runner", "coordinator", "request", {"case": case_by_id["EC_001"]})
        )


async def test_trace_records_every_handoff(dataset, tmp_path, case_by_id):
    path = tmp_path / "trace.jsonl"
    writer = TraceWriter(path)
    registry = build_registry(dataset, None, writer)
    await registry.dispatch(
        new_message("EC_001", "runner", "coordinator", "request", {"case": case_by_id["EC_001"]})
    )
    writer.close()
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    reached = {line["to_agent"] for line in lines if line["role"] == "request"}
    assert {"intake", "order_seller", "payment", "delivery", "policy", "verifier"} <= reached


async def test_run_all_returns_one_result_per_case(dataset, trace, cases):
    results = await run_all(dataset, None, trace, cases[:5], concurrency=3)
    assert [r["case_id"] for r in results] == [c["case_id"] for c in cases[:5]]


async def test_run_all_falls_back_when_a_case_explodes(dataset, tmp_path, cases):
    writer = TraceWriter(tmp_path / "trace.jsonl")
    registry_cases = cases[:3]

    import src.main as main_module

    original = main_module.build_registry

    def broken_registry(ds, llm, tr):
        registry = original(ds, llm, tr)

        class Broken:
            card = registry.get("delivery").card

            async def handle(self, message):
                raise RuntimeError("delivery down")

        registry.register(Broken())
        return registry

    main_module.build_registry = broken_registry
    try:
        results = await run_all(dataset, None, writer, registry_cases, concurrency=2)
    finally:
        main_module.build_registry = original
        writer.close()

    assert len(results) == 3
    for result in results:
        assert result["fallback"] is True
        CaseOutput.model_validate(result["output"])


async def test_run_all_covers_all_fifty_cases(dataset, trace, cases):
    results = await run_all(dataset, None, trace, cases, concurrency=10)
    assert len(results) == 50
    for result in results:
        CaseOutput.model_validate(result["output"])
        assert result["output"]["case_id"] == result["case_id"]
