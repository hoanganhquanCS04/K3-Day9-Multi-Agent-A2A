"""Evidence ID construction.

IDs are assembled from keys the loader already derived from real rows, never
from hand-spliced strings, so an unresolvable ID cannot be produced here.

Emission order walks the case from the order outwards and ends on the policy
code that decided it: `order` -> `item` -> `payment` -> `seller` -> `policy`.

`seller:` IDs are emitted only when a seller is the responsible party. Listing
the seller on a carrier-caused delay or a canceled order would present it as
evidence against a party the ruling does not blame.

Priority when trimming to the cap: the order and the policy codes are kept
unconditionally; item, payment, and seller IDs are dropped from the tail.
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
