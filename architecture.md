# Architecture

## Overview

This repository implements a deterministic multi-agent pipeline for the Day 09
Olist e-commerce dispute resolution task. Each input case contains a
`claimed_order_id`. The pipeline retrieves the related order, item, seller, and
payment rows from the Olist CSV files, applies `EC_POLICY_V1` in priority order,
verifies the result, and writes one JSON output file per input case.

The system does not use a generative LLM for classification. The policy is
implemented as auditable Python rules so every decision can be traced back to
CSV evidence.

## Agents

### Coordinator Agent

File: `src/agents.py`

- Reads the case object.
- Extracts `case_id`, `claimed_order_id`, and `policy_version`.
- Starts the handoff flow for the remaining agents.

### Order & Seller Agent

File: `src/agents.py`

Data access:

- `data/olist_orders_dataset.csv`
- `data/olist_order_items_dataset.csv`
- `data/olist_sellers_dataset.csv`

Responsibilities:

- Checks whether the order exists.
- Reads `order_status`.
- Computes `item_total_brl` from item `price`.
- Computes `freight_total_brl` from item `freight_value`.
- Builds affected `item_ids` and `seller_ids`.

### Payment Agent

File: `src/agents.py`

Data access:

- `data/olist_order_payments_dataset.csv`

Responsibilities:

- Computes `payment_total_brl` from `payment_value`.
- Counts payment rows for split-payment detection.
- Builds affected `payment_ids`.

### Delivery Agent

File: `src/agents.py`

Data access:

- Order delivery timestamps from `olist_orders_dataset.csv`.
- Item `shipping_limit_date` from `olist_order_items_dataset.csv`.

Responsibilities:

- Detects whether the customer delivery date is later than the estimated
  delivery date.
- Detects whether the carrier handoff happened after the seller shipping limit.
- Identifies seller/item evidence for seller-caused late delivery.

### Policy Agent

File: `src/policy.py`

Responsibilities:

- Applies `EC_POLICY_V1` in the required priority order:
  1. `canceled_order_paid`
  2. `unavailable_order_paid`
  3. `late_delivery_seller`
  4. `late_delivery_logistics`
  5. `valid_split_payment`
  6. `unsupported_late_claim`
- Selects the root-cause code.
- Selects responsible parties.
- Computes the recommended refund.
- Selects the resolution action.

### Verifier Agent

File: `src/verifier.py`

Responsibilities:

- Checks required top-level output keys.
- Checks valid issue/status names.
- Checks confidence range.
- Enforces entity, cause, party, evidence, and action count limits.
- Checks evidence ID format.
- Ensures the selected policy evidence ID is present.

## Handoff Flow

```text
input/EC_xxx.json
  -> Coordinator Agent
  -> OlistDataStore evidence bundle
  -> Order & Seller Agent
  -> Payment Agent
  -> Delivery Agent
  -> Policy Agent
  -> OutputBuilder
  -> Verifier Agent
  -> output/EC_xxx.json
  -> logging/trace.jsonl
```

The handoff artifact is structured data, not free-form text. This keeps the
pipeline reproducible and makes every decision inspectable.

## Evidence IDs

The output builder only emits evidence IDs that can be derived from source data:

- `order:<order_id>`
- `item:<order_id>:<order_item_id>`
- `payment:<order_id>:<payment_sequential>`
- `seller:<seller_id>`
- `policy:<root_cause_code>`

The verifier rejects malformed evidence IDs and ensures the policy evidence for
the selected root cause is present.

## Runtime Artifacts

- `output/EC_001.json` to `output/EC_050.json`: final case decisions.
- `logging/trace.jsonl`: one execution trace row per processed case.
- `logging/metadata.json`: runtime and framework metadata.

## How to Run

```bash
python -m src.main
```

The command reloads the CSV data, regenerates all `output/EC_*.json` files,
overwrites the latest trace, and refreshes metadata.
