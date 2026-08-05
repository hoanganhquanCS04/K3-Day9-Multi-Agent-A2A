from __future__ import annotations


class OutputBuilder:
    def build(
        self,
        case_info: dict,
        bundle: dict,
        order_analysis: dict,
        delivery_analysis: dict,
        payment_analysis: dict,
        decision: dict,
        evidence_ids: list[str],
    ) -> dict:
        order_id = case_info["order_id"]

        return {
            "case_id": case_info["case_id"],
            "assessment": {
                "primary_issue": decision["primary_issue"],
                "case_status": decision["case_status"],
                "confidence": decision["confidence"],
            },
            "affected_entities": {
                "order_ids": [order_id] if bundle["order"] else [],
                "item_ids": order_analysis["item_ids"][:5],
                "seller_ids": order_analysis["seller_ids"][:5],
                "payment_ids": payment_analysis["payment_ids"][:5],
            },
            "root_cause_analysis": {
                "ranked_causes": [
                    {
                        "cause_code": decision["cause_code"],
                        "rank": 1,
                    }
                ],
                "responsible_parties": decision["responsible_parties"][:3],
            },
            "evidence_ids": evidence_ids[:10],
            "financial_resolution": {
                "currency": "BRL",
                "item_total_brl": order_analysis["item_total_brl"],
                "freight_total_brl": order_analysis["freight_total_brl"],
                "payment_total_brl": payment_analysis["payment_total_brl"],
                "recommended_refund_brl": decision["recommended_refund_brl"],
            },
            "resolution_actions": decision["resolution_actions"][:5],
        }
