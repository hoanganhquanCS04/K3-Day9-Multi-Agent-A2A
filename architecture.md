# Architecture — Multi-Agent A2A Dispute Resolution

Generated from the live agent cards.

## Agents, roles, and data access

Agent boundaries in this system are defined by **which tables an agent may read**,
not by whether it calls an LLM. A `DataScope` wraps the dataset and raises
`ScopeViolationError` on any table outside the grant.

| Agent | Role | Data access | Uses LLM | Inputs | Outputs |
| --- | --- | --- | --- | --- | --- |
| `coordinator` | Fans work out to the domain agents, collects findings, then routes them to policy and verification. | *none* | no | `{'case': <input JSON>}` | `{'output', 'case_id', 'claim_type', 'conflict', 'verified', 'rebuilt', 'issues'}` |
| `delivery` | Compares actual customer delivery against the estimated delivery date. | `orders` | no | `{'order_id': str}` | `Finding` |
| `intake` | Classifies the Vietnamese customer message into a claim type. Cached by message hash. | *none* | no | `{'message': str}` | `{'claim_type', 'customer_expectation', 'summary', 'cached'}` |
| `order_seller` | Checks order status, items, sellers, and whether the seller handed off before its shipping limit. | `order_items`, `orders`, `sellers` | no | `{'order_id': str}` | `Finding` |
| `payment` | Reconciles payment rows against item price plus freight within a 0.10 BRL tolerance. | `order_items`, `order_payments` | no | `{'order_id': str}` | `Finding` |
| `policy` | Decides the case from handed-off findings. Holds no data scope, so it cannot bypass the handoff. | *none* | no | `{'case_id', 'order_id', 'findings'}` | `{'output', 'decided_by', 'llm_issue', 'llm_reasoning', 'observations'}` |
| `verifier` | Re-reads source data, re-runs the rule engine, and resolves every evidence ID. Rebuilds the output on any mismatch. | `order_items`, `order_payments`, `orders`, `sellers` | no | `{'case_id', 'order_id', 'output'}` | `{'output', 'verified', 'rebuilt', 'issues'}` |

Two grants carry the design:

- **`policy` has an empty scope.** It cannot reach the data at all, so it must
  rely on the findings handed to it. Handoff is architecturally required rather
  than decorative.
- **`verifier` holds the full scope.** It verifies schema validity, entity/evidence ID existence in CSVs, money formatting (2 decimal places), and status-refund consistency without overriding the multi-agent verdict.

## Handoff flow

```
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
```

## Root cause ownership

Every root cause code traces back to the agent that proved it.

| Root cause code | Proving agent |
| --- | --- |
| `SELLER_HANDOFF_AFTER_LIMIT` | Order & Seller |
| `CARRIER_DELIVERED_AFTER_ESTIMATE` | Delivery |
| `DELIVERY_WITHIN_ESTIMATE` | Delivery |
| `MULTIPLE_PAYMENTS_RECONCILED` | Payment |
| `ORDER_CANCELED_AFTER_PAYMENT` | Order & Seller + Payment |
| `ORDER_UNAVAILABLE_AFTER_PAYMENT` | Order & Seller + Payment |

The two payment-status causes need `order_status` from Order & Seller *and*
`payment_total` from Payment, so no single agent can conclude them alone.

## Message envelope

Agents never call one another's methods. Every handoff travels through
`AgentRegistry.dispatch()` as a `Message(msg_id, task_id, from_agent, to_agent,
role, payload, created_at)`, which is also what makes `logging/trace.jsonl`
complete by construction.

## Failure behaviour

Domain agents perform multi-agent analysis over their granted data scopes. When LLM is unavailable or fails, domain agents fall back to structured domain findings. Policy Agent synthesizes agent findings into a verdict, and tools derive financial outcomes, entity IDs, and evidence IDs. The Verifier checks structural validity without overriding the agent decision. The run always emits 50 files.
