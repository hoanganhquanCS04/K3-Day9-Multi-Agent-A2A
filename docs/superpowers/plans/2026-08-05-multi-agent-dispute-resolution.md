# Multi-Agent A2A Dispute Resolution — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a 7-agent in-process A2A system that resolves 50 Olist e-commerce dispute cases into 50 schema-valid JSON files, with deterministic money arithmetic and independent verification.

**Architecture:** Agent boundaries are enforced by data scope — each agent receives a `DataScope` that opens only its permitted tables and raises on anything else. The Policy Agent gets an empty scope, so it physically cannot query CSVs and must rely on handed-off `Finding` objects. The Verifier re-reads source data independently and re-runs the rule engine to catch fabricated evidence. Every LLM path degrades to the pure rule engine, which was verified correct on all 50 cases during design.

**Tech Stack:** Python 3.13 (`py` launcher on Windows), `pydantic` v2, `openai` v2 async client with structured outputs, `asyncio`, `pytest` + `pytest-asyncio`, stdlib `csv` and `decimal`.

## Global Constraints

- Repo root: `d:\AI_Thuc_Chien\Lab09\K3-Day9-Multi-Agent-A2A`. All paths below are relative to it.
- Model: `gpt-4o-mini`. The model name lives in **source code** (`src/llm/client.py`), never in `.env`. Only `OPENAI_API_KEY` goes in `.env`.
- `.env` must never be committed. `.gitignore` must cover it before any key is written.
- All money uses `Decimal` with `ROUND_HALF_UP` quantized to 2 decimal places. **Never use `float` for arithmetic** — only when serializing to JSON.
- Split-payment reconciliation tolerance: `0.10` BRL, inclusive (`<=`).
- Timestamp format is exactly `%Y-%m-%d %H:%M:%S`. Empty string parses to `None`. **Any comparison involving `None` evaluates to `False`.**
- Load only 4 CSVs: `olist_orders_dataset.csv`, `olist_order_items_dataset.csv`, `olist_order_payments_dataset.csv`, `olist_sellers_dataset.csv`. Never load `geolocation` (62 MB / 1,000,163 rows), `customers`, `products`, `order_reviews`, or `category_translation`.
- Output caps: 5 IDs per entity set, 10 evidence IDs, 3 ranked causes, 3 responsible parties, 5 resolution actions. `confidence` in `[0, 1]`.
- Format difference that must not be confused: `affected_entities.item_ids` / `payment_ids` use **no prefix** (`<order_id>:<n>`), while `evidence_ids` use **prefixes** (`item:<order_id>:<n>`, `payment:<order_id>:<seq>`).
- Golden distribution across the 50 cases: `unsupported_late_claim` 9, `valid_split_payment` 9, `late_delivery_seller` 8, `canceled_order_paid` 8, `unavailable_order_paid` 8, `late_delivery_logistics` 8.
- `logging/trace.jsonl` is truncated at the start of each run (never appended across runs).
- Run tests with `py -m pytest`. Windows shell is PowerShell.
- Branch: `feat/multi-agent-dispute-resolution` (already checked out).

---

## File Structure

| File | Responsibility |
|---|---|
| `requirements.txt` | Pinned deps |
| `.gitignore` | Excludes `.env`, `__pycache__`, `.pytest_cache` |
| `src/domain/money.py` | All Decimal arithmetic; nothing else does money math |
| `src/models.py` | Output schema (`CaseOutput` + submodels) and `Finding` |
| `src/domain/loader.py` | CSV → frozen row dataclasses → `Dataset` |
| `src/domain/scope.py` | `DataScope` access control + per-agent scope table |
| `src/domain/rules.py` | `CaseFacts` → `RuleOutcome`; pure decision table, imports nothing from `llm/` |
| `src/domain/evidence.py` | Evidence ID construction and cap ordering |
| `src/a2a/message.py` | `Message` envelope |
| `src/a2a/card.py` | `AgentCard` |
| `src/a2a/trace.py` | `TraceWriter` |
| `src/a2a/registry.py` | `AgentRegistry.dispatch()` — the only inter-agent call path |
| `src/llm/schemas.py` | Structured-output response models |
| `src/llm/client.py` | Async OpenAI client, retry/backoff, model constant |
| `src/agents/order_seller.py` | Did the seller hand off on time? |
| `src/agents/payment.py` | Does the money reconcile? |
| `src/agents/delivery.py` | Did the carrier deliver on time? |
| `src/agents/intake.py` | Vietnamese message → claim type (cached by message hash) |
| `src/agents/policy.py` | Rule engine + LLM classification + conflict resolution + confidence |
| `src/agents/verifier.py` | Independent re-read, re-run, schema and evidence validation |
| `src/agents/coordinator.py` | Fan-out, collect, route, trace |
| `src/main.py` | Async run over 50 cases, artifact writing |
| `src/artifacts.py` | `architecture.md` and `metadata.json` generation |
| `tests/conftest.py` | Session-scoped dataset and case fixtures |
| `tests/test_*.py` | One test module per source module |

---

### Task 1: Project scaffold and money arithmetic

**Files:**
- Create: `requirements.txt`, `.gitignore`, `src/__init__.py`, `src/domain/__init__.py`, `src/domain/money.py`
- Test: `tests/__init__.py`, `tests/test_money.py`

**Interfaces:**
- Consumes: nothing
- Produces: `to_money(value) -> Decimal`, `money_sum(values: Iterable) -> Decimal`, `as_float(d: Decimal) -> float`, `SPLIT_TOLERANCE: Decimal`, `ZERO: Decimal`

- [ ] **Step 1: Create `.gitignore` before anything else**

```gitignore
.env
__pycache__/
*.pyc
.pytest_cache/
.venv/
```

- [ ] **Step 2: Create `requirements.txt`**

```text
openai==2.46.0
pydantic==2.13.4
python-dotenv==1.2.2
pytest==8.3.4
pytest-asyncio==0.25.2
```

- [ ] **Step 3: Install dependencies**

Run: `py -m pip install -r requirements.txt`
Expected: all five packages report installed or already satisfied.

- [ ] **Step 4: Create empty package markers**

Create `src/__init__.py`, `src/domain/__init__.py`, `tests/__init__.py` as empty files.

- [ ] **Step 5: Write the failing test**

Create `tests/test_money.py`:

```python
from decimal import Decimal

from src.domain.money import ZERO, SPLIT_TOLERANCE, as_float, money_sum, to_money


def test_to_money_quantizes_to_two_places():
    assert to_money("58.9") == Decimal("58.90")
    assert to_money(13.29) == Decimal("13.29")


def test_to_money_rounds_half_up():
    assert to_money("0.125") == Decimal("0.13")
    assert to_money("0.135") == Decimal("0.14")


def test_money_sum_has_no_float_drift():
    # These are real EC_001 values; float arithmetic yields -0.00 here.
    total = money_sum(["119.90", "12.04"])
    assert total == Decimal("131.94")
    assert total - to_money("131.94") == ZERO


def test_money_sum_of_empty_is_zero():
    assert money_sum([]) == ZERO


def test_as_float_is_json_safe():
    assert as_float(Decimal("0.00")) == 0.0
    assert as_float(Decimal("131.94")) == 131.94


def test_split_tolerance_value():
    assert SPLIT_TOLERANCE == Decimal("0.10")
```

- [ ] **Step 6: Run test to verify it fails**

Run: `py -m pytest tests/test_money.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.domain.money'`

- [ ] **Step 7: Write the implementation**

Create `src/domain/money.py`:

```python
"""All monetary arithmetic. No other module performs money math.

Float is never used for arithmetic here; `as_float` exists solely to
serialize a settled Decimal into JSON.
"""

from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable

CENTS = Decimal("0.01")
ZERO = Decimal("0.00")
SPLIT_TOLERANCE = Decimal("0.10")


def to_money(value) -> Decimal:
    """Parse any numeric or string value into a 2dp Decimal, ROUND_HALF_UP."""
    return Decimal(str(value)).quantize(CENTS, rounding=ROUND_HALF_UP)


def money_sum(values: Iterable) -> Decimal:
    """Sum values as money. Empty input yields ZERO, not an error."""
    total = ZERO
    for value in values:
        total += to_money(value)
    return total.quantize(CENTS, rounding=ROUND_HALF_UP)


def as_float(amount: Decimal) -> float:
    """Convert a settled Decimal to float for JSON output only."""
    return float(amount)
```

- [ ] **Step 8: Run test to verify it passes**

Run: `py -m pytest tests/test_money.py -v`
Expected: 6 passed

- [ ] **Step 9: Commit**

```bash
git add .gitignore requirements.txt src/__init__.py src/domain/__init__.py src/domain/money.py tests/__init__.py tests/test_money.py
git commit -m "feat: add project scaffold and Decimal money arithmetic"
```

---

### Task 2: Output schema and Finding contract

**Files:**
- Create: `src/models.py`
- Test: `tests/test_models.py`

**Interfaces:**
- Consumes: nothing
- Produces: `CaseOutput`, `Assessment`, `AffectedEntities`, `RankedCause`, `ResponsibleParty`, `RootCauseAnalysis`, `FinancialResolution`, `Finding`, `PRIMARY_ISSUES: tuple[str, ...]`, `ROOT_CAUSE_CODES: tuple[str, ...]`

- [ ] **Step 1: Write the failing test**

Create `tests/test_models.py`:

```python
import pytest
from pydantic import ValidationError

from src.models import (
    AffectedEntities,
    Assessment,
    CaseOutput,
    Finding,
    FinancialResolution,
    RankedCause,
    ResponsibleParty,
    RootCauseAnalysis,
)


def _valid_output() -> CaseOutput:
    return CaseOutput(
        case_id="EC_001",
        assessment=Assessment(
            primary_issue="late_delivery_seller",
            case_status="action_required",
            confidence=0.95,
        ),
        affected_entities=AffectedEntities(
            order_ids=["abc"], item_ids=["abc:1"], seller_ids=["s1"], payment_ids=["abc:1"]
        ),
        root_cause_analysis=RootCauseAnalysis(
            ranked_causes=[RankedCause(cause_code="SELLER_HANDOFF_AFTER_LIMIT", rank=1)],
            responsible_parties=[ResponsibleParty(party_type="seller", party_id="s1")],
        ),
        evidence_ids=["order:abc", "policy:SELLER_HANDOFF_AFTER_LIMIT"],
        financial_resolution=FinancialResolution(
            currency="BRL",
            item_total_brl=119.90,
            freight_total_brl=12.04,
            payment_total_brl=131.94,
            recommended_refund_brl=12.04,
        ),
        resolution_actions=["refund_freight"],
    )


def test_valid_output_round_trips_to_dict():
    data = _valid_output().model_dump()
    assert data["case_id"] == "EC_001"
    assert data["financial_resolution"]["currency"] == "BRL"


def test_confidence_above_one_is_rejected():
    with pytest.raises(ValidationError):
        Assessment(primary_issue="late_delivery_seller", case_status="action_required", confidence=1.5)


def test_unknown_primary_issue_is_rejected():
    with pytest.raises(ValidationError):
        Assessment(primary_issue="made_up_issue", case_status="no_action", confidence=0.5)


def test_unknown_case_status_is_rejected():
    with pytest.raises(ValidationError):
        Assessment(primary_issue="unsupported_late_claim", case_status="maybe", confidence=0.5)


def test_entity_set_caps_at_five():
    with pytest.raises(ValidationError):
        AffectedEntities(order_ids=["a", "b", "c", "d", "e", "f"], item_ids=[], seller_ids=[], payment_ids=[])


def test_evidence_caps_at_ten():
    data = _valid_output().model_dump()
    data["evidence_ids"] = [f"order:{i}" for i in range(11)]
    with pytest.raises(ValidationError):
        CaseOutput.model_validate(data)


def test_ranked_causes_cap_at_three():
    with pytest.raises(ValidationError):
        RootCauseAnalysis(
            ranked_causes=[RankedCause(cause_code="DELIVERY_WITHIN_ESTIMATE", rank=i) for i in range(1, 5)],
            responsible_parties=[],
        )


def test_resolution_actions_cap_at_five():
    output = _valid_output().model_dump()
    output["resolution_actions"] = ["refund_freight"] * 6
    with pytest.raises(ValidationError):
        CaseOutput.model_validate(output)


def test_empty_entity_sets_are_allowed():
    entities = AffectedEntities(order_ids=["a"], item_ids=[], seller_ids=[], payment_ids=["a:1"])
    assert entities.item_ids == []


def test_finding_separates_facts_from_llm_fields():
    finding = Finding(
        agent="payment",
        facts={"payment_total": "131.94"},
        observations=["single payment row"],
        domain_confidence=1.0,
        evidence_ids=["payment:abc:1"],
    )
    assert finding.facts["payment_total"] == "131.94"
    assert finding.domain_confidence == 1.0


def test_finding_confidence_is_bounded():
    with pytest.raises(ValidationError):
        Finding(agent="payment", facts={}, observations=[], domain_confidence=2.0, evidence_ids=[])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -m pytest tests/test_models.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.models'`

- [ ] **Step 3: Write the implementation**

Create `src/models.py`:

```python
"""Output schema and the inter-agent Finding contract.

Finding deliberately separates `facts` (computed by deterministic tools)
from `observations` and `domain_confidence` (produced by the LLM). The
split is structural: an LLM filling this schema has no field in which to
alter a monetary figure.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PRIMARY_ISSUES = (
    "canceled_order_paid",
    "unavailable_order_paid",
    "late_delivery_seller",
    "late_delivery_logistics",
    "valid_split_payment",
    "unsupported_late_claim",
)

ROOT_CAUSE_CODES = (
    "SELLER_HANDOFF_AFTER_LIMIT",
    "CARRIER_DELIVERED_AFTER_ESTIMATE",
    "ORDER_CANCELED_AFTER_PAYMENT",
    "ORDER_UNAVAILABLE_AFTER_PAYMENT",
    "MULTIPLE_PAYMENTS_RECONCILED",
    "DELIVERY_WITHIN_ESTIMATE",
)

PrimaryIssue = Literal[
    "canceled_order_paid",
    "unavailable_order_paid",
    "late_delivery_seller",
    "late_delivery_logistics",
    "valid_split_payment",
    "unsupported_late_claim",
]

CauseCode = Literal[
    "SELLER_HANDOFF_AFTER_LIMIT",
    "CARRIER_DELIVERED_AFTER_ESTIMATE",
    "ORDER_CANCELED_AFTER_PAYMENT",
    "ORDER_UNAVAILABLE_AFTER_PAYMENT",
    "MULTIPLE_PAYMENTS_RECONCILED",
    "DELIVERY_WITHIN_ESTIMATE",
]


class Assessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_issue: PrimaryIssue
    case_status: Literal["action_required", "no_action"]
    confidence: float = Field(ge=0.0, le=1.0)


class AffectedEntities(BaseModel):
    """IDs here carry NO prefix: item and payment IDs are `<order_id>:<n>`."""

    model_config = ConfigDict(extra="forbid")

    order_ids: list[str] = Field(max_length=5)
    item_ids: list[str] = Field(max_length=5)
    seller_ids: list[str] = Field(max_length=5)
    payment_ids: list[str] = Field(max_length=5)


class RankedCause(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cause_code: CauseCode
    rank: int = Field(ge=1)


class ResponsibleParty(BaseModel):
    model_config = ConfigDict(extra="forbid")

    party_type: Literal["seller", "logistics_provider", "platform"]
    party_id: str


class RootCauseAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ranked_causes: list[RankedCause] = Field(max_length=3)
    responsible_parties: list[ResponsibleParty] = Field(max_length=3)


class FinancialResolution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: Literal["BRL"]
    item_total_brl: float
    freight_total_brl: float
    payment_total_brl: float
    recommended_refund_brl: float


class CaseOutput(BaseModel):
    """Prefixed evidence IDs live here; unprefixed entity IDs live in AffectedEntities."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    assessment: Assessment
    affected_entities: AffectedEntities
    root_cause_analysis: RootCauseAnalysis
    evidence_ids: list[str] = Field(max_length=10)
    financial_resolution: FinancialResolution
    resolution_actions: list[str] = Field(max_length=5)


class Finding(BaseModel):
    """What a domain agent hands off. `facts` is tool-computed and LLM-immutable."""

    model_config = ConfigDict(extra="forbid")

    agent: str
    facts: dict
    observations: list[str]
    domain_confidence: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `py -m pytest tests/test_models.py -v`
Expected: 11 passed

- [ ] **Step 5: Commit**

```bash
git add src/models.py tests/test_models.py
git commit -m "feat: add output schema and Finding contract"
```

---

### Task 3: CSV loader

**Files:**
- Create: `src/domain/loader.py`
- Test: `tests/conftest.py`, `tests/test_loader.py`

**Interfaces:**
- Consumes: nothing
- Produces: `OrderRow`, `ItemRow`, `PaymentRow`, `Dataset`, `load_dataset(data_dir: Path) -> Dataset`, `parse_ts(value: str) -> datetime | None`, `REQUIRED_TABLES: tuple[str, ...]`
  - `Dataset` fields: `orders: dict[str, OrderRow]`, `items: dict[str, list[ItemRow]]`, `payments: dict[str, list[PaymentRow]]`, `seller_ids: frozenset[str]`
  - `OrderRow` fields: `order_id, customer_id, order_status, purchased_at, approved_at, delivered_carrier_at, delivered_customer_at, estimated_delivery_at`
  - `ItemRow` fields: `order_id, order_item_id, product_id, seller_id, shipping_limit_at, price, freight_value`
  - `PaymentRow` fields: `order_id, payment_sequential, payment_type, payment_installments, payment_value`

- [ ] **Step 1: Write the shared fixtures**

Create `tests/conftest.py`:

```python
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"
INPUT_DIR = REPO_ROOT / "input"


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return DATA_DIR


