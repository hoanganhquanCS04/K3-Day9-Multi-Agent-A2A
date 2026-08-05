"""Evidence ID construction.

IDs are assembled from keys the loader already derived from real rows, never
from hand-spliced strings, so an unresolvable ID cannot be produced here.

Emission order walks the case from the order outwards and ends on the policy
code that decided it: `order` -> `item` -> `payment` -> `seller` -> `policy`.

`seller:` IDs are emitted only when a seller is the responsible party. Listing
the seller on a carrier-caused delay or a canceled order would present it as
evidence against a party the ruling does not blame.

Each kind carries its own sub-budget so the 10-ID cap cannot be breached:
order(1) + item(3) + payment(3) + seller(2) + policy(1).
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

# Sub-budgets chosen so the total can never breach EVIDENCE_CAP:
# order(1) + item(3) + payment(3) + seller(2) + policy(1) = 10.
MAX_ITEM_EVIDENCE = 3
MAX_PAYMENT_EVIDENCE = 3
MAX_SELLER_EVIDENCE = 2

SELLER_FAULT_CAUSE = "SELLER_HANDOFF_AFTER_LIMIT"


def cap(values: list[str], limit: int = ENTITY_CAP) -> list[str]:
    """Truncate an entity list to its schema cap, preserving order."""
    return values[:limit]


def build_evidence_ids(
    facts: CaseFacts, root_causes: list[str], limit: int = EVIDENCE_CAP
) -> list[str]:
    ordered: list[str] = [f"order:{facts.order_id}"]

    ordered.extend(f"item:{key}" for key in facts.item_keys[:MAX_ITEM_EVIDENCE])
    ordered.extend(f"payment:{key}" for key in facts.payment_keys[:MAX_PAYMENT_EVIDENCE])

    # Only a blamed seller is evidence. On a carrier-caused delay, a canceled
    # order, or a rejected claim the seller is not implicated, so naming it
    # submits a party the ruling does not blame - a false positive.
    if SELLER_FAULT_CAUSE in root_causes and facts.violating_seller_id:
        ordered.append(f"seller:{facts.violating_seller_id}")

    # The ruling rests on one policy code. Listing the runner-up conditions that
    # happen to also hold would claim causes the verdict did not adopt.
    if root_causes:
        ordered.append(f"policy:{root_causes[0]}")

    deduped: list[str] = []
    seen: set[str] = set()
    for evidence_id in ordered:
        if evidence_id not in seen:
            seen.add(evidence_id)
            deduped.append(evidence_id)

    return deduped[:limit]
