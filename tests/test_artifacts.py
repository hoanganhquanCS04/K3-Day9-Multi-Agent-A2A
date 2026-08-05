import json

from src.a2a.card import AgentCard
from src.artifacts import build_metadata, render_architecture, write_artifacts
from src.llm.client import DEFAULT_MODEL


def sample_cards() -> list[AgentCard]:
    return [
        AgentCard(name="policy", description="applies policy", data_scope=[],
                  inputs="findings", outputs="assessment", uses_llm=True, model=DEFAULT_MODEL),
        AgentCard(name="delivery", description="checks delivery", data_scope=["orders"],
                  inputs="order_id", outputs="Finding", uses_llm=True, model=DEFAULT_MODEL),
        AgentCard(name="verifier", description="verifies", data_scope=["orders", "sellers"],
                  inputs="draft", outputs="verdict", uses_llm=False, model=None),
    ]


def test_architecture_lists_every_agent():
    text = render_architecture(sample_cards())
    for name in ("policy", "delivery", "verifier"):
        assert name in text


def test_architecture_shows_the_empty_policy_scope():
    text = render_architecture(sample_cards())
    assert "none" in text.lower()


def test_architecture_marks_llm_usage():
    text = render_architecture(sample_cards())
    assert "yes" in text.lower() and "no" in text.lower()


def test_architecture_includes_the_handoff_flow():
    text = render_architecture(sample_cards())
    assert "Intake" in text
    assert "Coordinator" in text
    assert "Verifier" in text


def test_architecture_documents_root_cause_ownership():
    text = render_architecture(sample_cards())
    assert "SELLER_HANDOFF_AFTER_LIMIT" in text
    assert "MULTIPLE_PAYMENTS_RECONCILED" in text


def test_metadata_records_the_model_and_its_caveat():
    metadata = build_metadata(sample_cards(), DEFAULT_MODEL, 42.5, 50, 10)
    assert metadata["model"] == "gpt-4o-mini"
    assert "not disclosed" in metadata["parameter_size"].lower()
    assert "not disclosed" in metadata["parameter_size_note"].lower()


def test_metadata_records_framework_and_runtime():
    metadata = build_metadata(sample_cards(), DEFAULT_MODEL, 42.5, 50, 10)
    assert "a2a" in metadata["framework"].lower()
    assert metadata["runtime"]["cases"] == 50
    assert metadata["runtime"]["concurrency"] == 10
    assert metadata["runtime"]["elapsed_seconds"] == 42.5
    assert metadata["runtime"]["python"]


def test_metadata_lists_every_agent():
    metadata = build_metadata(sample_cards(), DEFAULT_MODEL, 1.0, 50, 10)
    assert [a["name"] for a in metadata["agents"]] == ["policy", "delivery", "verifier"]
    assert metadata["agents"][2]["uses_llm"] is False


def test_write_artifacts_creates_both_files(tmp_path):
    write_artifacts(sample_cards(), DEFAULT_MODEL, 3.0, 50, 10, tmp_path)
    architecture = tmp_path / "architecture.md"
    metadata = tmp_path / "logging" / "metadata.json"
    assert architecture.read_text(encoding="utf-8").startswith("#")
    assert json.loads(metadata.read_text(encoding="utf-8"))["model"] == "gpt-4o-mini"


def test_write_artifacts_overwrites_previous_content(tmp_path):
    (tmp_path / "architecture.md").write_text("stale", encoding="utf-8")
    write_artifacts(sample_cards(), DEFAULT_MODEL, 3.0, 50, 10, tmp_path)
    assert "stale" not in (tmp_path / "architecture.md").read_text(encoding="utf-8")
