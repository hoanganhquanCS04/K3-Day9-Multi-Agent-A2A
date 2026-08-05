import asyncio

from src.a2a.message import new_message
from src.agents.intake import IntakeAgent
from src.llm.schemas import IntakeResult

LATE = "Tôi cho rằng đơn hàng được giao trễ. Hãy kiểm tra nguyên nhân và quyền lợi phù hợp."
SPLIT = "Tôi thấy đơn hàng có nhiều dòng thanh toán và lo rằng mình bị thu trùng. Hãy đối soát giúp tôi."


class CountingLLM:
    model = "stub-model"

    def __init__(self, result):
        self._result = result
        self.count = 0

    async def complete_json(self, system, user, schema):
        self.count += 1
        await asyncio.sleep(0)
        return self._result


def ask(agent, text):
    return agent.handle(new_message("EC_001", "coordinator", "intake", "request", {"message": text}))


def test_intake_has_no_data_scope():
    assert IntakeAgent(None).card.data_scope == []


async def test_intake_returns_the_classified_claim():
    llm = CountingLLM(IntakeResult(claim_type="late_delivery", customer_expectation="refund", summary="late"))
    result = await ask(IntakeAgent(llm), LATE)
    assert result["claim_type"] == "late_delivery"
    assert result["customer_expectation"] == "refund"
    assert result["cached"] is False


async def test_identical_messages_hit_the_cache():
    llm = CountingLLM(IntakeResult(claim_type="late_delivery", customer_expectation="r", summary="s"))
    agent = IntakeAgent(llm)
    await ask(agent, LATE)
    second = await ask(agent, LATE)
    assert llm.count == 1
    assert second["cached"] is True


async def test_distinct_messages_each_cost_one_call():
    llm = CountingLLM(IntakeResult(claim_type="other", customer_expectation="r", summary="s"))
    agent = IntakeAgent(llm)
    await ask(agent, LATE)
    await ask(agent, SPLIT)
    assert llm.count == 2


async def test_concurrent_identical_messages_still_cost_one_call():
    llm = CountingLLM(IntakeResult(claim_type="late_delivery", customer_expectation="r", summary="s"))
    agent = IntakeAgent(llm)
    await asyncio.gather(*[ask(agent, LATE) for _ in range(50)])
    assert llm.count == 1


async def test_llm_failure_falls_back_to_other():
    result = await ask(IntakeAgent(CountingLLM(None)), LATE)
    assert result["claim_type"] == "other"
    assert result["summary"] == ""


async def test_missing_llm_falls_back_without_crashing():
    result = await ask(IntakeAgent(None), LATE)
    assert result["claim_type"] == "other"