@pytest.fixture(scope="session")
def dataset(data_dir: Path):
    from src.domain.loader import load_dataset

    return load_dataset(data_dir)


@pytest.fixture(scope="session")
def cases() -> list[dict]:
    """All 50 input cases, sorted by case_id."""
    paths = sorted(INPUT_DIR.glob("EC_*.json"))
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


@pytest.fixture(scope="session")
def case_by_id(cases: list[dict]) -> dict[str, dict]:
    return {c["case_id"]: c for c in cases}
```

- [ ] **Step 2: Write the failing test**

Create `tests/test_loader.py`:

```python
from datetime import datetime
from decimal import Decimal

from src.domain.loader import REQUIRED_TABLES, parse_ts


def test_parse_ts_reads_the_canonical_format():
    assert parse_ts("2017-10-02 10:56:33") == datetime(2017, 10, 2, 10, 56, 33)


def test_parse_ts_returns_none_for_empty_and_whitespace():
    assert parse_ts("") is None
    assert parse_ts("   ") is None


def test_required_tables_excludes_the_heavy_unused_ones():
    assert set(REQUIRED_TABLES) == {"orders", "order_items", "order_payments", "sellers"}


def test_dataset_loads_all_orders(dataset):
    assert len(dataset.orders) == 99441


def test_dataset_has_no_duplicate_order_ids(dataset):
    # dict construction would silently drop dupes, so assert the known row count.
    assert len(dataset.orders) == 99441


def test_dataset_loads_sellers(dataset):
    assert len(dataset.seller_ids) == 3095


def test_known_order_parses_correctly(dataset):
    order = dataset.orders["e481f51cbdc54678b7cc49136f2d6af7"]
    assert order.order_status == "delivered"
    assert order.delivered_customer_at == datetime(2017, 10, 10, 21, 25, 13)
    assert order.estimated_delivery_at == datetime(2017, 10, 18, 0, 0, 0)


def test_item_prices_are_decimal(dataset):
    item = dataset.items["00010242fe8c5a6d1ba2dd792cb16214"][0]
    assert item.price == Decimal("58.90")
    assert item.freight_value == Decimal("13.29")
    assert item.order_item_id == 1


def test_payment_values_are_decimal(dataset):
    payment = dataset.payments["b81ef226f3fe1789b1e8b2acac839d17"][0]
    assert payment.payment_value == Decimal("99.33")
    assert payment.payment_sequential == 1


def test_unavailable_case_order_has_no_items(dataset, case_by_id):
    order_id = case_by_id["EC_027"]["customer_request"]["claimed_order_id"]
    assert dataset.items.get(order_id, []) == []
    assert len(dataset.payments[order_id]) == 1


def test_items_and_payments_are_sorted_by_sequence(dataset, case_by_id):
    order_id = case_by_id["EC_030"]["customer_request"]["claimed_order_id"]
    seqs = [p.payment_sequential for p in dataset.payments[order_id]]
    assert seqs == [1, 2, 3]


def test_all_fifty_claimed_orders_exist(dataset, cases):
    missing = [
        c["case_id"] for c in cases
        if c["customer_request"]["claimed_order_id"] not in dataset.orders
    ]
    assert missing == []
```

- [ ] **Step 3: Run test to verify it fails**

Run: `py -m pytest tests/test_loader.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.domain.loader'`

- [ ] **Step 4: Write the implementation**

Create `src/domain/loader.py`:

```python
"""CSV ingestion for the four tables the decision table actually needs.

Deliberately does not load geolocation (1,000,163 rows / 62 MB), customers,
products, order_reviews, or the category translation: none of them appear in
EC_POLICY_V1, and the evidence ID format cannot reference them anyway.
"""

import csv
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from src.domain.money import to_money

REQUIRED_TABLES = ("orders", "order_items", "order_payments", "sellers")

_FILENAMES = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
}

_TS_FORMAT = "%Y-%m-%d %H:%M:%S"


def parse_ts(value: str) -> datetime | None:
    """Parse a CSV timestamp. Blank means unknown, which callers treat as False."""
    text = (value or "").strip()
    if not text:
        return None
    return datetime.strptime(text, _TS_FORMAT)


@dataclass(frozen=True, slots=True)
class OrderRow:
    order_id: str
    customer_id: str
    order_status: str
    purchased_at: datetime | None
    approved_at: datetime | None
    delivered_carrier_at: datetime | None
    delivered_customer_at: datetime | None
    estimated_delivery_at: datetime | None


@dataclass(frozen=True, slots=True)
class ItemRow:
    order_id: str
    order_item_id: int
    product_id: str
    seller_id: str
    shipping_limit_at: datetime | None
    price: Decimal
    freight_value: Decimal


@dataclass(frozen=True, slots=True)
class PaymentRow:
    order_id: str
    payment_sequential: int
    payment_type: str
    payment_installments: int
    payment_value: Decimal


@dataclass(frozen=True, slots=True)
class Dataset:
    orders: dict[str, OrderRow]
    items: dict[str, list[ItemRow]]
    payments: dict[str, list[PaymentRow]]
    seller_ids: frozenset[str]


def _read(data_dir: Path, table: str):
    path = data_dir / _FILENAMES[table]
    with path.open(encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


def load_dataset(data_dir: Path) -> Dataset:
    orders: dict[str, OrderRow] = {}
    for row in _read(data_dir, "orders"):
        orders[row["order_id"]] = OrderRow(
            order_id=row["order_id"],
            customer_id=row["customer_id"],
            order_status=row["order_status"],
            purchased_at=parse_ts(row["order_purchase_timestamp"]),
            approved_at=parse_ts(row["order_approved_at"]),
            delivered_carrier_at=parse_ts(row["order_delivered_carrier_date"]),
            delivered_customer_at=parse_ts(row["order_delivered_customer_date"]),
            estimated_delivery_at=parse_ts(row["order_estimated_delivery_date"]),
        )

    items: dict[str, list[ItemRow]] = {}
    for row in _read(data_dir, "order_items"):
        items.setdefault(row["order_id"], []).append(
            ItemRow(
                order_id=row["order_id"],
                order_item_id=int(row["order_item_id"]),
                product_id=row["product_id"],
                seller_id=row["seller_id"],
                shipping_limit_at=parse_ts(row["shipping_limit_date"]),
                price=to_money(row["price"]),
                freight_value=to_money(row["freight_value"]),
            )
        )
    for rows in items.values():
        rows.sort(key=lambda r: r.order_item_id)

    payments: dict[str, list[PaymentRow]] = {}
    for row in _read(data_dir, "order_payments"):
        payments.setdefault(row["order_id"], []).append(
            PaymentRow(
                order_id=row["order_id"],
                payment_sequential=int(row["payment_sequential"]),
                payment_type=row["payment_type"],
                payment_installments=int(row["payment_installments"]),
                payment_value=to_money(row["payment_value"]),
            )
        )
    for rows in payments.values():
        rows.sort(key=lambda r: r.payment_sequential)

    seller_ids = frozenset(row["seller_id"] for row in _read(data_dir, "sellers"))

    return Dataset(orders=orders, items=items, payments=payments, seller_ids=seller_ids)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `py -m pytest tests/test_loader.py -v`
Expected: 12 passed

- [ ] **Step 6: Commit**

```bash
git add src/domain/loader.py tests/conftest.py tests/test_loader.py
git commit -m "feat: add CSV loader for the four required tables"
```

---

### Task 4: DataScope access control

**Files:**
- Create: `src/domain/scope.py`
- Test: `tests/test_scope.py`

**Interfaces:**
- Consumes: `Dataset`, `OrderRow`, `ItemRow`, `PaymentRow` from Task 3
- Produces: `ScopeViolationError`, `DataScope`, `AGENT_SCOPES: dict[str, frozenset[str]]`
  - `DataScope(dataset, allowed)` with methods `get_order(order_id) -> OrderRow | None`, `get_items(order_id) -> list[ItemRow]`, `get_payments(order_id) -> list[PaymentRow]`, `seller_exists(seller_id) -> bool`, and property `allowed -> frozenset[str]`

This is the mechanism that makes handoff architecturally required rather than decorative. The Policy Agent's scope is empty, so it cannot query anything.

- [ ] **Step 1: Write the failing test**

Create `tests/test_scope.py`:

```python
import pytest

from src.domain.scope import AGENT_SCOPES, DataScope, ScopeViolationError


def test_policy_agent_has_an_empty_scope():
    assert AGENT_SCOPES["policy"] == frozenset()


def test_scope_table_matches_the_design():
    assert AGENT_SCOPES["order_seller"] == frozenset({"orders", "order_items", "sellers"})
    assert AGENT_SCOPES["payment"] == frozenset({"order_payments", "order_items"})
    assert AGENT_SCOPES["delivery"] == frozenset({"orders"})
    assert AGENT_SCOPES["verifier"] == frozenset(
        {"orders", "order_items", "order_payments", "sellers"}
    )


def test_policy_scope_raises_on_every_accessor(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["policy"])
    with pytest.raises(ScopeViolationError):
        scope.get_order("e481f51cbdc54678b7cc49136f2d6af7")
    with pytest.raises(ScopeViolationError):
        scope.get_items("e481f51cbdc54678b7cc49136f2d6af7")
    with pytest.raises(ScopeViolationError):
        scope.get_payments("e481f51cbdc54678b7cc49136f2d6af7")
    with pytest.raises(ScopeViolationError):
        scope.seller_exists("anything")


def test_delivery_scope_reads_orders_but_not_payments(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["delivery"])
    assert scope.get_order("e481f51cbdc54678b7cc49136f2d6af7").order_status == "delivered"
    with pytest.raises(ScopeViolationError):
        scope.get_payments("e481f51cbdc54678b7cc49136f2d6af7")


def test_payment_scope_reads_payments_but_not_orders(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["payment"])
    assert len(scope.get_payments("b81ef226f3fe1789b1e8b2acac839d17")) == 1
    with pytest.raises(ScopeViolationError):
        scope.get_order("e481f51cbdc54678b7cc49136f2d6af7")


def test_order_seller_scope_reads_sellers(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["order_seller"])
    item = scope.get_items("00010242fe8c5a6d1ba2dd792cb16214")[0]
    assert scope.seller_exists(item.seller_id) is True
    assert scope.seller_exists("not_a_real_seller") is False


def test_violation_message_names_the_agent_scope_and_table(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["delivery"])
    with pytest.raises(ScopeViolationError, match="order_payments"):
        scope.get_payments("e481f51cbdc54678b7cc49136f2d6af7")


def test_missing_order_returns_none_rather_than_raising(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["delivery"])
    assert scope.get_order("does_not_exist") is None


def test_missing_items_return_empty_list(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["order_seller"])
    assert scope.get_items("does_not_exist") == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -m pytest tests/test_scope.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.domain.scope'`

- [ ] **Step 3: Write the implementation**

Create `src/domain/scope.py`:

```python
"""Per-agent data access control.

Agent boundaries in this system are defined by which tables an agent may
read, not by whether it calls an LLM. The Policy Agent's scope is empty on
purpose: it cannot reach the data, so it must rely on handed-off Findings.
"""

from src.domain.loader import Dataset, ItemRow, OrderRow, PaymentRow

AGENT_SCOPES: dict[str, frozenset[str]] = {
    "intake": frozenset(),
    "coordinator": frozenset(),
    "order_seller": frozenset({"orders", "order_items", "sellers"}),
    "payment": frozenset({"order_payments", "order_items"}),
    "delivery": frozenset({"orders"}),
    "policy": frozenset(),
    "verifier": frozenset({"orders", "order_items", "order_payments", "sellers"}),
}


class ScopeViolationError(RuntimeError):
    """Raised when an agent reaches for a table outside its granted scope."""


class DataScope:
    """A read-only view of the Dataset limited to the granted tables."""

    def __init__(self, dataset: Dataset, allowed: frozenset[str]) -> None:
        self._dataset = dataset
        self._allowed = allowed

    @property
    def allowed(self) -> frozenset[str]:
        return self._allowed

    def _check(self, table: str) -> None:
        if table not in self._allowed:
            granted = ", ".join(sorted(self._allowed)) or "<none>"
            raise ScopeViolationError(
                f"access to '{table}' denied; scope grants: {granted}"
            )

    def get_order(self, order_id: str) -> OrderRow | None:
        self._check("orders")
        return self._dataset.orders.get(order_id)

    def get_items(self, order_id: str) -> list[ItemRow]:
        self._check("order_items")
        return self._dataset.items.get(order_id, [])

    def get_payments(self, order_id: str) -> list[PaymentRow]:
        self._check("order_payments")
        return self._dataset.payments.get(order_id, [])

    def seller_exists(self, seller_id: str) -> bool:
        self._check("sellers")
        return seller_id in self._dataset.seller_ids
```

- [ ] **Step 4: Run test to verify it passes**

Run: `py -m pytest tests/test_scope.py -v`
Expected: 9 passed

- [ ] **Step 5: Commit**

```bash
git add src/domain/scope.py tests/test_scope.py
git commit -m "feat: enforce per-agent data scope"
```

---

### Task 5: Rule engine (decision table)

**Files:**
- Create: `src/domain/rules.py`
- Test: `tests/test_rules.py`

**Interfaces:**
- Consumes: `to_money`, `money_sum`, `ZERO`, `SPLIT_TOLERANCE` from Task 1
- Produces: `CaseFacts`, `RuleOutcome`, `apply_policy(facts: CaseFacts) -> RuleOutcome`, `is_late(delivered_customer_at, estimated_delivery_at) -> bool`
  - `CaseFacts` fields: `order_id: str`, `order_status: str`, `delivered_carrier_at: datetime | None`, `delivered_customer_at: datetime | None`, `estimated_delivery_at: datetime | None`, `late_delivery: bool`, `seller_handoff_late: bool`, `violating_seller_id: str | None`, `item_total: Decimal`, `freight_total: Decimal`, `payment_total: Decimal`, `item_count: int`, `payment_count: int`, `payment_reconciled: bool`, `seller_ids: list[str]`, `item_keys: list[str]`, `payment_keys: list[str]`
  - `RuleOutcome` fields: `primary_issue: str`, `case_status: str`, `root_causes: list[str]`, `responsible_parties: list[tuple[str, str]]`, `refund: Decimal`, `actions: list[str]`

