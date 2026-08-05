from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


SYSTEM_PROMPT = """You are a strict policy review agent for EC_POLICY_V1.
Use only the provided evidence and computed facts. Do not invent IDs, dates,
payments, refunds, parties, actions, or evidence.

Policy priority:
1. canceled_order_paid: order_status=canceled and payment_total>0.
2. unavailable_order_paid: order_status=unavailable and payment_total>0.
3. late_delivery_seller: delivered after estimate and carrier handoff after seller shipping_limit_date.
4. late_delivery_logistics: delivered after estimate and carrier handoff not after shipping_limit_date.
5. valid_split_payment: at least two payment rows and payment_total reconciles with item_total+freight_total within 0.10 BRL.
6. unsupported_late_claim: delivered within estimate and payment reconciles.

Return JSON only. First determine the highest-priority supported issue from the
computed facts. Return KEEP when the candidate primary_issue is that same
highest-priority issue. Return PATCH only when the candidate primary_issue is
not the highest-priority supported issue."""


class LLMReviewAgent:
    name = "llm_review"

    def __init__(self, api_key: str | None, model: str = "gpt-4o-mini") -> None:
        self.api_key = api_key
        self.model = model

    def review(
        self,
        case: dict,
        bundle: dict,
        order_analysis: dict,
        payment_analysis: dict,
        delivery_analysis: dict,
        candidate_output: dict,
    ) -> dict:
        if not self.api_key:
            return {
                "verdict": "SKIP",
                "reason": "OPENAI_API_KEY is not configured",
                "patch": None,
                "raw_response": None,
            }

        payload = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "task": "Review the candidate output for EC_POLICY_V1.",
                            "allowed_response_schema": {
                                "verdict": "KEEP or PATCH",
                                "reason": "short reason",
                                "patch": {
                                    "primary_issue": "enum or null",
                                    "case_status": "action_required or no_action",
                                    "cause_code": "root cause code",
                                    "responsible_parties": [],
                                    "recommended_refund_brl": 0.0,
                                    "resolution_actions": [],
                                    "confidence": 0.0,
                                },
                            },
                            "case": {
                                "case_id": case.get("case_id"),
                                "customer_message": case.get("customer_request", {}).get("message", ""),
                                "claimed_order_id": case.get("customer_request", {}).get("claimed_order_id", ""),
                            },
                            "evidence": self._compact_bundle(bundle),
                            "computed_facts": {
                                "order_analysis": order_analysis,
                                "payment_analysis": payment_analysis,
                                "delivery_analysis": delivery_analysis,
                            },
                            "important_instruction": (
                                "If multiple issues appear possible, choose the earliest one in the policy priority list. "
                                "For example, if valid_split_payment is supported, do not patch to unsupported_late_claim."
                            ),
                            "candidate_output": candidate_output,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
        }

        request = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            return {"verdict": "ERROR", "reason": f"HTTP {exc.code}: {body}", "patch": None, "raw_response": None}
        except Exception as exc:
            return {"verdict": "ERROR", "reason": str(exc), "patch": None, "raw_response": None}

        content = result["choices"][0]["message"]["content"]
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return {"verdict": "ERROR", "reason": "Model returned non-JSON content", "patch": None, "raw_response": content}

        verdict = str(parsed.get("verdict", "")).upper()
        if verdict not in {"KEEP", "PATCH"}:
            verdict = "ERROR"
        return {
            "verdict": verdict,
            "reason": parsed.get("reason", ""),
            "patch": parsed.get("patch"),
            "raw_response": parsed,
        }

    @staticmethod
    def _compact_bundle(bundle: dict) -> dict:
        order = bundle["order"] or {}
        return {
            "order": {
                "order_id": order.get("order_id"),
                "order_status": order.get("order_status"),
                "order_delivered_carrier_date": order.get("order_delivered_carrier_date"),
                "order_delivered_customer_date": order.get("order_delivered_customer_date"),
                "order_estimated_delivery_date": order.get("order_estimated_delivery_date"),
            },
            "items": [
                {
                    "order_item_id": row.get("order_item_id"),
                    "seller_id": row.get("seller_id"),
                    "shipping_limit_date": row.get("shipping_limit_date"),
                    "price": row.get("price"),
                    "freight_value": row.get("freight_value"),
                }
                for row in bundle["items"]
            ],
            "payments": [
                {
                    "payment_sequential": row.get("payment_sequential"),
                    "payment_type": row.get("payment_type"),
                    "payment_installments": row.get("payment_installments"),
                    "payment_value": row.get("payment_value"),
                }
                for row in bundle["payments"]
            ],
        }
