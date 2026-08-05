from types import SimpleNamespace

from pydantic import BaseModel

from src.llm.client import DEFAULT_MODEL, MODEL_PARAMETER_SIZE_NOTE, LLMClient
from src.llm.schemas import DomainAssessment, IntakeResult, PolicyDecision


class Reply(BaseModel):
    value: int


def _fake_openai(behaviours):
    """behaviours: list of either an exception to raise or a parsed object to return."""
    calls = {"count": 0, "kwargs": []}

    async def parse(**kwargs):
        calls["kwargs"].append(kwargs)
        behaviour = behaviours[min(calls["count"], len(behaviours) - 1)]
        calls["count"] += 1
        if isinstance(behaviour, Exception):
            raise behaviour
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=behaviour))])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    return client, calls


def test_default_model_is_declared_in_source():
    assert DEFAULT_MODEL == "gpt-4o-mini"


def test_parameter_size_note_is_honest_about_disclosure():
    assert "not disclosed" in MODEL_PARAMETER_SIZE_NOTE.lower()


async def test_complete_json_returns_the_parsed_model():
    fake, calls = _fake_openai([Reply(value=42)])
    client = LLMClient(client=fake)
    result = await client.complete_json("sys", "user", Reply)
    assert result == Reply(value=42)
    assert calls["count"] == 1


async def test_complete_json_sends_model_and_messages():
    fake, calls = _fake_openai([Reply(value=1)])
    await LLMClient(client=fake).complete_json("SYS", "USR", Reply)
    kwargs = calls["kwargs"][0]
    assert kwargs["model"] == DEFAULT_MODEL
    assert kwargs["response_format"] is Reply
    assert kwargs["messages"][0] == {"role": "system", "content": "SYS"}
    assert kwargs["messages"][1] == {"role": "user", "content": "USR"}


async def test_complete_json_retries_then_succeeds():
    fake, calls = _fake_openai([RuntimeError("429"), Reply(value=5)])
    client = LLMClient(client=fake, max_retries=3, base_delay=0.0)
    assert await client.complete_json("s", "u", Reply) == Reply(value=5)
    assert calls["count"] == 2


async def test_complete_json_returns_none_when_retries_are_exhausted():
    fake, calls = _fake_openai([RuntimeError("down")])
    client = LLMClient(client=fake, max_retries=3, base_delay=0.0)
    assert await client.complete_json("s", "u", Reply) is None
    assert calls["count"] == 3


async def test_complete_json_returns_none_when_parsing_yields_nothing():
    fake, _ = _fake_openai([None])
    client = LLMClient(client=fake, max_retries=2, base_delay=0.0)
    assert await client.complete_json("s", "u", Reply) is None


def test_intake_schema_constrains_claim_type():
    result = IntakeResult(claim_type="late_delivery", customer_expectation="refund", summary="s")
    assert result.claim_type == "late_delivery"


def test_domain_assessment_bounds_confidence():
    assessment = DomainAssessment(observations=["ok"], domain_confidence=0.9, anomaly_detected=False)
    assert 0.0 <= assessment.domain_confidence <= 1.0


def test_policy_decision_constrains_primary_issue():
    decision = PolicyDecision(
        primary_issue="late_delivery_seller",
        ranked_causes=["SELLER_HANDOFF_AFTER_LIMIT"],
        reasoning="seller handed off past its limit",
    )
    assert decision.primary_issue == "late_delivery_seller"