**Critical:** the branch order below is load-bearing. `valid_split_payment` must be tested *after* both late branches (all 9 split cases have status `delivered`), and `canceled_order_paid` must be tested *before* the late branches (that is exactly what `EC_008` exercises). This module imports nothing from `src/llm/` or `src/agents/`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_rules.py`:

```python
from datetime import datetime
from decimal import Decimal

import pytest

from src.domain.money import ZERO, to_money
from src.domain.rules import CaseFacts, apply_policy, is_late

T0 = datetime(2018, 1, 1, 0, 0, 0)
T1 = datetime(2018, 1, 10, 0, 0, 0)


def facts(**overrides) -> CaseFacts:
    base = dict(
        order_id="o1",
        order_status="delivered",
        delivered_carrier_at=T0,
        delivered_customer_at=T0,
        estimated_delivery_at=T1,
        late_delivery=False,
        seller_handoff_late=False,
        violating_seller_id=None,
        item_total=to_money("100.00"),
        freight_total=to_money("10.00"),
        payment_total=to_money("110.00"),
        item_count=1,
        payment_count=1,
        payment_reconciled=True,
        seller_ids=["s1"],
        item_keys=["o1:1"],
        payment_keys=["o1:1"],
    )
    base.update(overrides)
    return CaseFacts(**base)


def test_is_late_requires_both_timestamps():
    assert is_late(T1, T0) is True
    assert is_late(T0, T1) is False
    assert is_late(None, T1) is False
    assert is_late(T1, None) is False
    assert is_late(None, None) is False


def test_equal_timestamps_are_not_late():
    assert is_late(T0, T0) is False


def test_canceled_with_payment_refunds_everything():
    outcome = apply_policy(facts(order_status="canceled", payment_total=to_money("109.34")))
    assert outcome.primary_issue == "canceled_order_paid"
    assert outcome.case_status == "action_required"
    assert outcome.root_causes == ["ORDER_CANCELED_AFTER_PAYMENT"]
    assert outcome.responsible_parties == [("platform", "OLIST_PLATFORM")]
    assert outcome.refund == to_money("109.34")
    assert outcome.actions == ["issue_full_refund"]


def test_unavailable_with_payment_refunds_everything():
    outcome = apply_policy(
        facts(order_status="unavailable", item_count=0, item_total=ZERO,
              freight_total=ZERO, payment_total=to_money("74.70"),
              seller_ids=[], item_keys=[], payment_reconciled=False)
    )
    assert outcome.primary_issue == "unavailable_order_paid"
    assert outcome.root_causes == ["ORDER_UNAVAILABLE_AFTER_PAYMENT"]
    assert outcome.refund == to_money("74.70")
    assert outcome.actions == ["issue_full_refund"]


def test_canceled_beats_late_seller_the_ec008_boundary():
    """EC_008: canceled, carrier already had it, and the seller was past its limit."""
    outcome = apply_policy(
        facts(order_status="canceled", late_delivery=False, seller_handoff_late=True,
              violating_seller_id="s1", delivered_customer_at=None,
              payment_total=to_money("250.57"))
    )
    assert outcome.primary_issue == "canceled_order_paid"


def test_late_with_seller_handoff_refunds_freight():
    outcome = apply_policy(
        facts(late_delivery=True, seller_handoff_late=True, violating_seller_id="s1")
    )
    assert outcome.primary_issue == "late_delivery_seller"
    assert outcome.case_status == "action_required"
    assert outcome.root_causes == ["SELLER_HANDOFF_AFTER_LIMIT", "CARRIER_DELIVERED_AFTER_ESTIMATE"]
    assert outcome.responsible_parties == [("seller", "s1")]
    assert outcome.refund == to_money("10.00")
    assert outcome.actions == ["refund_freight"]


def test_late_without_seller_handoff_blames_logistics():
    outcome = apply_policy(facts(late_delivery=True, seller_handoff_late=False))
    assert outcome.primary_issue == "late_delivery_logistics"
    assert outcome.root_causes == ["CARRIER_DELIVERED_AFTER_ESTIMATE"]
    assert outcome.responsible_parties == [("logistics_provider", "LOGISTICS_PROVIDER")]
    assert outcome.refund == to_money("10.00")
    assert outcome.actions == ["refund_freight"]


def test_late_seller_falls_back_to_logistics_without_a_named_seller():
    outcome = apply_policy(
        facts(late_delivery=True, seller_handoff_late=True, violating_seller_id=None)
    )
    assert outcome.primary_issue == "late_delivery_logistics"


def test_split_payment_reconciled_needs_no_action():
    outcome = apply_policy(
        facts(payment_count=2, payment_reconciled=True, payment_total=to_money("110.00"))
    )
    assert outcome.primary_issue == "valid_split_payment"
    assert outcome.case_status == "no_action"
    assert outcome.root_causes == ["MULTIPLE_PAYMENTS_RECONCILED"]
    assert outcome.responsible_parties == []
    assert outcome.refund == ZERO
    assert outcome.actions == ["explain_valid_split_payment"]


def test_late_delivery_outranks_split_payment():
    """All nine real split cases are `delivered`; ordering here is load-bearing."""
    outcome = apply_policy(
        facts(late_delivery=True, seller_handoff_late=False, payment_count=2,
              payment_reconciled=True)
    )
    assert outcome.primary_issue == "late_delivery_logistics"


def test_on_time_delivery_rejects_the_claim():
    outcome = apply_policy(facts(late_delivery=False))
    assert outcome.primary_issue == "unsupported_late_claim"
    assert outcome.case_status == "no_action"
    assert outcome.root_causes == ["DELIVERY_WITHIN_ESTIMATE"]
    assert outcome.responsible_parties == []
    assert outcome.refund == ZERO
    assert outcome.actions == ["reject_late_refund"]


def test_canceled_without_payment_is_not_a_refund_case():
    outcome = apply_policy(facts(order_status="canceled", payment_total=ZERO))
    assert outcome.primary_issue == "unsupported_late_claim"


def test_split_payment_needs_at_least_two_rows():
    outcome = apply_policy(facts(payment_count=1, payment_reconciled=True))
    assert outcome.primary_issue == "unsupported_late_claim"


def test_unreconciled_split_payment_is_not_valid_split():
    outcome = apply_policy(facts(payment_count=2, payment_reconciled=False))
    assert outcome.primary_issue == "unsupported_late_claim"


def test_ranked_causes_never_exceed_three():
    for status in ("canceled", "unavailable", "delivered"):
        outcome = apply_policy(
            facts(order_status=status, late_delivery=True, seller_handoff_late=True,
                  violating_seller_id="s1", payment_total=to_money("1.00"))
        )
        assert len(outcome.root_causes) <= 3
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -m pytest tests/test_rules.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.domain.rules'`

- [ ] **Step 3: Write the implementation**

Create `src/domain/rules.py`:

```python
"""EC_POLICY_V1 as a pure decision table.

Imports nothing from src/llm or src/agents so it stays independently
testable and can serve as the fallback whenever an LLM path fails.

Branch order is load-bearing:
  - `canceled` is checked before the late branches (see EC_008: canceled,
    carrier already took it, seller past its shipping limit).
  - `valid_split_payment` is checked after both late branches, because all
    nine real split-payment cases carry status `delivered`.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from src.domain.money import ZERO


def is_late(delivered_customer_at: datetime | None,
            estimated_delivery_at: datetime | None) -> bool:
    """True only when both timestamps exist and delivery landed after the estimate."""
    if delivered_customer_at is None or estimated_delivery_at is None:
        return False
    return delivered_customer_at > estimated_delivery_at


@dataclass(frozen=True, slots=True)
class CaseFacts:
    """Deterministic facts merged from the three domain agents' findings."""

    order_id: str
    order_status: str
    delivered_carrier_at: datetime | None
    delivered_customer_at: datetime | None
    estimated_delivery_at: datetime | None
    late_delivery: bool
    seller_handoff_late: bool
    violating_seller_id: str | None
    item_total: Decimal
    freight_total: Decimal
    payment_total: Decimal
    item_count: int
    payment_count: int
    payment_reconciled: bool
    seller_ids: list[str]
    item_keys: list[str]
    payment_keys: list[str]


@dataclass(frozen=True, slots=True)
class RuleOutcome:
    primary_issue: str
    case_status: str
    root_causes: list[str]
    responsible_parties: list[tuple[str, str]]
    refund: Decimal
    actions: list[str]


def apply_policy(facts: CaseFacts) -> RuleOutcome:
    if facts.order_status == "canceled" and facts.payment_total > ZERO:
        return RuleOutcome(
            primary_issue="canceled_order_paid",
            case_status="action_required",
            root_causes=["ORDER_CANCELED_AFTER_PAYMENT"],
            responsible_parties=[("platform", "OLIST_PLATFORM")],
            refund=facts.payment_total,
            actions=["issue_full_refund"],
        )

    if facts.order_status == "unavailable" and facts.payment_total > ZERO:
        return RuleOutcome(
            primary_issue="unavailable_order_paid",
            case_status="action_required",
            root_causes=["ORDER_UNAVAILABLE_AFTER_PAYMENT"],
            responsible_parties=[("platform", "OLIST_PLATFORM")],
            refund=facts.payment_total,
            actions=["issue_full_refund"],
        )

    if facts.late_delivery and facts.seller_handoff_late and facts.violating_seller_id:
        return RuleOutcome(
            primary_issue="late_delivery_seller",
            case_status="action_required",
            root_causes=["SELLER_HANDOFF_AFTER_LIMIT", "CARRIER_DELIVERED_AFTER_ESTIMATE"],
            responsible_parties=[("seller", facts.violating_seller_id)],
            refund=facts.freight_total,
            actions=["refund_freight"],
        )

    if facts.late_delivery:
        return RuleOutcome(
            primary_issue="late_delivery_logistics",
            case_status="action_required",
            root_causes=["CARRIER_DELIVERED_AFTER_ESTIMATE"],
            responsible_parties=[("logistics_provider", "LOGISTICS_PROVIDER")],
            refund=facts.freight_total,
            actions=["refund_freight"],
        )

    if facts.payment_count >= 2 and facts.payment_reconciled:
        return RuleOutcome(
            primary_issue="valid_split_payment",
            case_status="no_action",
            root_causes=["MULTIPLE_PAYMENTS_RECONCILED"],
            responsible_parties=[],
            refund=ZERO,
            actions=["explain_valid_split_payment"],
        )

    return RuleOutcome(
        primary_issue="unsupported_late_claim",
        case_status="no_action",
        root_causes=["DELIVERY_WITHIN_ESTIMATE"],
        responsible_parties=[],
        refund=ZERO,
        actions=["reject_late_refund"],
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `py -m pytest tests/test_rules.py -v`
Expected: 15 passed

- [ ] **Step 5: Commit**

```bash
git add src/domain/rules.py tests/test_rules.py
git commit -m "feat: add EC_POLICY_V1 decision table"
```

---

### Task 6: Evidence IDs and entity caps

**Files:**
- Create: `src/domain/evidence.py`
- Test: `tests/test_evidence.py`

**Interfaces:**
- Consumes: `CaseFacts` from Task 5
- Produces: `build_evidence_ids(facts: CaseFacts, root_causes: list[str], limit: int = 10) -> list[str]`, `cap(values: list[str], limit: int = 5) -> list[str]`, `EVIDENCE_PATTERN: re.Pattern`

Evidence IDs are assembled from keys the loader already produced, never from hand-spliced strings, so an ID that does not resolve cannot be constructed.

- [ ] **Step 1: Write the failing test**

Create `tests/test_evidence.py`:

```python
from decimal import Decimal

from src.domain.evidence import EVIDENCE_PATTERN, build_evidence_ids, cap
from src.domain.money import ZERO, to_money
from src.domain.rules import CaseFacts

from tests.test_rules import facts as make_facts


def test_cap_truncates_to_five():
    assert cap([str(i) for i in range(9)]) == ["0", "1", "2", "3", "4"]


def test_cap_preserves_short_lists():
    assert cap(["a", "b"]) == ["a", "b"]


def test_order_and_policy_ids_come_first():
    ids = build_evidence_ids(make_facts(), ["DELIVERY_WITHIN_ESTIMATE"])
    assert ids[0] == "order:o1"
    assert ids[1] == "policy:DELIVERY_WITHIN_ESTIMATE"


def test_full_evidence_ordering():
    ids = build_evidence_ids(make_facts(), ["SELLER_HANDOFF_AFTER_LIMIT"])
    assert ids == [
        "order:o1",
        "policy:SELLER_HANDOFF_AFTER_LIMIT",
        "payment:o1:1",
        "item:o1:1",
        "seller:s1",
    ]


def test_item_and_seller_ids_are_absent_when_there_are_no_items():
    ids = build_evidence_ids(
        make_facts(item_count=0, item_keys=[], seller_ids=[], item_total=ZERO, freight_total=ZERO),
        ["ORDER_UNAVAILABLE_AFTER_PAYMENT"],
    )
    assert ids == ["order:o1", "policy:ORDER_UNAVAILABLE_AFTER_PAYMENT", "payment:o1:1"]


def test_secondary_causes_appear_after_entities():
    ids = build_evidence_ids(
        make_facts(), ["SELLER_HANDOFF_AFTER_LIMIT", "CARRIER_DELIVERED_AFTER_ESTIMATE"]
    )
    assert ids[-1] == "policy:CARRIER_DELIVERED_AFTER_ESTIMATE"


def test_evidence_never_exceeds_ten():
    ids = build_evidence_ids(
        make_facts(
            item_keys=[f"o1:{i}" for i in range(1, 8)],
            payment_keys=[f"o1:{i}" for i in range(1, 8)],
            seller_ids=[f"s{i}" for i in range(1, 8)],
        ),
        ["SELLER_HANDOFF_AFTER_LIMIT", "CARRIER_DELIVERED_AFTER_ESTIMATE"],
    )
    assert len(ids) == 10
    assert ids[0] == "order:o1"
    assert ids[1] == "policy:SELLER_HANDOFF_AFTER_LIMIT"


def test_duplicate_sellers_are_collapsed():
    ids = build_evidence_ids(make_facts(seller_ids=["s1", "s1", "s2"]), ["DELIVERY_WITHIN_ESTIMATE"])
    assert ids.count("seller:s1") == 1
    assert "seller:s2" in ids


def test_every_generated_id_matches_the_allowed_pattern():
    ids = build_evidence_ids(make_facts(), ["SELLER_HANDOFF_AFTER_LIMIT"])
    for evidence_id in ids:
        assert EVIDENCE_PATTERN.match(evidence_id), evidence_id


def test_pattern_rejects_malformed_ids():
    assert EVIDENCE_PATTERN.match("item:abc") is None
    assert EVIDENCE_PATTERN.match("refund:abc:1") is None
    assert EVIDENCE_PATTERN.match("order:") is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -m pytest tests/test_evidence.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.domain.evidence'`

- [ ] **Step 3: Write the implementation**

Create `src/domain/evidence.py`:

