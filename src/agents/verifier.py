"""Independent verification of a draft assessment.

The Verifier does not trust the findings or the draft. It re-reads the source
tables, re-runs the rule engine, and resolves every evidence ID against a real
row. Anything that fails means the output is rebuilt from the engine rather
than patched, so a partially wrong answer never survives.

`rebuild_output` doubles as the last-resort fallback in main.py, which is what
guarantees the run always emits 50 files.
"""

from pydantic import ValidationError

from src.a2a.card import AgentCard
from src.a2a.message import Message
from src.agents.policy import BASE_CONFIDENCE, CANONICAL_CAUSE, build_case_output, derive_outcome
from src.domain.evidence import EVIDENCE_PATTERN
from src.domain.facts import full_facts
from src.domain.loader import Dataset
from src.domain.money import as_float
from src.domain.rules import apply_policy
from src.domain.scope import AGENT_SCOPES, DataScope
from src.models import ROOT_CAUSE_CODES, CaseOutput


def resolve_evidence(scope: DataScope, evidence_id: str) -> bool:
    """True only when the ID is well-formed AND points at a row that exists."""
    if not EVIDENCE_PATTERN.match(evidence_id):
        return False

    kind, _, rest = evidence_id.partition(":")
    if kind == "order":
        return scope.get_order(rest) is not None
    if kind == "seller":
        return scope.seller_exists(rest)
    if kind == "policy":
        return rest in ROOT_CAUSE_CODES
    if kind == "item":
        order_id, _, index = rest.rpartition(":")
        return any(item.order_item_id == int(index) for item in scope.get_items(order_id))
    if kind == "payment":
        order_id, _, index = rest.rpartition(":")
        return any(p.payment_sequential == int(index) for p in scope.get_payments(order_id))
    return False


def rebuild_output(
    scope: DataScope, case_id: str, order_id: str, confidence: float
) -> CaseOutput:
    """Reconstruct the answer from source data using only the rule engine."""
    facts = full_facts(scope, order_id)
    return build_case_output(case_id, facts, apply_policy(facts), confidence)


class VerifierAgent:
    name = "verifier"

    def __init__(self, dataset: Dataset) -> None:
        self.scope = DataScope(dataset, AGENT_SCOPES[self.name])
        self.card = AgentCard(
            name=self.name,
            description="Re-reads source data, re-runs the rule engine, and resolves every evidence ID. Rebuilds the output on any mismatch.",
            data_scope=sorted(AGENT_SCOPES[self.name]),
            inputs="{'case_id', 'order_id', 'output'}",
            outputs="{'output', 'verified', 'rebuilt', 'issues'}",
            uses_llm=False,
            model=None,
        )

    async def handle(self, message: Message) -> dict:
        case_id = message.payload["case_id"]
        order_id = message.payload["order_id"]
        draft = message.payload["output"]

        issues: list[str] = []
        confidence = BASE_CONFIDENCE

        try:
            parsed = CaseOutput.model_validate(draft)
            confidence = parsed.assessment.confidence
        except ValidationError as exc:
            issues.append(f"schema: {exc.error_count()} validation error(s)")
            parsed = None

        facts = full_facts(self.scope, order_id)

        if parsed is not None:
            issue = parsed.assessment.primary_issue
            if issue in CANONICAL_CAUSE:
                cause = (
                    parsed.root_cause_analysis.ranked_causes[0].cause_code
                    if parsed.root_cause_analysis.ranked_causes
                    else CANONICAL_CAUSE[issue]
                )
                agent_outcome = derive_outcome(facts, issue, cause)
                expected = {
                    "item_total_brl": as_float(facts.item_total),
                    "freight_total_brl": as_float(facts.freight_total),
                    "payment_total_brl": as_float(facts.payment_total),
                    "recommended_refund_brl": as_float(agent_outcome.refund),
                }
                actual = parsed.financial_resolution.model_dump()
                for field, value in expected.items():
                    if actual[field] != value:
                        issues.append(f"{field}: draft {actual[field]} != derived {value}")

            unresolved = [
                e for e in parsed.evidence_ids if not resolve_evidence(self.scope, e)
            ]
            if unresolved:
                issues.append(f"evidence: unresolvable {unresolved}")

        if issues:
            output = rebuild_output(self.scope, case_id, order_id, confidence)
            return {
                "output": output.model_dump(),
                "verified": False,
                "rebuilt": True,
                "issues": issues,
            }

        return {"output": draft, "verified": True, "rebuilt": False, "issues": []}
