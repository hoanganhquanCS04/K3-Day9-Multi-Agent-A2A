from __future__ import annotations

class ReconciliationAgent:
    name = "reconciliation"

    def reconcile(
        self,
        candidate_decision: dict,
        llm_review: dict,
    ) -> tuple[dict, dict]:
        verdict = llm_review.get("verdict", "ERROR")
        return candidate_decision, {
            "llm_output_applied": False,
            "review_required": verdict == "REVIEW",
            "reason": llm_review.get("reason", "LLM audit unavailable"),
        }