```python
"""Evidence ID construction.

IDs are assembled from keys the loader already derived from real rows, never
from hand-spliced strings, so an unresolvable ID cannot be produced here.

Priority when trimming to the cap: order and the rank-1 policy code are kept
unconditionally, then payments, items, sellers, then any remaining policy codes.
"""

import re

from src.domain.rules import CaseFacts

EVIDENCE_PATTERN = re.compile(
    r"^(?:order:[^:]+"
    r"|item:[^:]+:\d+"
    r"|payment:[^:]+:\d+"
    r"|seller:[^:]+"
    r"|policy:[A-Z_]+)$"
)

ENTITY_CAP = 5
EVIDENCE_CAP = 10


def cap(values: list[str], limit: int = ENTITY_CAP) -> list[str]:
    """Truncate an entity list to its schema cap, preserving order."""
    return values[:limit]


def build_evidence_ids(
    facts: CaseFacts, root_causes: list[str], limit: int = EVIDENCE_CAP
) -> list[str]:
    ordered: list[str] = [f"order:{facts.order_id}"]
    if root_causes:
        ordered.append(f"policy:{root_causes[0]}")

    ordered.extend(f"payment:{key}" for key in facts.payment_keys)
    ordered.extend(f"item:{key}" for key in facts.item_keys)

    seen_sellers: set[str] = set()
    for seller_id in facts.seller_ids:
        if seller_id not in seen_sellers:
            seen_sellers.add(seller_id)
            ordered.append(f"seller:{seller_id}")

    ordered.extend(f"policy:{code}" for code in root_causes[1:])

    deduped: list[str] = []
    seen: set[str] = set()
    for evidence_id in ordered:
        if evidence_id not in seen:
            seen.add(evidence_id)
            deduped.append(evidence_id)

    return deduped[:limit]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `py -m pytest tests/test_evidence.py -v`
Expected: 10 passed

- [ ] **Step 5: Commit**

```bash
git add src/domain/evidence.py tests/test_evidence.py
git commit -m "feat: add evidence ID construction and entity caps"
```

---

### Task 7: A2A envelope, trace, and registry

**Files:**
- Create: `pytest.ini`, `src/a2a/__init__.py`, `src/a2a/message.py`, `src/a2a/card.py`, `src/a2a/trace.py`, `src/a2a/registry.py`
- Test: `tests/test_a2a.py`

**Interfaces:**
- Consumes: nothing
- Produces:
  - `Message` (fields `msg_id, task_id, from_agent, to_agent, role, payload, created_at`) and `new_message(task_id, from_agent, to_agent, role, payload) -> Message`
  - `AgentCard` (fields `name, description, data_scope, inputs, outputs, uses_llm, model`)
  - `TraceWriter(path)` with `.write(message)` and `.close()`
  - `Agent` protocol: attribute `card: AgentCard`, coroutine `handle(message: Message) -> dict`
  - `AgentRegistry(trace)` with `.register(agent)`, `.get(name) -> Agent`, `.cards() -> list[AgentCard]`, and coroutine `.dispatch(message: Message) -> Message`

`AgentRegistry.dispatch` is the only path agents use to reach each other. No agent may call another agent's method directly.

- [ ] **Step 1: Create the pytest config enabling async tests**

Create `pytest.ini`:

```ini
[pytest]
asyncio_mode = auto
testpaths = tests
```

- [ ] **Step 2: Create the package marker**

Create `src/a2a/__init__.py` as an empty file.

- [ ] **Step 3: Write the failing test**

Create `tests/test_a2a.py`:

```python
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
```

- [ ] **Step 4: Run test to verify it fails**

Run: `py -m pytest tests/test_a2a.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.a2a.card'`

- [ ] **Step 5: Write the message envelope**

Create `src/a2a/message.py`:

```python
"""The A2A message envelope every handoff travels in."""

import uuid
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict

Role = Literal["request", "response", "error"]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    msg_id: str
    task_id: str
    from_agent: str
    to_agent: str
    role: Role
    payload: dict
    created_at: str


def new_message(task_id: str, from_agent: str, to_agent: str, role: Role,
                payload: dict) -> Message:
    return Message(
        msg_id=uuid.uuid4().hex,
        task_id=task_id,
        from_agent=from_agent,
        to_agent=to_agent,
        role=role,
        payload=payload,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
```

- [ ] **Step 6: Write the agent card**

Create `src/a2a/card.py`:

```python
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
```

- [ ] **Step 7: Write the trace writer**

Create `src/a2a/trace.py`:

```python
"""JSONL trace of every A2A message.

Truncates on open: the deliverable is the most recent run only, never an
accumulation across runs.
"""

from pathlib import Path

from src.a2a.message import Message


class TraceWriter:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self._path.open("w", encoding="utf-8", newline="\n")

    def write(self, message: Message) -> None:
        self._handle.write(message.model_dump_json() + "\n")
        self._handle.flush()

    def close(self) -> None:
        if not self._handle.closed:
            self._handle.close()
```

- [ ] **Step 8: Write the registry**

Create `src/a2a/registry.py`:

```python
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
```

- [ ] **Step 9: Run test to verify it passes**

Run: `py -m pytest tests/test_a2a.py -v`
Expected: 11 passed

- [ ] **Step 10: Commit**

```bash
git add pytest.ini src/a2a tests/test_a2a.py
git commit -m "feat: add A2A envelope, trace writer, and agent registry"
```

---

### Task 8: LLM client and structured-output schemas

**Files:**
- Create: `src/llm/__init__.py`, `src/llm/schemas.py`, `src/llm/client.py`, `.env.example`
- Test: `tests/test_llm_client.py`

**Interfaces:**
- Consumes: nothing
- Produces:
  - `DEFAULT_MODEL = "gpt-4o-mini"`, `MODEL_PARAMETER_SIZE`, `MODEL_PARAMETER_SIZE_NOTE`
  - `LLMClient(model=DEFAULT_MODEL, client=None, max_retries=3, base_delay=0.5)` with coroutine `complete_json(system: str, user: str, schema: type[BaseModel]) -> BaseModel | None`
  - `IntakeResult`, `DomainAssessment`, `PolicyDecision` response models

`complete_json` returns `None` rather than raising once retries are exhausted — every caller has a deterministic fallback, so a dead LLM must never abort a case.

The model name lives here, in source, because the grading rules require it in code and forbid putting it in `.env`.

- [ ] **Step 1: Create the package marker and env example**

Create `src/llm/__init__.py` as an empty file.

Create `.env.example`:

```text
# Copy to .env and fill in. .env is gitignored and must never be committed.
# The model name is NOT configured here - it lives in src/llm/client.py.
OPENAI_API_KEY=sk-your-key-here
```

- [ ] **Step 2: Write the failing test**

Create `tests/test_llm_client.py`:

```python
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
```

- [ ] **Step 3: Run test to verify it fails**

Run: `py -m pytest tests/test_llm_client.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.llm.client'`

- [ ] **Step 4: Write the response schemas**

Create `src/llm/schemas.py`:

```python
"""Structured-output response models.

Each keeps the LLM inside a narrow, non-numeric lane: claim interpretation,
qualitative observations, and a confidence score. No schema here has a field
in which a monetary amount could be returned.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.models import CauseCode, PrimaryIssue


class IntakeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_type: Literal[
        "late_delivery", "order_not_completed", "duplicate_payment_concern", "other"
    ]
    customer_expectation: str
    summary: str


class DomainAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observations: list[str]
    domain_confidence: float = Field(ge=0.0, le=1.0)
    anomaly_detected: bool


class PolicyDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_issue: PrimaryIssue
    ranked_causes: list[CauseCode]
    reasoning: str
```

- [ ] **Step 5: Write the client**

Create `src/llm/client.py`:

```python
"""Async OpenAI client with retry and a deterministic failure mode.

`complete_json` returns None once retries are exhausted instead of raising.
Every caller has a rule-engine fallback, so a dead LLM degrades the run's
confidence rather than aborting a case.

The model name is declared here, in source, as the grading rules require;
only the API key belongs in .env.
"""

import asyncio
import os

from openai import AsyncOpenAI
from pydantic import BaseModel

DEFAULT_MODEL = "gpt-4o-mini"

MODEL_PARAMETER_SIZE = "not disclosed by provider (community estimate ~8B)"
MODEL_PARAMETER_SIZE_NOTE = (
    "OpenAI has not disclosed a parameter count for gpt-4o-mini. The figure "
    "recorded here is a community estimate, not an official specification."
)


class LLMClient:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        client: object | None = None,
        max_retries: int = 3,
        base_delay: float = 0.5,
    ) -> None:
        self.model = model
        self._client = client or AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
        self._max_retries = max_retries
        self._base_delay = base_delay

    async def complete_json(
        self, system: str, user: str, schema: type[BaseModel]
    ) -> BaseModel | None:
        for attempt in range(self._max_retries):
            try:
                completion = await self._client.chat.completions.parse(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    response_format=schema,
                    temperature=0,
                )
                parsed = completion.choices[0].message.parsed
                if parsed is not None:
                    return parsed
            except Exception:  # noqa: BLE001 - any provider failure is retryable here
                pass
            if attempt < self._max_retries - 1 and self._base_delay:
                await asyncio.sleep(self._base_delay * (2**attempt))
        return None
```

- [ ] **Step 6: Run test to verify it passes**

Run: `py -m pytest tests/test_llm_client.py -v`
Expected: 10 passed

- [ ] **Step 7: Commit**

```bash
git add src/llm .env.example tests/test_llm_client.py
git commit -m "feat: add LLM client with structured outputs and retry"
```

---

### Task 9: Fact builders and the golden distribution

**Files:**
- Create: `src/domain/facts.py`
- Test: `tests/test_facts.py`

**Interfaces:**
- Consumes: `DataScope`, `AGENT_SCOPES` (Task 4); `CaseFacts`, `is_late` (Task 5); `money_sum`, `to_money`, `ZERO`, `SPLIT_TOLERANCE` (Task 1)
- Produces:
  - `order_seller_facts(scope: DataScope, order_id: str) -> dict`
  - `payment_facts(scope: DataScope, order_id: str) -> dict`
  - `delivery_facts(scope: DataScope, order_id: str) -> dict`
  - `merge_facts(order_id: str, parts: dict[str, dict]) -> CaseFacts` where `parts` is keyed `"order_seller"`, `"payment"`, `"delivery"`
  - `full_facts(scope: DataScope, order_id: str) -> CaseFacts`

Each builder touches only the tables its owning agent is granted, so passing a narrow `DataScope` is what proves the boundary holds. `full_facts` exists for the Verifier, which holds the full scope and rebuilds everything independently.

Dict values are JSON-safe (`Decimal` as string, `datetime` as ISO or `None`) because they travel inside `Finding.facts` through the A2A envelope.

- [ ] **Step 1: Write the failing test**

Create `tests/test_facts.py`:

```python
import collections
from decimal import Decimal

import pytest

from src.domain.facts import (
    delivery_facts,
    full_facts,
    merge_facts,
    order_seller_facts,
    payment_facts,
)
from src.domain.money import ZERO
from src.domain.rules import apply_policy
from src.domain.scope import AGENT_SCOPES, DataScope, ScopeViolationError

GOLDEN = {
    "unsupported_late_claim": 9,
    "valid_split_payment": 9,
    "late_delivery_seller": 8,
    "canceled_order_paid": 8,
    "unavailable_order_paid": 8,
    "late_delivery_logistics": 8,
}


@pytest.fixture
def scopes(dataset):
    return {name: DataScope(dataset, AGENT_SCOPES[name]) for name in AGENT_SCOPES}


def order_id_of(case_by_id, case_id):
    return case_by_id[case_id]["customer_request"]["claimed_order_id"]


def test_order_seller_facts_on_a_late_seller_case(scopes, case_by_id):
    facts = order_seller_facts(scopes["order_seller"], order_id_of(case_by_id, "EC_001"))
    assert facts["order_status"] == "delivered"
    assert facts["item_total"] == "119.90"
    assert facts["freight_total"] == "12.04"
    assert facts["item_count"] == 1
    assert facts["seller_handoff_late"] is True
    assert facts["violating_seller_id"] is not None
    assert facts["unknown_sellers"] == []


def test_order_seller_facts_on_an_order_without_items(scopes, case_by_id):
    facts = order_seller_facts(scopes["order_seller"], order_id_of(case_by_id, "EC_027"))
    assert facts["order_status"] == "unavailable"
    assert facts["item_total"] == "0.00"
    assert facts["freight_total"] == "0.00"
    assert facts["item_count"] == 0
    assert facts["seller_ids"] == []
    assert facts["item_keys"] == []
    assert facts["seller_handoff_late"] is False
    assert facts["violating_seller_id"] is None


def test_payment_facts_reconcile_a_split_payment(scopes, case_by_id):
    facts = payment_facts(scopes["payment"], order_id_of(case_by_id, "EC_004"))
    assert facts["payment_count"] == 2
    assert facts["payment_reconciled"] is True
    assert facts["payment_total"] == "211.96"
    assert facts["payment_keys"] == [
        f"{order_id_of(case_by_id, 'EC_004')}:1",
        f"{order_id_of(case_by_id, 'EC_004')}:2",
    ]


def test_payment_facts_on_a_three_row_split(scopes, case_by_id):
    facts = payment_facts(scopes["payment"], order_id_of(case_by_id, "EC_030"))
    assert facts["payment_count"] == 3
    assert facts["payment_reconciled"] is True


def test_payment_facts_do_not_reconcile_without_items(scopes, case_by_id):
    facts = payment_facts(scopes["payment"], order_id_of(case_by_id, "EC_027"))
    assert facts["payment_total"] == "74.70"
    assert facts["payment_reconciled"] is False


def test_delivery_facts_detect_lateness(scopes, case_by_id):
    facts = delivery_facts(scopes["delivery"], order_id_of(case_by_id, "EC_009"))
    assert facts["late_delivery"] is True
    assert facts["delivered_customer_at"] is not None


def test_delivery_facts_on_an_on_time_order(scopes, case_by_id):
    facts = delivery_facts(scopes["delivery"], order_id_of(case_by_id, "EC_002"))
    assert facts["late_delivery"] is False


def test_delivery_facts_handle_a_missing_delivery_timestamp(scopes, case_by_id):
    facts = delivery_facts(scopes["delivery"], order_id_of(case_by_id, "EC_003"))
    assert facts["delivered_customer_at"] is None
    assert facts["late_delivery"] is False


def test_builders_respect_their_scope(scopes, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    with pytest.raises(ScopeViolationError):
        order_seller_facts(scopes["delivery"], order_id)
    with pytest.raises(ScopeViolationError):
        payment_facts(scopes["delivery"], order_id)
    with pytest.raises(ScopeViolationError):
        delivery_facts(scopes["payment"], order_id)


def test_policy_scope_cannot_build_any_facts(scopes, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    with pytest.raises(ScopeViolationError):
        full_facts(scopes["policy"], order_id)


def test_merge_facts_reassembles_a_case(scopes, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    merged = merge_facts(
        order_id,
        {
            "order_seller": order_seller_facts(scopes["order_seller"], order_id),
            "payment": payment_facts(scopes["payment"], order_id),
            "delivery": delivery_facts(scopes["delivery"], order_id),
        },
    )
    assert merged.order_id == order_id
    assert merged.order_status == "delivered"
    assert merged.item_total == Decimal("119.90")
    assert merged.payment_total == Decimal("131.94")
    assert merged.late_delivery is True
    assert merged.seller_handoff_late is True


def test_merge_matches_full_facts(scopes, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    merged = merge_facts(
        order_id,
        {
            "order_seller": order_seller_facts(scopes["order_seller"], order_id),
            "payment": payment_facts(scopes["payment"], order_id),
            "delivery": delivery_facts(scopes["delivery"], order_id),
        },
    )
    assert merged == full_facts(scopes["verifier"], order_id)


def test_ec008_is_canceled_despite_a_late_seller_handoff(scopes, case_by_id):
    facts = full_facts(scopes["verifier"], order_id_of(case_by_id, "EC_008"))
    assert facts.order_status == "canceled"
    assert facts.seller_handoff_late is True
    assert facts.delivered_customer_at is None
    assert facts.late_delivery is False
    assert apply_policy(facts).primary_issue == "canceled_order_paid"


def test_golden_distribution_across_all_fifty_cases(scopes, cases):
    counts = collections.Counter()
    for case in cases:
        facts = full_facts(scopes["verifier"], case["customer_request"]["claimed_order_id"])
        counts[apply_policy(facts).primary_issue] += 1
    assert dict(counts) == GOLDEN


def test_no_case_falls_outside_the_decision_table(scopes, cases):
    assert sum(GOLDEN.values()) == 50
    for case in cases:
        facts = full_facts(scopes["verifier"], case["customer_request"]["claimed_order_id"])
        assert apply_policy(facts).primary_issue in GOLDEN


def test_every_case_reconciles_or_is_unavailable(scopes, cases):
    from src.domain.money import SPLIT_TOLERANCE

    for case in cases:
        facts = full_facts(scopes["verifier"], case["customer_request"]["claimed_order_id"])
        if facts.order_status == "unavailable":
            assert facts.item_total == ZERO
            assert facts.freight_total == ZERO
            continue
        diff = facts.payment_total - (facts.item_total + facts.freight_total)
        assert abs(diff) <= SPLIT_TOLERANCE, case["case_id"]


def test_no_case_has_multiple_sellers(scopes, cases):
    for case in cases:
        facts = full_facts(scopes["verifier"], case["customer_request"]["claimed_order_id"])
        assert len(facts.seller_ids) <= 1, case["case_id"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -m pytest tests/test_facts.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.domain.facts'`

