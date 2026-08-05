import collections
import json
from pathlib import Path

import pytest

from src.agents.verifier import resolve_evidence
from src.domain.evidence import EVIDENCE_PATTERN
from src.domain.facts import full_facts
from src.domain.money import SPLIT_TOLERANCE, ZERO, as_float
from src.domain.rules import apply_policy
from src.domain.scope import AGENT_SCOPES, DataScope
from src.models import CaseOutput

REPO_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = REPO_ROOT / "output"

GOLDEN = {
    "unsupported_late_claim": 9,
    "valid_split_payment": 9,
    "late_delivery_seller": 8,
    "canceled_order_paid": 8,
    "unavailable_order_paid": 8,
    "late_delivery_logistics": 8,
}


@pytest.fixture(scope="module")
def outputs() -> dict[str, dict]:
    paths = sorted(OUTPUT_DIR.glob("EC_*.json"))
    if not paths:
        pytest.skip("run `py -m src.main` first to produce output/")
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in paths}


@pytest.fixture(scope="module")
def verifier_scope(dataset):
    return DataScope(dataset, AGENT_SCOPES["verifier"])


def test_exactly_fifty_files_and_no_strays(outputs):
    assert len(outputs) == 50
    expected = {f"EC_{i:03d}" for i in range(1, 51)}
    assert set(outputs) == expected
    assert {p.name for p in OUTPUT_DIR.glob("*") if p.is_file()} == {
        f"{case_id}.json" for case_id in expected
    }


def test_every_file_validates_against_the_schema(outputs):
    for case_id, payload in outputs.items():
        CaseOutput.model_validate(payload), case_id


def test_case_id_matches_the_filename(outputs):
    for case_id, payload in outputs.items():
        assert payload["case_id"] == case_id


def test_golden_distribution_is_intact(outputs):
    counts = collections.Counter(p["assessment"]["primary_issue"] for p in outputs.values())
    assert dict(counts) == GOLDEN


def test_all_caps_are_respected(outputs):
    for case_id, payload in outputs.items():
        entities = payload["affected_entities"]
        for key in ("order_ids", "item_ids", "seller_ids", "payment_ids"):
            assert len(entities[key]) <= 5, (case_id, key)
        assert len(payload["evidence_ids"]) <= 10, case_id
        assert len(payload["root_cause_analysis"]["ranked_causes"]) <= 3, case_id
        assert len(payload["root_cause_analysis"]["responsible_parties"]) <= 3, case_id
        assert len(payload["resolution_actions"]) <= 5, case_id
        assert 0.0 <= payload["assessment"]["confidence"] <= 1.0, case_id


def test_entity_ids_carry_no_prefix(outputs):
    """affected_entities uses `<order_id>:<n>`; only evidence_ids are prefixed."""
    for case_id, payload in outputs.items():
        for key in ("item_ids", "payment_ids"):
            for value in payload["affected_entities"][key]:
                assert not value.startswith(("item:", "payment:")), (case_id, value)
                assert value.count(":") == 1, (case_id, value)
        for value in payload["affected_entities"]["order_ids"]:
            assert ":" not in value, (case_id, value)


def test_every_evidence_id_is_well_formed_and_resolvable(outputs, verifier_scope):
    for case_id, payload in outputs.items():
        for evidence_id in payload["evidence_ids"]:
            assert EVIDENCE_PATTERN.match(evidence_id), (case_id, evidence_id)
            assert resolve_evidence(verifier_scope, evidence_id), (case_id, evidence_id)


def test_amounts_match_the_rule_engine(outputs, verifier_scope, case_by_id):
    for case_id, payload in outputs.items():
        order_id = case_by_id[case_id]["customer_request"]["claimed_order_id"]
        facts = full_facts(verifier_scope, order_id)
        outcome = apply_policy(facts)
        financial = payload["financial_resolution"]
        assert financial["currency"] == "BRL"
        assert financial["item_total_brl"] == as_float(facts.item_total), case_id
        assert financial["freight_total_brl"] == as_float(facts.freight_total), case_id
        assert financial["payment_total_brl"] == as_float(facts.payment_total), case_id
        assert financial["recommended_refund_brl"] == as_float(outcome.refund), case_id


def test_orders_without_items_report_zeroes_and_empty_sets(outputs, verifier_scope, case_by_id):
    for case_id, payload in outputs.items():
        order_id = case_by_id[case_id]["customer_request"]["claimed_order_id"]
        if full_facts(verifier_scope, order_id).item_count:
            continue
        assert payload["affected_entities"]["item_ids"] == [], case_id
        assert payload["affected_entities"]["seller_ids"] == [], case_id
        assert payload["financial_resolution"]["item_total_brl"] == 0.0, case_id
        assert payload["financial_resolution"]["freight_total_brl"] == 0.0, case_id


def test_payments_reconcile_except_for_unavailable_orders(outputs, verifier_scope, case_by_id):
    for case_id in outputs:
        order_id = case_by_id[case_id]["customer_request"]["claimed_order_id"]
        facts = full_facts(verifier_scope, order_id)
        if facts.order_status == "unavailable":
            assert facts.item_total == ZERO and facts.freight_total == ZERO, case_id
            continue
        difference = facts.payment_total - (facts.item_total + facts.freight_total)
        assert abs(difference) <= SPLIT_TOLERANCE, case_id


def test_action_required_cases_refund_and_no_action_cases_do_not(outputs):
    for case_id, payload in outputs.items():
        refund = payload["financial_resolution"]["recommended_refund_brl"]
        if payload["assessment"]["case_status"] == "no_action":
            assert refund == 0.0, case_id
        else:
            assert refund > 0.0, case_id


def test_ranked_causes_start_at_one_and_increment(outputs):
    for case_id, payload in outputs.items():
        ranks = [c["rank"] for c in payload["root_cause_analysis"]["ranked_causes"]]
        assert ranks == list(range(1, len(ranks) + 1)), case_id


def test_ec008_is_classified_as_canceled(outputs):
    assert outputs["EC_008"]["assessment"]["primary_issue"] == "canceled_order_paid"


def test_trace_covers_every_case():
    trace_path = REPO_ROOT / "logging" / "trace.jsonl"
    lines = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines() if line]
    task_ids = {line["task_id"] for line in lines}
    assert {f"EC_{i:03d}" for i in range(1, 51)} <= task_ids


def test_metadata_declares_model_and_framework():
    metadata = json.loads((REPO_ROOT / "logging" / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["model"] == "gpt-4o-mini"
    assert metadata["parameter_size"]
    assert metadata["framework"]
    assert metadata["runtime"]["cases"] == 50
