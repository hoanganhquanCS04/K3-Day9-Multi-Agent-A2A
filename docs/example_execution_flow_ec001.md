# Ví dụ Chi tiết Luồng Hoạt động (Execution Flow): Từ Input đến Output (Trường hợp EC_001)

Tài liệu này minh họa chi tiết từng bước xử lý thực tế cho **Case EC_001** trong hệ thống Multi-Agent Dispute Resolution, đi từ file dữ liệu đầu vào, qua các bước gọi LLM của từng Agent, tính toán của Tools, cho đến khi Verifier phê duyệt và xuất ra file kết quả cuối cùng.

---

## 1. Dữ liệu Đầu vào (Input)

File: `input/EC_001.json`
```json
{
  "case_id": "EC_001",
  "opened_at": "2018-10-18T00:00:00-03:00",
  "customer_request": {
    "language": "vi",
    "message": "Tôi cho rằng đơn hàng được giao trễ. Hãy kiểm tra nguyên nhân và quyền lợi phù hợp.",
    "claimed_order_id": "e2a03ccf5ea816036608b2d8c3ab8e60"
  },
  "policy_version": "EC_POLICY_V1"
}
```

---

## 2. Bước 1: Coordinator & Thu thập dữ liệu (Fact Collection Tools)

`Coordinator` nhận case_id `EC_001` và `claimed_order_id = e2a03ccf5ea816036608b2d8c3ab8e60`.
Nó kích hoạt các Tool đọc CSV để phân quyền dữ liệu cho 3 Domain Agent:

* **Dữ liệu phân quyền cho Order & Seller Agent (`granted_facts`)**:
  - `order_status`: `"delivered"`
  - `item_count`: `1`
  - `items`: `[{"order_item_id": 1, "product_id": "d67dba...", "seller_id": "f7496d659ca9fdaf323c0aae84176632", "price": 119.9, "freight_value": 12.04}]`

* **Dữ liệu phân quyền cho Payment Agent (`granted_facts`)**:
  - `payment_count`: `1`
  - `payments`: `[{"payment_type": "credit_card", "payment_value": 131.94}]`
  - `item_total_brl`: `119.9`, `freight_total_brl`: `12.04`, `payment_total_brl`: `131.94`
  - `is_split_payment`: `false`, `reconciled`: `true`

* **Dữ liệu phân quyền cho Delivery Agent (`granted_facts`)**:
  - `delivered_customer_date`: `"2017-12-15 18:56:35"`
  - `estimated_delivery_date`: `"2017-12-12 00:00:00"` $\rightarrow$ **`delivered_late`: `true`** (Trễ 3.79 ngày)
  - `delivered_carrier_date`: `"2017-12-13 13:45:24"`
  - `shipping_limit_date`: `"2017-12-04 11:50:50"` $\rightarrow$ **`carrier_handoff_after_limit`: `true`**
  - `late_seller_ids`: `["f7496d659ca9fdaf323c0aae84176632"]` (Seller giao trễ cho bên vận chuyển)

---

## 3. Bước 2: Phân tích song song bởi 3 LLM Domain Agents (Parallel Fan-out)

3 Agent nhận dữ liệu facts riêng của mình và đồng thời gọi LLM API (`gpt-4o-mini` / `llama-3.1-8b`):

### 3.1. `order_seller_agent` (LLM Call)
- **Đánh giá**: Đơn hàng trạng thái `delivered`, không thấy dữ liệu mốc thời gian giao hàng.
- **Phản hồi từ LLM (`order_finding`)**:
```json
{
  "summary": "Order delivered but customer claims it was late.",
  "order_status": "delivered",
  "status_anomaly": false,
  "seller_ids": ["f7496d659ca9fdaf323c0aae84176632"],
  "item_count": 1,
  "suggested_primary_issue": "unsupported_late_claim",
  "source": "llm"
}
```

### 3.2. `payment_agent` (LLM Call)
- **Đánh giá**: Tiền đã nhận `131.94 BRL` khớp đúng với tiền hàng (`119.90`) + cước (`12.04`). Không thuộc miền giao hàng.
- **Phản hồi từ LLM (`payment_finding`)**:
```json
{
  "summary": "Payment is valid and reconciled, but delivery timing is unknown.",
  "payment_count": 1,
  "is_split_payment": false,
  "reconciled": true,
  "difference_brl": 0.0,
  "suggested_primary_issue": "unsupported_late_claim",
  "source": "llm"
}
```

### 3.3. `delivery_agent` (LLM Call)
- **Đánh giá**: Khách nhận hàng ngày 15/12, muộn hơn dự kiến 12/12 (`delivered_late: true`). Seller giao cho nhà vận chuyển ngày 13/12, quá hạn `shipping_limit_date` ngày 04/12 (`carrier_handoff_after_limit: true`).
- **Phản hồi từ LLM (`delivery_finding`)**:
```json
{
  "summary": "The order was delivered late due to seller's delay.",
  "delivered_late": true,
  "responsible": "seller",
  "late_seller_ids": ["f7496d659ca9fdaf323c0aae84176632"],
  "suggested_primary_issue": "late_delivery_seller",
  "reason": "Delivery was late and seller's shipping limit was exceeded.",
  "source": "llm"
}
```

