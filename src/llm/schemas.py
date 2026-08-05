"""Structured-output response models.

The policy agent decides the verdict; the others interpret and observe. What
none of them can do is return a monetary amount - no schema here has a field
for one, so every figure in the output comes from a tool.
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
    """The verdict. This agent decides; nothing downstream overrules it."""

    model_config = ConfigDict(extra="forbid")

    primary_issue: PrimaryIssue
    ranked_causes: list[CauseCode]
    reasoning: str
    # The deciding agent reports its own certainty. Since no rule engine sits
    # behind it to catch a mistake, this is the only uncertainty signal there is.
    decision_confidence: float = Field(ge=0.0, le=1.0)
