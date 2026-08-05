from __future__ import annotations

from src.utils import as_float, first_n_unique, money, parse_olist_datetime


class CoordinatorAgent:
    name = "coordinator"

    def prepare_case(self, case: dict) -> dict:
        request = case.get("customer_request", {})
        order_id = request.get("claimed_order_id")
        if not order_id:
            raise ValueError(f"{case.get('case_id')}: missing customer_request.claimed_order_id")
        return {
            "case_id": case["case_id"],
            "order_id": order_id,
            "policy_version": case.get("policy_version", "EC_POLICY_V1"),
        }


class OrderSellerAgent:
    name = "order_seller"

    def analyze(self, bundle: dict) -> dict:
        order = bundle["order"]
        items = bundle["items"]

        item_total = money(sum(as_float(row.get("price")) for row in items))
        freight_total = money(sum(as_float(row.get("freight_value")) for row in items))
        seller_ids = first_n_unique([row.get("seller_id", "") for row in items], 5)
        item_ids = [
            f"{row['order_id']}:{int(float(row['order_item_id']))}"
            for row in items[:5]
        ]

        return {
            "order_exists": order is not None,
            "order_status": order.get("order_status") if order else None,
            "item_total_brl": item_total,
            "freight_total_brl": freight_total,
            "seller_ids": seller_ids,
            "item_ids": item_ids,
        }


class PaymentAgent:
    name = "payment"

    def analyze(self, bundle: dict) -> dict:
        payments = bundle["payments"]
        payment_total = money(sum(as_float(row.get("payment_value")) for row in payments))
        payment_ids = [
            f"{row['order_id']}:{int(float(row['payment_sequential']))}"
            for row in payments[:5]
        ]
        return {
            "payment_total_brl": payment_total,
            "payment_count": len(payments),
            "payment_ids": payment_ids,
        }


class DeliveryAgent:
    name = "delivery"

    def analyze(self, bundle: dict) -> dict:
        order = bundle["order"]
        items = bundle["items"]
        delivered_late = False
        seller_handoff_late = False
        late_seller_ids: list[str] = []
        late_item_ids: list[str] = []

        if order:
            delivered_customer = parse_olist_datetime(order.get("order_delivered_customer_date"))
            estimated = parse_olist_datetime(order.get("order_estimated_delivery_date"))
            delivered_carrier = parse_olist_datetime(order.get("order_delivered_carrier_date"))

            if delivered_customer and estimated:
                delivered_late = delivered_customer > estimated

            for row in items:
                shipping_limit = parse_olist_datetime(row.get("shipping_limit_date"))
                if delivered_carrier and shipping_limit and delivered_carrier > shipping_limit:
                    seller_handoff_late = True
                    late_seller_ids.append(row.get("seller_id", ""))
                    late_item_ids.append(f"{row['order_id']}:{int(float(row['order_item_id']))}")

        return {
            "delivered_late": delivered_late,
            "seller_handoff_late": seller_handoff_late,
            "late_seller_ids": first_n_unique(late_seller_ids, 5),
            "late_item_ids": first_n_unique(late_item_ids, 5),
        }
