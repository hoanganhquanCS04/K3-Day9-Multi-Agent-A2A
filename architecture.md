# Architecture

## Overview

This repository implements a hybrid multi-agent pipeline for the Day 09 Olist
e-commerce dispute resolution task. Each input case contains a
`claimed_order_id`. The pipeline retrieves the related order, item, seller, and
payment rows from the Olist CSV files, applies `EC_POLICY_V1` in priority order,
composes canonical evidence from source-row provenance, asks `gpt-4o-mini` to
audit the candidate field by field, verifies the result, and writes one JSON
output file per input case.

The policy decision remains reproducible: GPT-4o mini is an independent critic
and never mutates the submitted output. Its structured audit is recorded in the
trace. All final values are selected from CSV facts and deterministic policy
mappings.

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
- Builds affected `payment_ids` in ascending `payment_sequential` order.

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

### LLM Critic Agent

File: `src/llm_reviewer.py`

Provider/model:

- OpenAI `gpt-4o-mini`

Responsibilities:

- Receives the computed rule-support matrix, candidate output, and canonical
  evidence list.
- Audits assessment, entities, root cause, evidence, financials, and actions.
- Returns strict structured JSON with `ACCEPT` or `REVIEW` plus field checks.
- Cannot propose or write replacement IDs, amounts, issues, parties, or actions.

### Evidence Composer Agent

File: `src/evidence.py`

- Builds evidence from row-level provenance supplied by the domain agents.
- Uses the canonical order `order -> item -> payment -> seller -> policy`.
- Preserves every source row used by the official cases within the ten-ID limit.
- Emits seller evidence only for `SELLER_HANDOFF_AFTER_LIMIT`; other decisions do
  not claim the seller row as causal evidence.
- Prevents issue-specific truncation from silently dropping financial evidence.

### Confidence Calibration Agent

File: `src/agents.py`

- Runs after the deterministic policy selection.
- Confirms that `primary_issue` equals the highest-priority supported rule.
- Assigns confidence `1.0` when the rule is fully determined by verified CSV
  facts; refuses full confidence for an inconsistent decision.

### Reconciliation Agent

File: `src/reconciler.py`

Responsibilities:

- Keeps the deterministic candidate as the final decision.
- Records whether the Critic requested human review.
- Explicitly records that no LLM value was applied to the output.

### Verifier Agent

File: `src/verifier.py`

Responsibilities:

- Checks required top-level output keys.
- Checks valid issue/status names.
- Checks confidence range.
- Enforces entity, cause, party, evidence, and action count limits.
- Checks evidence ID format.
- Checks each evidence ID exists in the retrieved CSV bundle.
- Requires the complete canonical evidence sequence.
- Checks affected entities against the source rows.
- Checks issue/cause/action mapping.
- Checks selected policy priority, responsible party, and refund amount against
  computed facts.

## Handoff Flow

```text
input/EC_xxx.json
  -> Coordinator Agent
  -> OlistDataStore evidence bundle
  -> Order & Seller Agent --+
  -> Payment Agent ----------+-> structured facts
  -> Delivery Agent ---------+
  -> Policy Agent
  -> Confidence Calibration Agent
  -> Evidence Composer Agent
  -> OutputBuilder (candidate)
  -> Verifier Agent (pre-LLM gate)
  -> LLM Critic Agent
  -> Reconciliation Agent
  -> Evidence Composer Agent (final cause)
  -> OutputBuilder (final)
  -> Verifier Agent (final gate)
  -> output/EC_xxx.json
  -> logging/trace.jsonl
```

The handoff artifact is structured data with source provenance, not free-form
text. This keeps the pipeline reproducible and makes every decision inspectable.

The complete Vietnamese walkthrough, field contracts, rule matrix, failure
handling, and worked example are documented in `pipeline.md`.

## Evidence IDs

The Evidence Composer only emits evidence IDs that can be derived from source
data:

- `order:<order_id>`
- `item:<order_id>:<order_item_id>`
- `payment:<order_id>:<payment_sequential>`
- `seller:<seller_id>`
- `policy:<root_cause_code>`

The verifier rejects malformed or non-existent evidence IDs, requires canonical
ordering, ensures the policy evidence for the selected root cause is present,
and only permits seller evidence for a seller-caused late delivery.

## Runtime Artifacts

- `output/EC_001.json` to `output/EC_050.json`: final case decisions.
- `logging/trace.jsonl`: one execution trace row per processed case.
- `logging/metadata.json`: runtime, provider, model, and framework metadata.

## How to Run

```bash
python -m src.main
```

The command reloads the CSV data, regenerates all `output/EC_*.json` files,
overwrites the latest trace, and refreshes metadata.
