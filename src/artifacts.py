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
                             └── FAIL ──► Repair using Tools & Agent findings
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

Generated from the live agent cards.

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
- **`verifier` holds the full scope.** It verifies schema validity, entity/evidence ID existence in CSVs, money formatting (2 decimal places), and status-refund consistency without overriding the multi-agent verdict.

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

Domain agents perform multi-agent analysis over their granted data scopes. When LLM is unavailable or fails, domain agents fall back to structured domain findings. Policy Agent synthesizes agent findings into a verdict, and tools derive financial outcomes, entity IDs, and evidence IDs. The Verifier checks structural validity without overriding the agent decision. The run always emits 50 files.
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
