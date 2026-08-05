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