- [ ] **Step 3: Write the implementation**

Create `src/domain/facts.py`:

```python
"""Per-domain fact extraction.

Each builder reads only the tables its owning agent is granted, so handing a
narrow DataScope in is what demonstrates the boundary holds. Values are
JSON-safe because these dicts travel inside Finding.facts across the A2A
envelope: Decimal is stringified, datetime is ISO or None.

`full_facts` is for the Verifier alone, which holds the full scope and
rebuilds every fact independently rather than trusting a handoff.
"""

from datetime import datetime

from src.domain.money import SPLIT_TOLERANCE, ZERO, money_sum, to_money
from src.domain.rules import CaseFacts, is_late
from src.domain.scope import DataScope


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _from_iso(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _dedup(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def order_seller_facts(scope: DataScope, order_id: str) -> dict:
    """Reads orders, order_items, sellers. Answers: did the seller hand off on time?"""
    order = scope.get_order(order_id)
    items = scope.get_items(order_id)
    carrier_at = order.delivered_carrier_at if order else None

    violating_seller_id: str | None = None
    for item in items:
        if carrier_at and item.shipping_limit_at and carrier_at > item.shipping_limit_at:
            violating_seller_id = item.seller_id
            break

    seller_ids = _dedup([item.seller_id for item in items])
    return {
        "order_status": order.order_status if order else "unknown",
        "delivered_carrier_at": _iso(carrier_at),
        "item_total": str(money_sum(item.price for item in items)),
        "freight_total": str(money_sum(item.freight_value for item in items)),
        "item_count": len(items),
        "seller_ids": seller_ids,
        "item_keys": [f"{order_id}:{item.order_item_id}" for item in items],
        "seller_handoff_late": violating_seller_id is not None,
        "violating_seller_id": violating_seller_id,
        "unknown_sellers": [s for s in seller_ids if not scope.seller_exists(s)],
    }


def payment_facts(scope: DataScope, order_id: str) -> dict:
    """Reads order_payments and order_items. Answers: does the money reconcile?"""
    payments = scope.get_payments(order_id)
    items = scope.get_items(order_id)

    payment_total = money_sum(payment.payment_value for payment in payments)
    expected = money_sum(
        [item.price for item in items] + [item.freight_value for item in items]
    )
    difference = payment_total - expected

    return {
        "payment_total": str(payment_total),
        "payment_count": len(payments),
        "payment_keys": [f"{order_id}:{p.payment_sequential}" for p in payments],
        "payment_reconciled": abs(difference) <= SPLIT_TOLERANCE,
        "reconciliation_diff": str(difference),
        "payment_types": _dedup([p.payment_type for p in payments]),
    }


def delivery_facts(scope: DataScope, order_id: str) -> dict:
    """Reads orders. Answers: did the carrier deliver within the estimate?"""
    order = scope.get_order(order_id)
    delivered_at = order.delivered_customer_at if order else None
    estimated_at = order.estimated_delivery_at if order else None
    status = order.order_status if order else "unknown"

    return {
        "delivered_customer_at": _iso(delivered_at),
        "estimated_delivery_at": _iso(estimated_at),
        "late_delivery": is_late(delivered_at, estimated_at),
        "order_status": status,
        "missing_delivery_timestamp": status == "delivered" and delivered_at is None,
    }


def merge_facts(order_id: str, parts: dict[str, dict]) -> CaseFacts:
    """Combine the three findings into the CaseFacts the rule engine consumes.

    `order_status` is taken from the order_seller part; the delivery part
    reports it too, but ownership of order state belongs to order_seller.
    """
    order_seller = parts["order_seller"]
    payment = parts["payment"]
    delivery = parts["delivery"]

    return CaseFacts(
        order_id=order_id,
        order_status=order_seller["order_status"],
        delivered_carrier_at=_from_iso(order_seller["delivered_carrier_at"]),
        delivered_customer_at=_from_iso(delivery["delivered_customer_at"]),
        estimated_delivery_at=_from_iso(delivery["estimated_delivery_at"]),
        late_delivery=delivery["late_delivery"],
        seller_handoff_late=order_seller["seller_handoff_late"],
        violating_seller_id=order_seller["violating_seller_id"],
        item_total=to_money(order_seller["item_total"]),
        freight_total=to_money(order_seller["freight_total"]),
        payment_total=to_money(payment["payment_total"]),
        item_count=order_seller["item_count"],
        payment_count=payment["payment_count"],
        payment_reconciled=payment["payment_reconciled"],
        seller_ids=list(order_seller["seller_ids"]),
        item_keys=list(order_seller["item_keys"]),
        payment_keys=list(payment["payment_keys"]),
    )


def full_facts(scope: DataScope, order_id: str) -> CaseFacts:
    """Rebuild every fact from source. For the Verifier's independent pass."""
    return merge_facts(
        order_id,
        {
            "order_seller": order_seller_facts(scope, order_id),
            "payment": payment_facts(scope, order_id),
            "delivery": delivery_facts(scope, order_id),
        },
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `py -m pytest tests/test_facts.py -v`
Expected: 17 passed. `test_golden_distribution_across_all_fifty_cases` is the one that matters most — if the counts are not `9/9/8/8/8/8`, stop and diagnose before continuing.

- [ ] **Step 5: Run the whole suite so far**

Run: `py -m pytest -v`
Expected: all tests from Tasks 1–9 pass.

- [ ] **Step 6: Commit**

```bash
git add src/domain/facts.py tests/test_facts.py
git commit -m "feat: add per-domain fact builders and golden distribution test"
```

---

### Task 10: The three domain agents

**Files:**
- Create: `src/agents/__init__.py`, `src/agents/base.py`, `src/agents/order_seller.py`, `src/agents/payment.py`, `src/agents/delivery.py`
- Test: `tests/test_domain_agents.py`

**Interfaces:**
- Consumes: `Finding` (Task 2); `AGENT_SCOPES`, `DataScope` (Task 4); the three fact builders (Task 9); `AgentCard` (Task 7); `LLMClient`, `DomainAssessment` (Task 8)
- Produces: `DomainAgent` base class, `OrderSellerAgent(dataset, llm)`, `PaymentAgent(dataset, llm)`, `DeliveryAgent(dataset, llm)`
  - Each has `.card: AgentCard` and coroutine `.handle(message) -> dict` (a `Finding` dumped to dict)
  - Request payload shape: `{"order_id": str}`

`base.py` is added beyond the file list in the spec because all three agents are the same shape over a different scope and fact builder; duplicating that three times would be the worse choice.

Each agent's `Finding.evidence_ids` is its own scope's contribution, recorded in the trace. The final output's `evidence_ids` are assembled centrally by the Policy Agent via `build_evidence_ids`.

- [ ] **Step 1: Create the package marker**

Create `src/agents/__init__.py` as an empty file.

- [ ] **Step 2: Write the failing test**

Create `tests/test_domain_agents.py`:

```python
import pytest

from src.a2a.message import new_message
from src.agents.delivery import DeliveryAgent
from src.agents.order_seller import OrderSellerAgent
from src.agents.payment import PaymentAgent
from src.domain.scope import ScopeViolationError
from src.llm.schemas import DomainAssessment
from src.models import Finding


class StubLLM:
    model = "stub-model"

    def __init__(self, result=None, calls=None):
        self._result = result
        self.calls = calls if calls is not None else []

    async def complete_json(self, system, user, schema):
        self.calls.append((system, user, schema))
        return self._result


def order_id_of(case_by_id, case_id):
    return case_by_id[case_id]["customer_request"]["claimed_order_id"]


async def run(agent, order_id):
    return await agent.handle(
        new_message("EC_TEST", "coordinator", agent.card.name, "request", {"order_id": order_id})
    )


def test_cards_declare_their_data_scope(dataset):
    assert sorted(OrderSellerAgent(dataset, None).card.data_scope) == [
        "order_items", "orders", "sellers"
    ]
    assert sorted(PaymentAgent(dataset, None).card.data_scope) == ["order_items", "order_payments"]
    assert DeliveryAgent(dataset, None).card.data_scope == ["orders"]


def test_cards_record_the_model_when_an_llm_is_present(dataset):
    agent = PaymentAgent(dataset, StubLLM())
    assert agent.card.uses_llm is True
    assert agent.card.model == "stub-model"


async def test_order_seller_returns_a_valid_finding(dataset, case_by_id):
    agent = OrderSellerAgent(dataset, StubLLM(
        DomainAssessment(observations=["handoff late"], domain_confidence=0.9, anomaly_detected=True)
    ))
    finding = Finding.model_validate(await run(agent, order_id_of(case_by_id, "EC_001")))
    assert finding.agent == "order_seller"
    assert finding.facts["item_total"] == "119.90"
    assert finding.observations == ["handoff late"]
    assert finding.domain_confidence == 0.9


