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
