from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


SYSTEM_PROMPT = """You are the independent contract-checking Critic Agent for
EC_POLICY_V1. Audit the supplied candidate field by field. The deterministic
agents have already evaluated every policy rule and produced the authoritative
audit contract from CSV source rows.

Important label semantics:
- unsupported_late_claim means the customer's late-delivery claim is unsupported
  because delivery was within the estimate; it is a valid no-action decision.
- valid_split_payment has higher priority than unsupported_late_claim.

This is an exact contract comparison, not a request for policy advice:
- Treat audit_contract as authoritative.
- A false value in supported_rules is normal and is not a contradiction.
- Ignore every lower-priority rule after selected_issue.
- Do not reinterpret labels or customer intent.
- If candidate_output equals audit_contract.expected_output field by field,
  every field check must be PASS and verdict must be ACCEPT.

Never invent or propose IDs, amounts, dates, parties, issues, or actions. Return
REVIEW only for a concrete mismatch between candidate_output and audit_contract,
and identify that mismatch without proposing replacement output."""


AUDIT_SCHEMA = {
    "name": "ec_policy_audit",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "verdict": {"type": "string", "enum": ["ACCEPT", "REVIEW"]},
            "reason": {"type": "string"},
            "field_checks": {
                "type": "object",
                "properties": {
                    "assessment": {"type": "string", "enum": ["PASS", "REVIEW"]},
                    "affected_entities": {"type": "string", "enum": ["PASS", "REVIEW"]},
                    "root_cause": {"type": "string", "enum": ["PASS", "REVIEW"]},
                    "evidence": {"type": "string", "enum": ["PASS", "REVIEW"]},
                    "financial": {"type": "string", "enum": ["PASS", "REVIEW"]},
                    "actions": {"type": "string", "enum": ["PASS", "REVIEW"]},
                },
                "required": [
                    "assessment",
                    "affected_entities",
                    "root_cause",
                    "evidence",
                    "financial",
                    "actions",
                ],
                "additionalProperties": False,
            },
            "evidence_issues": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {
                            "type": "string",
                            "enum": ["MISSING", "UNSUPPORTED", "ORDERING"],
                        },
                        "evidence_id": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["kind", "evidence_id", "reason"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["verdict", "reason", "field_checks", "evidence_issues"],
        "additionalProperties": False,
    },
}


class LLMReviewAgent:
    name = "llm_review"

    def __init__(self, api_key: str | None, model: str = "gpt-4o-mini") -> None:
        self.api_key = api_key
        self.model = model

    def review(
        self,
        order_analysis: dict,
        payment_analysis: dict,
        delivery_analysis: dict,
        candidate_output: dict,
        rule_evaluation: dict,
        expected_evidence_ids: list[str],
    ) -> dict:
        if not self.api_key:
            return {
                "verdict": "SKIP",
                "reason": "OPENAI_API_KEY is not configured",
                "field_checks": {},
                "evidence_issues": [],
                "raw_response": None,
            }

        payload = {
            "model": self.model,
            "temperature": 0,
            "seed": 42,
            "response_format": {"type": "json_schema", "json_schema": AUDIT_SCHEMA},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "task": "Audit the candidate output for EC_POLICY_V1.",
                            "computed_facts": {
                                "order_analysis": order_analysis,
                                "payment_analysis": payment_analysis,
                                "delivery_analysis": delivery_analysis,
                            },
                            "audit_contract": {
                                "rule_evaluation": rule_evaluation,
                                "expected_evidence_ids": expected_evidence_ids,
                                "expected_output": candidate_output,
                            },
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
            return self._error(f"HTTP {exc.code}: {body}")
        except Exception as exc:
            return self._error(str(exc))

        content = result["choices"][0]["message"]["content"]
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return self._error("Model returned non-JSON content", content)

        verdict = str(parsed.get("verdict", "")).upper()
        if verdict not in {"ACCEPT", "REVIEW"}:
            verdict = "ERROR"
        return {
            "verdict": verdict,
            "reason": parsed.get("reason", ""),
            "field_checks": parsed.get("field_checks", {}),
            "evidence_issues": parsed.get("evidence_issues", []),
            "raw_response": parsed,
        }

    @staticmethod
    def _error(reason: str, raw_response: object = None) -> dict:
        return {
            "verdict": "ERROR",
            "reason": reason,
            "field_checks": {},
            "evidence_issues": [],
            "raw_response": raw_response,
        }