---

## 4. Bước 3: Tổng hợp phán quyết (Policy Agent Node)

`PolicyAgent` nhận phát hiện từ 3 Agent. Vì vấn đề thuộc miền giao hàng và `delivery_agent` phát hiện Seller trễ hạn với `late_seller_ids = ["f7496d659ca9fdaf323c0aae84176632"]`, `PolicyAgent` chốt phán quyết (`Verdict`):

- `primary_issue`: `"late_delivery_seller"`
- `root_cause`: `"SELLER_HANDOFF_AFTER_LIMIT"`
- `action`: `"refund_freight"` (Hoàn lại phí vận chuyển)
- `responsible_parties`: `[{"party_type": "seller", "party_id": "f7496d659ca9fdaf323c0aae84176632"}]`

---

## 5. Bước 4: Tạo tài liệu bằng các công cụ tính toán (Assembly Tools)

Các Tool thực hiện tính toán tài chính và cấu trúc dữ liệu chính xác:

1. **Tool `build_financial_resolution`**:
   - `item_total_brl`: `119.90`
   - `freight_total_brl`: `12.04`
   - `payment_total_brl`: `131.94`
   - `recommended_refund_brl`: `12.04` (Theo chính sách `late_delivery_seller`, hoàn 100% tiền cước freight)

2. **Tool `build_affected_entities`**:
   - `order_ids`: `["e2a03ccf5ea816036608b2d8c3ab8e60"]`
   - `item_ids`: `["e2a03ccf5ea816036608b2d8c3ab8e60:1"]`
   - `seller_ids`: `["f7496d659ca9fdaf323c0aae84176632"]`
   - `payment_ids`: `["e2a03ccf5ea816036608b2d8c3ab8e60:1"]`

3. **Tool `build_evidence_ids`**:
   - Do Seller có lỗi (`SELLER_HANDOFF_AFTER_LIMIT`), mã bằng chứng bao gồm cả Seller:
   - `["order:e2a03ccf5ea816036608b2d8c3ab8e60", "item:e2a03ccf5ea816036608b2d8c3ab8e60:1", "payment:e2a03ccf5ea816036608b2d8c3ab8e60:1", "seller:f7496d659ca9fdaf323c0aae84176632", "policy:SELLER_HANDOFF_AFTER_LIMIT"]`

---

## 6. Bước 5: Kiểm định độc lập (Verifier Agent Node)

`VerifierAgent` nhận bản thảo kết quả và chạy Tool `verify`:
- Kiểm tra Schema JSON: **Đạt**
- Kiểm tra sự tồn tại của Order ID, Item ID, Payment ID, Seller ID trong CSV: **Tất cả đều tồn tại thật**
- Kiểm tra định dạng tiền tệ: Làm tròn đúng 2 chữ số thập phân (`12.04`)
- Kiểm tra tính nhất quán: Refund = `12.04` (>0) $\rightarrow$ `case_status`: `"action_required"`: **Đạt**
- **Kết quả `validation_report`**: `{"ok": true, "errors": [], "warnings": []}`

---

## 7. Kết quả Đầu ra (Output File)

File xuất ra: `output/EC_001.json`
```json
{
  "case_id": "EC_001",
  "assessment": {
    "primary_issue": "late_delivery_seller",
    "case_status": "action_required",
    "confidence": 1.0
  },
  "affected_entities": {
    "order_ids": [
      "e2a03ccf5ea816036608b2d8c3ab8e60"
    ],
    "item_ids": [
      "e2a03ccf5ea816036608b2d8c3ab8e60:1"
    ],
    "seller_ids": [
      "f7496d659ca9fdaf323c0aae84176632"
    ],
    "payment_ids": [
      "e2a03ccf5ea816036608b2d8c3ab8e60:1"
    ]
  },
  "root_cause_analysis": {
    "ranked_causes": [
      {
        "cause_code": "SELLER_HANDOFF_AFTER_LIMIT",
        "rank": 1
      }
    ],
    "responsible_parties": [
      {
        "party_type": "seller",
        "party_id": "f7496d659ca9fdaf323c0aae84176632"
      }
    ]
  },
  "evidence_ids": [
    "order:e2a03ccf5ea816036608b2d8c3ab8e60",
    "item:e2a03ccf5ea816036608b2d8c3ab8e60:1",
    "payment:e2a03ccf5ea816036608b2d8c3ab8e60:1",
    "seller:f7496d659ca9fdaf323c0aae84176632",
    "policy:SELLER_HANDOFF_AFTER_LIMIT"
  ],
  "financial_resolution": {
    "currency": "BRL",
    "item_total_brl": 119.9,
    "freight_total_brl": 12.04,
    "payment_total_brl": 131.94,
    "recommended_refund_brl": 12.04
  },
  "resolution_actions": [
    "refund_freight"
  ]
}
```
