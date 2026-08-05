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
    ) -> dict:
        order_id = case_info["order_id"]
        evidence_ids = self._evidence_ids(
            order_id,
            bundle["items"],
            bundle["payments"],
            order_analysis["seller_ids"],
            delivery_analysis["late_item_ids"],
            delivery_analysis["late_seller_ids"],
            decision["primary_issue"],
            decision["cause_code"],
        )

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
            "evidence_ids": evidence_ids,
            "financial_resolution": {
                "currency": "BRL",
                "item_total_brl": order_analysis["item_total_brl"],
                "freight_total_brl": order_analysis["freight_total_brl"],
                "payment_total_brl": payment_analysis["payment_total_brl"],
                "recommended_refund_brl": decision["recommended_refund_brl"],
            },
            "resolution_actions": decision["resolution_actions"][:5],
        }

    @staticmethod
    def _evidence_ids(
        order_id: str,
        items: list[dict],
        payments: list[dict],
        seller_ids: list[str],
        late_item_ids: list[str],
        late_seller_ids: list[str],
        primary_issue: str,
        cause_code: str,
    ) -> list[str]:
        evidence = [f"order:{order_id}"]

        item_evidence = [
            f"item:{row['order_id']}:{int(float(row['order_item_id']))}"
            for row in items
        ]
        payment_evidence = [
            f"payment:{row['order_id']}:{int(float(row['payment_sequential']))}"
            for row in payments
        ]
        seller_evidence = [f"seller:{seller_id}" for seller_id in seller_ids]

        if primary_issue in {"canceled_order_paid", "unavailable_order_paid"}:
            evidence.extend(payment_evidence[:5])
            evidence.extend(item_evidence[:2])
            evidence.extend(seller_evidence[:1])
        elif primary_issue == "late_delivery_seller":
            selected_items = [f"item:{item_id}" for item_id in late_item_ids] or item_evidence
            selected_sellers = [f"seller:{seller_id}" for seller_id in late_seller_ids] or seller_evidence
            evidence.extend(selected_items[:4])
            evidence.extend(selected_sellers[:2])
            evidence.extend(payment_evidence[:2])
        elif primary_issue == "late_delivery_logistics":
            evidence.extend(item_evidence[:4])
            evidence.extend(payment_evidence[:2])
            evidence.extend(seller_evidence[:1])
        elif primary_issue == "valid_split_payment":
            evidence.extend(payment_evidence[:5])
            evidence.extend(item_evidence[:2])
            evidence.extend(seller_evidence[:1])
        else:
            evidence.extend(item_evidence[:3])
            evidence.extend(payment_evidence[:3])
            evidence.extend(seller_evidence[:1])

        evidence = evidence[:9]
        evidence.append(f"policy:{cause_code}")
        return list(dict.fromkeys(evidence))