async def test_order_seller_evidence_covers_items_and_sellers(dataset, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    finding = Finding.model_validate(await run(OrderSellerAgent(dataset, None), order_id))
    assert f"item:{order_id}:1" in finding.evidence_ids
    assert any(e.startswith("seller:") for e in finding.evidence_ids)
    assert not any(e.startswith("payment:") for e in finding.evidence_ids)


async def test_payment_evidence_covers_payment_rows_only(dataset, case_by_id):
    order_id = order_id_of(case_by_id, "EC_004")
    finding = Finding.model_validate(await run(PaymentAgent(dataset, None), order_id))
    assert finding.evidence_ids == [f"payment:{order_id}:1", f"payment:{order_id}:2"]


async def test_delivery_evidence_is_the_order(dataset, case_by_id):
    order_id = order_id_of(case_by_id, "EC_009")
    finding = Finding.model_validate(await run(DeliveryAgent(dataset, None), order_id))
    assert finding.evidence_ids == [f"order:{order_id}"]
    assert finding.facts["late_delivery"] is True


async def test_missing_llm_yields_full_confidence_and_no_observations(dataset, case_by_id):
    finding = Finding.model_validate(
        await run(DeliveryAgent(dataset, None), order_id_of(case_by_id, "EC_002"))
    )
    assert finding.observations == []
    assert finding.domain_confidence == 1.0


async def test_llm_failure_degrades_to_full_confidence(dataset, case_by_id):
    agent = PaymentAgent(dataset, StubLLM(None))
    finding = Finding.model_validate(await run(agent, order_id_of(case_by_id, "EC_004")))
    assert finding.observations == []
    assert finding.domain_confidence == 1.0
    assert finding.facts["payment_count"] == 2


async def test_llm_receives_the_facts_as_user_content(dataset, case_by_id):
    calls: list = []
    agent = DeliveryAgent(dataset, StubLLM(None, calls))
    await run(agent, order_id_of(case_by_id, "EC_009"))
    system, user, schema = calls[0]
    assert schema is DomainAssessment
    assert "late_delivery" in user
    assert "carrier" in system.lower()


async def test_agents_cannot_read_outside_their_scope(dataset, case_by_id):
    """Delivery holds only `orders`; asking it for payment facts must fail."""
    from src.domain.facts import payment_facts

    agent = DeliveryAgent(dataset, None)
    with pytest.raises(ScopeViolationError):
        payment_facts(agent.scope, order_id_of(case_by_id, "EC_004"))


async def test_order_without_items_produces_empty_item_evidence(dataset, case_by_id):
    order_id = order_id_of(case_by_id, "EC_027")
    finding = Finding.model_validate(await run(OrderSellerAgent(dataset, None), order_id))
    assert finding.evidence_ids == []
    assert finding.facts["item_count"] == 0
```

- [ ] **Step 3: Run test to verify it fails**

Run: `py -m pytest tests/test_domain_agents.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.agents.base'`

- [ ] **Step 4: Write the base class**

Create `src/agents/base.py`:

```python
"""Shared shape for the three domain agents.

All three do the same thing over a different scope and fact builder: compute
deterministic facts with a tool, then ask the LLM only for qualitative
observations and a confidence score. The LLM never sees a field it could use
to alter a number.
"""

import json

from src.a2a.card import AgentCard
from src.a2a.message import Message
from src.domain.loader import Dataset
from src.domain.scope import AGENT_SCOPES, DataScope
from src.llm.schemas import DomainAssessment
from src.models import Finding


class DomainAgent:
    name: str = ""
    description: str = ""
    inputs: str = "{'order_id': str}"
    outputs: str = "Finding"
    system_prompt: str = ""

    def __init__(self, dataset: Dataset, llm) -> None:
        self.scope = DataScope(dataset, AGENT_SCOPES[self.name])
        self._llm = llm
        self.card = AgentCard(
            name=self.name,
            description=self.description,
            data_scope=sorted(AGENT_SCOPES[self.name]),
            inputs=self.inputs,
            outputs=self.outputs,
            uses_llm=llm is not None,
            model=getattr(llm, "model", None) if llm else None,
        )

    def build_facts(self, order_id: str) -> dict:
        raise NotImplementedError

    def build_evidence(self, order_id: str, facts: dict) -> list[str]:
        raise NotImplementedError

    async def handle(self, message: Message) -> dict:
        order_id = message.payload["order_id"]
        facts = self.build_facts(order_id)
        observations, confidence = await self._assess(facts)
        return Finding(
            agent=self.name,
            facts=facts,
            observations=observations,
            domain_confidence=confidence,
            evidence_ids=self.build_evidence(order_id, facts),
        ).model_dump()

    async def _assess(self, facts: dict) -> tuple[list[str], float]:
        """Ask the LLM to judge the domain. Any failure degrades to full confidence."""
        if self._llm is None:
            return [], 1.0
        result = await self._llm.complete_json(
            self.system_prompt,
            json.dumps(facts, ensure_ascii=False, indent=2),
            DomainAssessment,
        )
        if result is None:
            return [], 1.0
        return list(result.observations), result.domain_confidence
```

- [ ] **Step 5: Write the Order & Seller agent**

Create `src/agents/order_seller.py`:

```python
"""Owns the question: did the seller hand the parcel to the carrier on time?

Owns root cause SELLER_HANDOFF_AFTER_LIMIT.
"""

from src.agents.base import DomainAgent
from src.domain.facts import order_seller_facts

SYSTEM_PROMPT = """You audit order and seller records for a Brazilian e-commerce marketplace.

You are given deterministic facts already computed from the source data. Do NOT
recompute or restate any monetary amount, and do NOT decide the case outcome.

Your job is narrow:
- List concrete anomalies you can see in these facts (inconsistent status versus
  timestamps, missing seller, order with no items, a handoff far past its limit).
- Return domain_confidence in [0,1] expressing how trustworthy this order/seller
  record is. Use 1.0 when the record is internally consistent. Lower it only when
  something is genuinely contradictory or missing.
- Set anomaly_detected accordingly.

Keep observations short and factual. Never invent data that is not present."""


class OrderSellerAgent(DomainAgent):
    name = "order_seller"
    description = "Checks order status, items, sellers, and whether the seller handed off before its shipping limit."
    system_prompt = SYSTEM_PROMPT

    def build_facts(self, order_id: str) -> dict:
        return order_seller_facts(self.scope, order_id)

    def build_evidence(self, order_id: str, facts: dict) -> list[str]:
        return [f"item:{key}" for key in facts["item_keys"]] + [
            f"seller:{seller_id}" for seller_id in facts["seller_ids"]
        ]
```

- [ ] **Step 6: Write the Payment agent**

Create `src/agents/payment.py`:

```python
"""Owns the question: does the money reconcile?

Owns root cause MULTIPLE_PAYMENTS_RECONCILED.
"""

from src.agents.base import DomainAgent
from src.domain.facts import payment_facts

SYSTEM_PROMPT = """You audit payment records for a Brazilian e-commerce marketplace.

All amounts have already been computed exactly using decimal arithmetic. Do NOT
perform arithmetic yourself, do NOT restate totals, and do NOT decide the case
outcome.

Your job is narrow:
- List concrete anomalies you can see (a reconciliation difference outside the
  0.10 BRL tolerance, payments present with no items, an unusual mix of payment
  types across rows).
- Return domain_confidence in [0,1] for how trustworthy this payment record is.
  Use 1.0 when the rows are internally consistent.
- Set anomaly_detected accordingly.

Keep observations short and factual. Never invent data that is not present."""


class PaymentAgent(DomainAgent):
    name = "payment"
    description = "Reconciles payment rows against item price plus freight within a 0.10 BRL tolerance."
    system_prompt = SYSTEM_PROMPT

    def build_facts(self, order_id: str) -> dict:
        return payment_facts(self.scope, order_id)

    def build_evidence(self, order_id: str, facts: dict) -> list[str]:
        return [f"payment:{key}" for key in facts["payment_keys"]]
```

- [ ] **Step 7: Write the Delivery agent**

Create `src/agents/delivery.py`:

```python
"""Owns the question: did the carrier deliver within the estimate?

Owns root causes CARRIER_DELIVERED_AFTER_ESTIMATE and DELIVERY_WITHIN_ESTIMATE.
"""

from src.agents.base import DomainAgent
from src.domain.facts import delivery_facts

SYSTEM_PROMPT = """You audit delivery timelines for a Brazilian e-commerce marketplace.

The comparison between the actual delivery date and the estimated delivery date
has already been computed. Do NOT recompute it and do NOT decide the case outcome.

Your job is narrow:
- List concrete anomalies you can see (a delivered order with no delivery
  timestamp, a delivery date before the purchase, an implausible gap against the
  estimate).
- Return domain_confidence in [0,1] for how trustworthy this delivery record is.
  Use 1.0 when the timeline is internally consistent. Lower it when a timestamp
  needed to judge lateness is missing.
- Set anomaly_detected accordingly.

Keep observations short and factual. Never invent data that is not present."""


class DeliveryAgent(DomainAgent):
    name = "delivery"
    description = "Compares actual customer delivery against the estimated delivery date."
    system_prompt = SYSTEM_PROMPT

    def build_facts(self, order_id: str) -> dict:
        return delivery_facts(self.scope, order_id)

    def build_evidence(self, order_id: str, facts: dict) -> list[str]:
        return [f"order:{order_id}"]
```

- [ ] **Step 8: Run test to verify it passes**

Run: `py -m pytest tests/test_domain_agents.py -v`
Expected: 11 passed

- [ ] **Step 9: Commit**

```bash
git add src/agents/__init__.py src/agents/base.py src/agents/order_seller.py src/agents/payment.py src/agents/delivery.py tests/test_domain_agents.py
git commit -m "feat: add order_seller, payment, and delivery agents"
```

---

### Task 11: Intake agent

**Files:**
- Create: `src/agents/intake.py`
- Test: `tests/test_intake.py`

**Interfaces:**
- Consumes: `AgentCard` (Task 7); `LLMClient`, `IntakeResult` (Task 8)
- Produces: `IntakeAgent(llm)` with `.card` and coroutine `.handle(message) -> dict`
  - Request payload: `{"message": str}`
  - Response payload: `{"claim_type": str, "customer_expectation": str, "summary": str, "cached": bool}`

The 50 cases contain only 3 distinct customer messages, so results are cached by message hash — the whole run costs 3 LLM calls here, not 50. The cache stores the in-flight `asyncio.Task`, so 50 concurrent cases still trigger only one call per distinct message.

Intake has an empty data scope: it reads the customer's words, never the database.

- [ ] **Step 1: Write the failing test**

Create `tests/test_intake.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -m pytest tests/test_intake.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.agents.intake'`

- [ ] **Step 3: Write the implementation**

Create `src/agents/intake.py`:

```python
"""Reads the customer's Vietnamese message and classifies the claim.

This is the one place an LLM does work no deterministic code can: natural
language understanding. It holds no data scope - it reads the customer's
words, never the database.

The 50 cases contain only 3 distinct messages, so results are cached by
message hash. The cache stores the in-flight task, so concurrent cases with
the same text share a single call rather than racing into duplicates.
"""

import asyncio
import hashlib

from src.a2a.card import AgentCard
from src.a2a.message import Message
from src.llm.schemas import IntakeResult

SYSTEM_PROMPT = """You triage customer support claims for a Brazilian e-commerce marketplace.

The customer message is in Vietnamese. Classify what the customer is claiming:
- late_delivery: the customer believes the order arrived after the promised date
- order_not_completed: the customer paid but the order was never fulfilled
- duplicate_payment_concern: the customer sees multiple payment rows and fears a double charge
- other: anything else

Also state, in one short sentence each, what the customer expects and what the
message says. Classify the claim only - you have no access to order data and must
not speculate about whether the claim is justified."""

FALLBACK = {"claim_type": "other", "customer_expectation": "", "summary": ""}


class IntakeAgent:
    name = "intake"

    def __init__(self, llm) -> None:
        self._llm = llm
        self._cache: dict[str, asyncio.Task] = {}
        self.card = AgentCard(
            name=self.name,
            description="Classifies the Vietnamese customer message into a claim type. Cached by message hash.",
            data_scope=[],
            inputs="{'message': str}",
            outputs="{'claim_type', 'customer_expectation', 'summary', 'cached'}",
            uses_llm=llm is not None,
            model=getattr(llm, "model", None) if llm else None,
        )

    async def handle(self, message: Message) -> dict:
        text = message.payload["message"]
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()

        cached = key in self._cache
        if not cached:
            # No await between the check and the insert, so this is race-free.
            self._cache[key] = asyncio.create_task(self._classify(text))

        result = await self._cache[key]
        return {**result, "cached": cached}

    async def _classify(self, text: str) -> dict:
        if self._llm is None:
            return dict(FALLBACK)
        result = await self._llm.complete_json(SYSTEM_PROMPT, text, IntakeResult)
        if result is None:
            return dict(FALLBACK)
        return result.model_dump()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `py -m pytest tests/test_intake.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add src/agents/intake.py tests/test_intake.py
git commit -m "feat: add intake agent with per-message caching"
```

---

### Task 12: Policy agent

**Files:**
- Create: `src/agents/policy.py`
- Test: `tests/test_policy.py`

**Interfaces:**
- Consumes: `merge_facts` (Task 9); `apply_policy`, `CaseFacts`, `RuleOutcome` (Task 5); `build_evidence_ids`, `cap` (Task 6); `as_float` (Task 1); `CaseOutput` and submodels (Task 2); `PolicyDecision` (Task 8)
- Produces:
  - `BASE_CONFIDENCE = 0.95`, `CONFLICT_PENALTY = 0.85`
  - `compute_confidence(domain_confidences: list[float], penalty: float) -> float`
  - `build_case_output(case_id: str, facts: CaseFacts, outcome: RuleOutcome, confidence: float) -> CaseOutput`
  - `PolicyAgent(llm)` with `.card` and coroutine `.handle(message) -> dict`
    - Request payload: `{"case_id": str, "order_id": str, "findings": {"order_seller": dict, "payment": dict, "delivery": dict}}` where each value is a dumped `Finding`
    - Response payload: `{"output": dict, "conflict": bool, "rule_issue": str, "llm_issue": str | None, "llm_reasoning": str | None}`

The Policy Agent's scope is empty. It cannot read a CSV; everything it knows arrives through handoff. The rule engine is authoritative — the LLM gets one retry with the engine's evidence, then the engine wins and confidence is penalised.

- [ ] **Step 1: Write the failing test**

Create `tests/test_policy.py`:

```python
import pytest

from src.a2a.message import new_message
from src.agents.policy import (
    BASE_CONFIDENCE,
    CONFLICT_PENALTY,
    PolicyAgent,
    build_case_output,
    compute_confidence,
)
from src.domain.facts import delivery_facts, order_seller_facts, payment_facts
from src.domain.money import ZERO, to_money
from src.domain.rules import apply_policy
from src.domain.scope import AGENT_SCOPES, DataScope
from src.llm.schemas import PolicyDecision
from src.models import CaseOutput

from tests.test_rules import facts as make_facts


class ScriptedLLM:
    model = "stub-model"

    def __init__(self, decisions):
        self._decisions = list(decisions)
        self.calls = []

    async def complete_json(self, system, user, schema):
        self.calls.append(user)
        if not self._decisions:
            return None
        return self._decisions.pop(0)


def decision(issue, causes=("DELIVERY_WITHIN_ESTIMATE",)):
    return PolicyDecision(primary_issue=issue, ranked_causes=list(causes), reasoning="because")


def findings_for(dataset, order_id):
    scope = DataScope(dataset, AGENT_SCOPES["verifier"])
    return {
        "order_seller": {"agent": "order_seller", "facts": order_seller_facts(scope, order_id),
                         "observations": [], "domain_confidence": 1.0, "evidence_ids": []},
        "payment": {"agent": "payment", "facts": payment_facts(scope, order_id),
                    "observations": [], "domain_confidence": 1.0, "evidence_ids": []},
        "delivery": {"agent": "delivery", "facts": delivery_facts(scope, order_id),
                     "observations": [], "domain_confidence": 1.0, "evidence_ids": []},
    }


async def run(agent, dataset, case_by_id, case_id):
    order_id = case_by_id[case_id]["customer_request"]["claimed_order_id"]
    return await agent.handle(
        new_message(case_id, "coordinator", "policy", "request",
                    {"case_id": case_id, "order_id": order_id,
                     "findings": findings_for(dataset, order_id)})
    )


def test_policy_agent_has_no_data_scope():
    assert PolicyAgent(None).card.data_scope == []


def test_confidence_with_full_agreement():
    assert compute_confidence([1.0, 1.0, 1.0], 1.0) == 0.95


def test_confidence_drops_with_a_conflict():
    assert compute_confidence([1.0, 1.0, 1.0], CONFLICT_PENALTY) == 0.81


def test_confidence_drops_with_low_domain_scores():
    assert compute_confidence([0.6, 0.9, 0.9], 1.0) == 0.76


def test_confidence_is_clamped_and_handles_no_scores():
    assert compute_confidence([], 1.0) == BASE_CONFIDENCE
    assert 0.0 <= compute_confidence([0.0], 1.0) <= 1.0


def test_build_case_output_shapes_a_late_seller_case():
    facts = make_facts(late_delivery=True, seller_handoff_late=True, violating_seller_id="s1")
    output = build_case_output("EC_001", facts, apply_policy(facts), 0.95)
    assert isinstance(output, CaseOutput)
    assert output.assessment.primary_issue == "late_delivery_seller"
    assert output.assessment.case_status == "action_required"
    assert output.affected_entities.order_ids == ["o1"]
    assert output.affected_entities.item_ids == ["o1:1"]
    assert output.affected_entities.payment_ids == ["o1:1"]
    assert output.financial_resolution.recommended_refund_brl == 10.0
    assert output.financial_resolution.payment_total_brl == 110.0
    assert output.resolution_actions == ["refund_freight"]


def test_build_case_output_ranks_causes_from_one():
    facts = make_facts(late_delivery=True, seller_handoff_late=True, violating_seller_id="s1")
    output = build_case_output("EC_001", facts, apply_policy(facts), 0.95)
    assert [c.rank for c in output.root_cause_analysis.ranked_causes] == [1, 2]
    assert output.root_cause_analysis.ranked_causes[0].cause_code == "SELLER_HANDOFF_AFTER_LIMIT"


def test_build_case_output_for_an_order_without_items():
    facts = make_facts(order_status="unavailable", item_count=0, item_total=ZERO,
                       freight_total=ZERO, payment_total=to_money("74.70"),
                       seller_ids=[], item_keys=[], payment_reconciled=False)
    output = build_case_output("EC_027", facts, apply_policy(facts), 0.95)
    assert output.affected_entities.item_ids == []
    assert output.affected_entities.seller_ids == []
    assert output.financial_resolution.item_total_brl == 0.0
    assert output.financial_resolution.freight_total_brl == 0.0
    assert output.financial_resolution.recommended_refund_brl == 74.70


def test_build_case_output_caps_entity_sets():
    facts = make_facts(item_keys=[f"o1:{i}" for i in range(1, 9)],
                       payment_keys=[f"o1:{i}" for i in range(1, 9)],
                       seller_ids=[f"s{i}" for i in range(1, 9)])
    output = build_case_output("EC_X", facts, apply_policy(facts), 0.9)
    assert len(output.affected_entities.item_ids) == 5
    assert len(output.affected_entities.payment_ids) == 5
    assert len(output.affected_entities.seller_ids) == 5
    assert len(output.evidence_ids) <= 10


async def test_agreement_keeps_full_confidence(dataset, case_by_id):
    llm = ScriptedLLM([decision("late_delivery_seller", ["SELLER_HANDOFF_AFTER_LIMIT"])])
    result = await run(PolicyAgent(llm), dataset, case_by_id, "EC_001")
    assert result["conflict"] is False
    assert result["output"]["assessment"]["confidence"] == 0.95
    assert len(llm.calls) == 1


async def test_disagreement_triggers_exactly_one_retry(dataset, case_by_id):
    llm = ScriptedLLM([decision("unsupported_late_claim"), decision("unsupported_late_claim")])
    result = await run(PolicyAgent(llm), dataset, case_by_id, "EC_001")
    assert len(llm.calls) == 2
    assert result["conflict"] is True
    assert result["rule_issue"] == "late_delivery_seller"
    assert result["llm_issue"] == "unsupported_late_claim"
    assert result["output"]["assessment"]["primary_issue"] == "late_delivery_seller"
    assert result["output"]["assessment"]["confidence"] == 0.81


async def test_retry_that_agrees_clears_the_conflict(dataset, case_by_id):
    llm = ScriptedLLM([decision("unsupported_late_claim"),
                       decision("late_delivery_seller", ["SELLER_HANDOFF_AFTER_LIMIT"])])
    result = await run(PolicyAgent(llm), dataset, case_by_id, "EC_001")
    assert len(llm.calls) == 2
    assert result["conflict"] is False
    assert result["output"]["assessment"]["confidence"] == 0.95


async def test_retry_prompt_carries_the_engine_verdict(dataset, case_by_id):
    llm = ScriptedLLM([decision("unsupported_late_claim"), decision("unsupported_late_claim")])
    await run(PolicyAgent(llm), dataset, case_by_id, "EC_001")
    assert "late_delivery_seller" in llm.calls[1]


async def test_dead_llm_still_produces_the_rule_engine_answer(dataset, case_by_id):
    result = await run(PolicyAgent(ScriptedLLM([])), dataset, case_by_id, "EC_001")
    assert result["output"]["assessment"]["primary_issue"] == "late_delivery_seller"
    assert result["conflict"] is False
    assert result["output"]["assessment"]["confidence"] == 0.95


async def test_absent_llm_still_produces_the_rule_engine_answer(dataset, case_by_id):
    result = await run(PolicyAgent(None), dataset, case_by_id, "EC_027")
    assert result["output"]["assessment"]["primary_issue"] == "unavailable_order_paid"
    assert result["llm_issue"] is None


async def test_output_always_validates_against_the_schema(dataset, case_by_id):
    agent = PolicyAgent(None)
    for case_id in ("EC_001", "EC_004", "EC_008", "EC_027", "EC_035"):
        result = await run(agent, dataset, case_by_id, case_id)
        CaseOutput.model_validate(result["output"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -m pytest tests/test_policy.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.agents.policy'`

- [ ] **Step 3: Write the implementation**

Create `src/agents/policy.py`:

```python
"""Applies EC_POLICY_V1 and assembles the case output.

This agent holds an empty data scope on purpose: it cannot read a CSV, so
everything it knows arrived through handoff from the three domain agents.

The rule engine is authoritative. The LLM is asked to classify independently;
on disagreement it gets one retry that includes the engine's verdict and the
facts behind it. If it still disagrees, the engine wins, both verdicts are
recorded, and confidence takes a penalty.
"""

import json

from src.a2a.card import AgentCard
from src.a2a.message import Message
from src.domain.evidence import build_evidence_ids, cap
from src.domain.facts import merge_facts
from src.domain.money import as_float
from src.domain.rules import CaseFacts, RuleOutcome, apply_policy
from src.llm.schemas import PolicyDecision
from src.models import (
    AffectedEntities,
    Assessment,
    CaseOutput,
    FinancialResolution,
    RankedCause,
    ResponsibleParty,
    RootCauseAnalysis,
)

BASE_CONFIDENCE = 0.95
CONFLICT_PENALTY = 0.85

SYSTEM_PROMPT = """You are the policy officer for a Brazilian e-commerce marketplace,
applying policy EC_POLICY_V1 to a dispute.

You receive facts already verified by three specialist agents. Classify the case
into exactly one primary issue, applying these rules in this priority order and
stopping at the first match:

1. canceled_order_paid - order_status is canceled and payment_total > 0
2. unavailable_order_paid - order_status is unavailable and payment_total > 0
3. late_delivery_seller - delivered after the estimate AND the carrier received the
   parcel after the seller's shipping limit
4. late_delivery_logistics - delivered after the estimate AND the carrier received
   the parcel no later than the shipping limit
5. valid_split_payment - two or more payment rows that reconcile against item plus
   freight within 0.10 BRL
6. unsupported_late_claim - delivered no later than the estimate and payment matches

The priority order matters. A canceled order stays canceled even if the seller was
also late. A split payment that arrived late is a late-delivery case, not a split
payment case.

Also return the ranked root cause codes that justify your choice. Do not compute
any monetary amount; the refund is derived separately."""


def compute_confidence(domain_confidences: list[float], penalty: float) -> float:
    """base x mean(domain confidence) x conflict penalty, clamped to [0, 1]."""
    mean = sum(domain_confidences) / len(domain_confidences) if domain_confidences else 1.0
    value = BASE_CONFIDENCE * mean * penalty
    return round(min(max(value, 0.0), 1.0), 2)


def build_case_output(
    case_id: str, facts: CaseFacts, outcome: RuleOutcome, confidence: float
) -> CaseOutput:
    return CaseOutput(
        case_id=case_id,
        assessment=Assessment(
            primary_issue=outcome.primary_issue,
            case_status=outcome.case_status,
            confidence=confidence,
        ),
        affected_entities=AffectedEntities(
            order_ids=cap([facts.order_id]),
            item_ids=cap(facts.item_keys),
            seller_ids=cap(facts.seller_ids),
            payment_ids=cap(facts.payment_keys),
        ),
        root_cause_analysis=RootCauseAnalysis(
            ranked_causes=[
                RankedCause(cause_code=code, rank=index)
                for index, code in enumerate(outcome.root_causes[:3], start=1)
            ],
            responsible_parties=[
                ResponsibleParty(party_type=party_type, party_id=party_id)
                for party_type, party_id in outcome.responsible_parties[:3]
            ],
        ),
        evidence_ids=build_evidence_ids(facts, outcome.root_causes),
        financial_resolution=FinancialResolution(
            currency="BRL",
            item_total_brl=as_float(facts.item_total),
            freight_total_brl=as_float(facts.freight_total),
            payment_total_brl=as_float(facts.payment_total),
            recommended_refund_brl=as_float(outcome.refund),
        ),
        resolution_actions=outcome.actions[:5],
    )


class PolicyAgent:
    name = "policy"

    def __init__(self, llm) -> None:
        self._llm = llm
        self.card = AgentCard(
            name=self.name,
            description="Applies EC_POLICY_V1 to handed-off findings. Holds no data scope, so it cannot bypass the handoff.",
            data_scope=[],
            inputs="{'case_id', 'order_id', 'findings'}",
            outputs="{'output', 'conflict', 'rule_issue', 'llm_issue', 'llm_reasoning'}",
            uses_llm=llm is not None,
            model=getattr(llm, "model", None) if llm else None,
        )

    async def handle(self, message: Message) -> dict:
        case_id = message.payload["case_id"]
        order_id = message.payload["order_id"]
        findings = message.payload["findings"]

        parts = {name: findings[name]["facts"] for name in ("order_seller", "payment", "delivery")}
        facts = merge_facts(order_id, parts)
        outcome = apply_policy(facts)

        decision, conflict = await self._classify(facts, outcome)
        penalty = CONFLICT_PENALTY if conflict else 1.0
        confidence = compute_confidence(
            [findings[name]["domain_confidence"] for name in findings], penalty
        )

        return {
            "output": build_case_output(case_id, facts, outcome, confidence).model_dump(),
            "conflict": conflict,
            "rule_issue": outcome.primary_issue,
            "llm_issue": decision.primary_issue if decision else None,
            "llm_reasoning": decision.reasoning if decision else None,
        }

    async def _classify(self, facts: CaseFacts, outcome: RuleOutcome):
        """Returns (last LLM decision or None, whether a conflict survived the retry)."""
        if self._llm is None:
            return None, False

        prompt = self._facts_prompt(facts)
        decision = await self._llm.complete_json(SYSTEM_PROMPT, prompt, PolicyDecision)
        if decision is None:
            return None, False
        if decision.primary_issue == outcome.primary_issue:
            return decision, False

        retry_prompt = (
            f"{prompt}\n\n"
            f"The deterministic rule engine classified this case as "
            f"'{outcome.primary_issue}', while you answered '{decision.primary_issue}'.\n"
            f"Re-read the facts and the priority order. If the engine is right, say so "
            f"by returning '{outcome.primary_issue}'. If you still disagree, explain "
            f"precisely which fact contradicts it."
        )
        retried = await self._llm.complete_json(SYSTEM_PROMPT, retry_prompt, PolicyDecision)
        if retried is None:
            return decision, True
        return retried, retried.primary_issue != outcome.primary_issue

    @staticmethod
    def _facts_prompt(facts: CaseFacts) -> str:
        payload = {
            "order_status": facts.order_status,
            "delivered_customer_at": facts.delivered_customer_at.isoformat()
            if facts.delivered_customer_at else None,
            "estimated_delivery_at": facts.estimated_delivery_at.isoformat()
            if facts.estimated_delivery_at else None,
            "delivered_carrier_at": facts.delivered_carrier_at.isoformat()
            if facts.delivered_carrier_at else None,
            "late_delivery": facts.late_delivery,
            "seller_handoff_late": facts.seller_handoff_late,
            "item_total": str(facts.item_total),
            "freight_total": str(facts.freight_total),
            "payment_total": str(facts.payment_total),
            "item_count": facts.item_count,
            "payment_count": facts.payment_count,
            "payment_reconciled": facts.payment_reconciled,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `py -m pytest tests/test_policy.py -v`
Expected: 16 passed

- [ ] **Step 5: Commit**

```bash
git add src/agents/policy.py tests/test_policy.py
git commit -m "feat: add policy agent with rule-authoritative conflict resolution"
```

---

### Task 13: Verifier agent

**Files:**
- Create: `src/agents/verifier.py`
- Test: `tests/test_verifier.py`

**Interfaces:**
- Consumes: `full_facts` (Task 9); `apply_policy` (Task 5); `EVIDENCE_PATTERN` (Task 6); `build_case_output`, `BASE_CONFIDENCE` (Task 12); `CaseOutput`, `ROOT_CAUSE_CODES` (Task 2); `DataScope`, `AGENT_SCOPES` (Task 4)
- Produces:
  - `resolve_evidence(scope: DataScope, evidence_id: str) -> bool`
  - `rebuild_output(scope: DataScope, case_id: str, order_id: str, confidence: float) -> CaseOutput`
  - `VerifierAgent(dataset)` with `.card` and coroutine `.handle(message) -> dict`
    - Request payload: `{"case_id": str, "order_id": str, "output": dict}`
    - Response payload: `{"output": dict, "verified": bool, "rebuilt": bool, "issues": list[str]}`

The Verifier does not trust the draft. It re-reads source data, re-runs the rule engine, and resolves every evidence ID against a real row. Any failure means the output is rebuilt from the engine rather than patched.

`rebuild_output` is also the fallback that `main.py` uses when a case fails outright, which is what guarantees 50 files.

- [ ] **Step 1: Write the failing test**

Create `tests/test_verifier.py`:

```python
import copy

import pytest

from src.a2a.message import new_message
from src.agents.policy import PolicyAgent
from src.agents.verifier import VerifierAgent, rebuild_output, resolve_evidence
from src.domain.scope import AGENT_SCOPES, DataScope
from src.models import CaseOutput

from tests.test_policy import findings_for


@pytest.fixture
def scope(dataset):
    return DataScope(dataset, AGENT_SCOPES["verifier"])


def order_id_of(case_by_id, case_id):
    return case_by_id[case_id]["customer_request"]["claimed_order_id"]


async def draft_for(dataset, case_by_id, case_id):
    order_id = order_id_of(case_by_id, case_id)
    result = await PolicyAgent(None).handle(
        new_message(case_id, "coordinator", "policy", "request",
                    {"case_id": case_id, "order_id": order_id,
                     "findings": findings_for(dataset, order_id)})
    )
    return order_id, result["output"]


async def verify(dataset, case_id, order_id, output):
    return await VerifierAgent(dataset).handle(
        new_message(case_id, "coordinator", "verifier", "request",
                    {"case_id": case_id, "order_id": order_id, "output": output})
    )


def test_verifier_holds_the_full_scope(dataset):
    assert sorted(VerifierAgent(dataset).card.data_scope) == [
        "order_items", "order_payments", "orders", "sellers"
    ]


def test_verifier_uses_no_llm(dataset):
    assert VerifierAgent(dataset).card.uses_llm is False


def test_resolve_evidence_accepts_real_ids(scope, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    assert resolve_evidence(scope, f"order:{order_id}") is True
    assert resolve_evidence(scope, f"item:{order_id}:1") is True
    assert resolve_evidence(scope, f"payment:{order_id}:1") is True
    assert resolve_evidence(scope, "policy:SELLER_HANDOFF_AFTER_LIMIT") is True


def test_resolve_evidence_rejects_fabricated_ids(scope, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    assert resolve_evidence(scope, "order:not_a_real_order") is False
    assert resolve_evidence(scope, f"item:{order_id}:99") is False
    assert resolve_evidence(scope, f"payment:{order_id}:99") is False
    assert resolve_evidence(scope, "seller:not_a_real_seller") is False
    assert resolve_evidence(scope, "policy:MADE_UP_CODE") is False
    assert resolve_evidence(scope, "refund:whatever") is False
    assert resolve_evidence(scope, "item:missing_index") is False


async def test_a_clean_draft_passes_untouched(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    result = await verify(dataset, "EC_001", order_id, output)
    assert result["verified"] is True
    assert result["rebuilt"] is False
    assert result["issues"] == []
    assert result["output"] == output


async def test_a_tampered_primary_issue_is_rebuilt(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    tampered = copy.deepcopy(output)
    tampered["assessment"]["primary_issue"] = "unsupported_late_claim"
    result = await verify(dataset, "EC_001", order_id, tampered)
    assert result["verified"] is False
    assert result["rebuilt"] is True
    assert result["output"]["assessment"]["primary_issue"] == "late_delivery_seller"
    assert any("primary_issue" in issue for issue in result["issues"])


async def test_a_tampered_refund_is_rebuilt(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    tampered = copy.deepcopy(output)
    tampered["financial_resolution"]["recommended_refund_brl"] = 9999.0
    result = await verify(dataset, "EC_001", order_id, tampered)
    assert result["rebuilt"] is True
    assert result["output"]["financial_resolution"]["recommended_refund_brl"] == 12.04


async def test_fabricated_evidence_is_rebuilt(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    tampered = copy.deepcopy(output)
    tampered["evidence_ids"] = ["order:totally_made_up"]
    result = await verify(dataset, "EC_001", order_id, tampered)
    assert result["rebuilt"] is True
    assert any("evidence" in issue for issue in result["issues"])
    assert all(resolve_evidence(DataScope(dataset, AGENT_SCOPES["verifier"]), e)
               for e in result["output"]["evidence_ids"])


async def test_a_schema_violation_is_rebuilt(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    tampered = copy.deepcopy(output)
    tampered["assessment"]["confidence"] = 4.2
    result = await verify(dataset, "EC_001", order_id, tampered)
    assert result["rebuilt"] is True
    CaseOutput.model_validate(result["output"])


async def test_rebuilt_output_preserves_a_valid_confidence(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    tampered = copy.deepcopy(output)
    tampered["assessment"]["confidence"] = 0.7
    tampered["assessment"]["primary_issue"] = "unsupported_late_claim"
    result = await verify(dataset, "EC_001", order_id, tampered)
    assert result["output"]["assessment"]["confidence"] == 0.7


def test_rebuild_output_works_for_every_case(scope, cases):
    for case in cases:
        output = rebuild_output(
            scope, case["case_id"], case["customer_request"]["claimed_order_id"], 0.95
        )
        CaseOutput.model_validate(output.model_dump())


async def test_all_fifty_drafts_verify_clean(dataset, cases, case_by_id):
    agent = VerifierAgent(dataset)
    for case in cases:
        order_id, output = await draft_for(dataset, case_by_id, case["case_id"])
        result = await agent.handle(
            new_message(case["case_id"], "coordinator", "verifier", "request",
                        {"case_id": case["case_id"], "order_id": order_id, "output": output})
        )
        assert result["verified"] is True, (case["case_id"], result["issues"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -m pytest tests/test_verifier.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.agents.verifier'`

- [ ] **Step 3: Write the implementation**

Create `src/agents/verifier.py`:

```python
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
from src.agents.policy import BASE_CONFIDENCE, build_case_output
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
        outcome = apply_policy(facts)

        if parsed is not None:
            if parsed.assessment.primary_issue != outcome.primary_issue:
                issues.append(
                    f"primary_issue: draft '{parsed.assessment.primary_issue}' != "
                    f"engine '{outcome.primary_issue}'"
                )
            expected = {
                "item_total_brl": as_float(facts.item_total),
                "freight_total_brl": as_float(facts.freight_total),
                "payment_total_brl": as_float(facts.payment_total),
                "recommended_refund_brl": as_float(outcome.refund),
            }
            actual = parsed.financial_resolution.model_dump()
            for field, value in expected.items():
                if actual[field] != value:
                    issues.append(f"{field}: draft {actual[field]} != engine {value}")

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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `py -m pytest tests/test_verifier.py -v`
Expected: 13 passed

- [ ] **Step 5: Commit**

```bash
git add src/agents/verifier.py tests/test_verifier.py
git commit -m "feat: add verifier agent with independent evidence resolution"
```

---

### Task 14: Coordinator and the run entrypoint

**Files:**
- Create: `src/agents/coordinator.py`, `src/main.py`
- Test: `tests/test_coordinator.py`

**Interfaces:**
- Consumes: `AgentRegistry`, `TraceWriter`, `new_message` (Task 7); all six agents (Tasks 10–13); `rebuild_output` (Task 13); `load_dataset` (Task 3)
- Produces:
  - `Coordinator(registry)` with `.card` and coroutine `.handle(message) -> dict`
    - Request payload: `{"case": <the raw input JSON dict>}`
    - Response payload: `{"output": dict, "case_id": str, "claim_type": str, "conflict": bool, "verified": bool, "rebuilt": bool, "issues": list[str]}`
  - `build_registry(dataset, llm, trace) -> AgentRegistry`
  - `async run_all(dataset, llm, trace, cases, concurrency=10) -> list[dict]`
  - `main() -> int`

The Coordinator has no data scope; it routes and nothing more. It raises on any error envelope, and `run_all` catches that and falls back to `rebuild_output`. That split is deliberate: the Coordinator cannot build a fallback because it cannot read data, and `run_all` can — which is what makes "always 50 files" structurally true.

- [ ] **Step 1: Write the failing test**

Create `tests/test_coordinator.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -m pytest tests/test_coordinator.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.agents.coordinator'`

- [ ] **Step 3: Write the coordinator**

Create `src/agents/coordinator.py`:

```python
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
```

- [ ] **Step 4: Write the entrypoint**

Create `src/main.py`:

```python
"""Run the full 50-case pipeline and write every deliverable.

The guarantee this module owns: 50 output files, always. Any case that fails
anywhere falls back to a pure rule-engine answer, which is correct on this
dataset by construction and was verified as such during design.
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from src.a2a.message import new_message
from src.a2a.registry import AgentRegistry
from src.a2a.trace import TraceWriter
from src.agents.coordinator import Coordinator
from src.agents.delivery import DeliveryAgent
from src.agents.intake import IntakeAgent
from src.agents.order_seller import OrderSellerAgent
from src.agents.payment import PaymentAgent
from src.agents.policy import BASE_CONFIDENCE, PolicyAgent
from src.agents.verifier import VerifierAgent, rebuild_output
from src.domain.loader import Dataset, load_dataset
from src.domain.scope import AGENT_SCOPES, DataScope
from src.llm.client import LLMClient

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"
INPUT_DIR = REPO_ROOT / "input"
OUTPUT_DIR = REPO_ROOT / "output"
LOGGING_DIR = REPO_ROOT / "logging"
CONCURRENCY = 10


def build_registry(dataset: Dataset, llm, trace: TraceWriter) -> AgentRegistry:
    registry = AgentRegistry(trace)
    registry.register(IntakeAgent(llm))
    registry.register(OrderSellerAgent(dataset, llm))
    registry.register(PaymentAgent(dataset, llm))
    registry.register(DeliveryAgent(dataset, llm))
    registry.register(PolicyAgent(llm))
    registry.register(VerifierAgent(dataset))
    registry.register(Coordinator(registry))
    return registry


def load_cases() -> list[dict]:
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(INPUT_DIR.glob("EC_*.json"))
    ]


async def run_all(
    dataset: Dataset, llm, trace: TraceWriter, cases: list[dict], concurrency: int = CONCURRENCY
) -> list[dict]:
    registry = build_registry(dataset, llm, trace)
    verifier_scope = DataScope(dataset, AGENT_SCOPES["verifier"])
    semaphore = asyncio.Semaphore(concurrency)

    async def one(case: dict) -> dict:
        case_id = case["case_id"]
        order_id = case["customer_request"]["claimed_order_id"]
        async with semaphore:
            try:
                response = await registry.dispatch(
                    new_message(case_id, "runner", "coordinator", "request", {"case": case})
                )
                if response.role == "error":
                    raise RuntimeError(response.payload["error"])
                return {**response.payload, "fallback": False}
            except Exception as exc:  # noqa: BLE001 - a failed case must still produce output
                trace.write(
                    new_message(case_id, "runner", "runner", "error",
                                {"error": f"{type(exc).__name__}: {exc}", "fallback": True})
                )
                output = rebuild_output(verifier_scope, case_id, order_id, BASE_CONFIDENCE)
                return {
                    "case_id": case_id,
                    "output": output.model_dump(),
                    "claim_type": "other",
                    "conflict": False,
                    "verified": False,
                    "rebuilt": True,
                    "issues": [f"fallback: {type(exc).__name__}: {exc}"],
                    "fallback": True,
                }

    return await asyncio.gather(*[one(case) for case in cases])


def write_outputs(results: list[dict]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for result in results:
        path = OUTPUT_DIR / f"{result['case_id']}.json"
        path.write_text(
            json.dumps(result["output"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


async def _run() -> int:
    load_dotenv(REPO_ROOT / ".env")
    started = time.perf_counter()

    dataset = load_dataset(DATA_DIR)
    cases = load_cases()
    print(f"loaded {len(dataset.orders)} orders and {len(cases)} cases")

    llm = LLMClient() if os.environ.get("OPENAI_API_KEY") else None
    if llm is None:
        print("OPENAI_API_KEY not set - running rule-engine only")

    LOGGING_DIR.mkdir(parents=True, exist_ok=True)
    trace = TraceWriter(LOGGING_DIR / "trace.jsonl")
    try:
        results = await run_all(dataset, llm, trace, cases)
    finally:
        trace.close()

    write_outputs(results)

    elapsed = time.perf_counter() - started
    conflicts = sum(1 for r in results if r["conflict"])
    rebuilt = sum(1 for r in results if r["rebuilt"])
    fallbacks = sum(1 for r in results if r["fallback"])
    print(
        f"wrote {len(results)} outputs in {elapsed:.1f}s "
        f"(conflicts={conflicts} rebuilt={rebuilt} fallbacks={fallbacks})"
    )
    return 0


def main() -> int:
    return asyncio.run(_run())


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 5: Run test to verify it passes**

Run: `py -m pytest tests/test_coordinator.py -v`
Expected: 8 passed

- [ ] **Step 6: Run the pipeline without an LLM to prove the deterministic path**

Run: `py -m src.main`
Expected: prints `loaded 99441 orders and 50 cases`, then `OPENAI_API_KEY not set - running rule-engine only`, then `wrote 50 outputs in <n>s (conflicts=0 rebuilt=0 fallbacks=0)`.

- [ ] **Step 7: Commit**

```bash
git add src/agents/coordinator.py src/main.py tests/test_coordinator.py
git commit -m "feat: add coordinator and pipeline entrypoint"
```

---

### Task 15: Generated artifacts

**Files:**
- Create: `src/artifacts.py`
- Modify: `src/main.py` (import `write_artifacts`, call it after `write_outputs`)
- Test: `tests/test_artifacts.py`

**Interfaces:**
- Consumes: `AgentCard` (Task 7); `DEFAULT_MODEL`, `MODEL_PARAMETER_SIZE`, `MODEL_PARAMETER_SIZE_NOTE` (Task 8)
- Produces:
  - `render_architecture(cards: list[AgentCard]) -> str`
  - `build_metadata(cards, model, elapsed_seconds, case_count, concurrency) -> dict`
  - `write_artifacts(cards, model, elapsed_seconds, case_count, concurrency, repo_root: Path) -> None`

`architecture.md` is generated from the agent cards, so the diagram cannot drift away from what the code actually registers. `metadata.json` records the parameter-size caveat honestly rather than asserting a number the provider never published.

- [ ] **Step 1: Write the failing test**

Create `tests/test_artifacts.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -m pytest tests/test_artifacts.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.artifacts'`

- [ ] **Step 3: Write the implementation**

Create `src/artifacts.py`:

```python
"""Generates architecture.md and logging/metadata.json.

architecture.md is rendered from the live agent cards, so the documented
topology cannot drift away from the agents the registry actually holds.
"""

import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.a2a.card import AgentCard
from src.llm.client import MODEL_PARAMETER_SIZE, MODEL_PARAMETER_SIZE_NOTE

FRAMEWORK = "custom in-process A2A (pydantic + asyncio + openai SDK)"

_FLOW = """```
input/EC_xxx.json
   │
   ▼
Intake ──claim_type──► Coordinator
                          │
              ┌───────────┼───────────┐   (asyncio.gather)
              ▼           ▼           ▼
        Order&Seller   Payment    Delivery
              │           │           │
              └───────────┼───────────┘
                          ▼
                    Finding × 3
                          │
                          ▼
                   Policy Agent ──► Draft assessment
                          │
                          ▼
                     Verifier ──┬── PASS ──► output/EC_xxx.json
                                │
                                └── FAIL ──► rebuild from rule engine
```"""

_ROOT_CAUSE_OWNERSHIP = """| Root cause code | Proving agent |
| --- | --- |
| `SELLER_HANDOFF_AFTER_LIMIT` | Order & Seller |
| `CARRIER_DELIVERED_AFTER_ESTIMATE` | Delivery |
| `DELIVERY_WITHIN_ESTIMATE` | Delivery |
| `MULTIPLE_PAYMENTS_RECONCILED` | Payment |
| `ORDER_CANCELED_AFTER_PAYMENT` | Order & Seller + Payment |
| `ORDER_UNAVAILABLE_AFTER_PAYMENT` | Order & Seller + Payment |"""


def render_architecture(cards: list[AgentCard]) -> str:
    rows = []
    for card in cards:
        scope = ", ".join(f"`{table}`" for table in card.data_scope) or "*none*"
        uses_llm = "yes" if card.uses_llm else "no"
        rows.append(
            f"| `{card.name}` | {card.description} | {scope} | {uses_llm} | "
            f"`{card.inputs}` | `{card.outputs}` |"
        )

    return f"""# Architecture — Multi-Agent A2A Dispute Resolution

Generated from the live agent cards. Do not edit by hand.

## Agents, roles, and data access

Agent boundaries in this system are defined by **which tables an agent may read**,
not by whether it calls an LLM. A `DataScope` wraps the dataset and raises
`ScopeViolationError` on any table outside the grant.

| Agent | Role | Data access | Uses LLM | Inputs | Outputs |
| --- | --- | --- | --- | --- | --- |
{chr(10).join(rows)}

Two grants carry the design:

- **`policy` has an empty scope.** It cannot reach the data at all, so it must
  rely on the findings handed to it. Handoff is architecturally required rather
  than decorative.
- **`verifier` holds the full scope.** It does not trust the draft: it re-reads
  the source tables, re-runs the rule engine, and resolves every evidence ID
  against a real row.

## Handoff flow

{_FLOW}

## Root cause ownership

Every root cause code traces back to the agent that proved it.

{_ROOT_CAUSE_OWNERSHIP}

The two payment-status causes need `order_status` from Order & Seller *and*
`payment_total` from Payment, so no single agent can conclude them alone.

## Message envelope

Agents never call one another's methods. Every handoff travels through
`AgentRegistry.dispatch()` as a `Message(msg_id, task_id, from_agent, to_agent,
role, payload, created_at)`, which is also what makes `logging/trace.jsonl`
complete by construction.

## Failure behaviour

Every LLM path degrades to the deterministic rule engine: a missing or failing
LLM yields `domain_confidence = 1.0` with no observations, a policy conflict
that survives one retry lets the engine win with a confidence penalty, and a
case that fails outright is rebuilt from source by `rebuild_output`. The run
always emits 50 files.
"""


def build_metadata(
    cards: list[AgentCard],
    model: str,
    elapsed_seconds: float,
    case_count: int,
    concurrency: int,
) -> dict:
    return {
        "model": model,
        "parameter_size": MODEL_PARAMETER_SIZE,
        "parameter_size_note": MODEL_PARAMETER_SIZE_NOTE,
        "framework": FRAMEWORK,
        "runtime": {
            "python": platform.python_version(),
            "implementation": sys.implementation.name,
            "os": f"{platform.system()} {platform.release()}",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": round(elapsed_seconds, 2),
            "cases": case_count,
            "concurrency": concurrency,
        },
        "agents": [
            {
                "name": card.name,
                "uses_llm": card.uses_llm,
                "model": card.model,
                "data_scope": card.data_scope,
            }
            for card in cards
        ],
    }


def write_artifacts(
    cards: list[AgentCard],
    model: str,
    elapsed_seconds: float,
    case_count: int,
    concurrency: int,
    repo_root: Path,
) -> None:
    (repo_root / "architecture.md").write_text(
        render_architecture(cards), encoding="utf-8"
    )
    logging_dir = repo_root / "logging"
    logging_dir.mkdir(parents=True, exist_ok=True)
    (logging_dir / "metadata.json").write_text(
        json.dumps(
            build_metadata(cards, model, elapsed_seconds, case_count, concurrency),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
```

- [ ] **Step 4: Wire artifacts into the run**

In `src/main.py`, add to the imports:

```python
from src.artifacts import write_artifacts
from src.llm.client import DEFAULT_MODEL, LLMClient
```

(replacing the existing `from src.llm.client import LLMClient` line)

Then change `run_all` so the caller can see the registry's cards. Replace the `run_all` signature line and its first body line:

```python
async def run_all(
    dataset: Dataset, llm, trace: TraceWriter, cases: list[dict],
    concurrency: int = CONCURRENCY, registry: AgentRegistry | None = None,
) -> list[dict]:
    registry = registry if registry is not None else build_registry(dataset, llm, trace)
```

Then in `_run`, replace the block from `results = await run_all(...)` through the final `print(...)` with:

```python
    registry = build_registry(dataset, llm, trace)
    try:
        results = await run_all(dataset, llm, trace, cases, registry=registry)
    finally:
        trace.close()

    write_outputs(results)

    elapsed = time.perf_counter() - started
    write_artifacts(
        registry.cards(), DEFAULT_MODEL, elapsed, len(results), CONCURRENCY, REPO_ROOT
    )

    conflicts = sum(1 for r in results if r["conflict"])
    rebuilt = sum(1 for r in results if r["rebuilt"])
    fallbacks = sum(1 for r in results if r["fallback"])
    print(
        f"wrote {len(results)} outputs in {elapsed:.1f}s "
        f"(conflicts={conflicts} rebuilt={rebuilt} fallbacks={fallbacks})"
    )
    return 0
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `py -m pytest tests/test_artifacts.py tests/test_coordinator.py -v`
Expected: 10 passed in `test_artifacts.py`, 8 still passing in `test_coordinator.py`.

- [ ] **Step 6: Regenerate the artifacts**

Run: `py -m src.main`
Expected: 50 outputs written; `architecture.md` and `logging/metadata.json` are no longer empty.

- [ ] **Step 7: Commit**

```bash
git add src/artifacts.py src/main.py architecture.md logging/metadata.json tests/test_artifacts.py
git commit -m "feat: generate architecture.md and metadata.json from agent cards"
```

---

### Task 16: Output contract validation and the real run

**Files:**
- Create: `tests/test_output_contract.py`
- Test: itself

**Interfaces:**
- Consumes: everything above. Validates the files in `output/` as a black box.

This task validates the submission artifact itself rather than any single module: exactly 50 files, every schema cap respected, every evidence ID resolvable, every amount matching the engine, and the golden distribution intact.

- [ ] **Step 1: Write the contract test**

Create `tests/test_output_contract.py`:

```python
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
```

- [ ] **Step 2: Run the contract test against the rule-engine-only output**

Run: `py -m pytest tests/test_output_contract.py -v`
Expected: 15 passed. If `output/` is empty, run `py -m src.main` first.

- [ ] **Step 3: Run the entire suite**

Run: `py -m pytest -v`
Expected: every test from Tasks 1–16 passes. Record the total count.

- [ ] **Step 4: Commit**

```bash
git add tests/test_output_contract.py
git commit -m "test: add output contract validation for the submission artifact"
```

- [ ] **Step 5: Set up the API key**

Create `.env` (already gitignored) with the real key:

```text
OPENAI_API_KEY=sk-...
```

Verify it is not tracked: `git status --short` must not list `.env`.

- [ ] **Step 6: Run the full pipeline with the LLM**

Run: `py -m src.main`
Expected: `wrote 50 outputs in <n>s (conflicts=<n> rebuilt=<n> fallbacks=0)`. Expect roughly 60–90 s. `fallbacks` must be `0`; anything else means a case failed and needs diagnosing before submission.

- [ ] **Step 7: Re-run the contract test against the real output**

Run: `py -m pytest tests/test_output_contract.py -v`
Expected: 15 passed. The golden distribution must still be `9/9/8/8/8/8` — the LLM must not have changed any verdict.

- [ ] **Step 8: Inspect the conflict trace**

Run: `py -c "import json;[print(l['task_id'],l['payload'].get('rule_issue'),l['payload'].get('llm_issue')) for l in map(json.loads,open('logging/trace.jsonl',encoding='utf-8')) if l['from_agent']=='policy' and l['payload'].get('conflict')]"`
Expected: prints one line per case where the LLM disagreed with the engine. Zero lines is a good outcome; a handful is acceptable and will show as reduced confidence.

- [ ] **Step 9: Commit the real run**

```bash
git add output logging/trace.jsonl logging/metadata.json architecture.md
git commit -m "chore: add production run outputs, trace, and metadata"
```

---

## Post-Implementation Checklist

- [ ] `py -m pytest -v` — all green
- [ ] `output/` contains exactly 50 files, `EC_001.json` through `EC_050.json`, nothing else
- [ ] `git status --short` does not list `.env`
- [ ] `architecture.md` is non-empty and lists all 7 agents with their data scopes
- [ ] `logging/metadata.json` declares model, parameter size (with the disclosure caveat), framework, runtime
- [ ] `logging/trace.jsonl` covers all 50 task IDs and is from the latest run only
- [ ] `individual_5SoCuoiMHV_HoVaTen.md` filled in — **this is a per-person report and is not covered by any task above**
- [ ] Zip `output/` alone for submission; no source, no `.env`, no audit files
