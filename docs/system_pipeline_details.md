# Tài liệu Chi tiết Kiến trúc Hệ thống Multi-Agent Dispute Resolution

Tài liệu này mô tả chi tiết toàn bộ luồng xử lý (**Pipeline hoàn chỉnh**), cách thiết kế **System Prompt** cho từng Agent, và danh sách các **Tools** được sử dụng trong hệ thống giải quyết tranh chấp thương mại điện tử (Olist Dataset).

---

## 1. Luồng hoạt động hoàn chỉnh (System Pipeline)

Sơ đồ quy trình xử lý 1 trường hợp tranh chấp (`EC_xxx.json`):

```mermaid
flowchart TD
    A[input/EC_xxx.json] --> B[Coordinator Node]
    B -->|collect_facts| C[Tool: Collect Facts]
    C -->|Fan-out Concurrent| D1[Order & Seller Agent]
    C -->|Fan-out Concurrent| D2[Payment Agent]
    C -->|Fan-out Concurrent| D3[Delivery Agent]
  
    D1 -->|Order Finding| E[Policy Agent Node]
    D2 -->|Payment Finding| E
    D3 -->|Delivery Finding| E
  
    E -->|synthesize_verdict| F[Verdict Output]
    F -->|Assembly Tools| G[Tool: Build Case Output]
    G --> H[Verifier Agent Node]
  
    H -->|verify| I{Kểm tra hợp lệ?}
    I -->|Đạt| J[output/EC_xxx.json]
    I -->|Lỗi| K[Repair Node]
    K -->|Rebuild via Tools| H
```

### Các bước thực thi chi tiết:

1. **Khởi tạo (Coordinator Node)**:

   - Đọc case đầu vào, lấy `claimed_order_id` và thông điệp khiếu nại của khách hàng.
   - Gọi Tool `collect_facts` để lấy dữ liệu thô từ các bảng CSV theo từng miền (`order`, `payment`, `delivery`).
2. **Song song hóa phân tích (Fan-out Domain Agents)**:

   - 3 Domain Agents được chạy đồng thời (`asyncio.gather` hoặc LangGraph parallel edges):
     - **`order_seller_agent`**: Phân tích trạng thái đơn hàng (`canceled`, `unavailable`, `delivered`), thông tin sản phẩm và người bán.
     - **`payment_agent`**: Kiểm tra số dòng thanh toán, tính khớp tổng tiền hàng + cước với số tiền thực thanh toán, kiểm tra giao dịch tách (`is_split_payment`).
     - **`delivery_agent`**: Kiểm tra thời gian giao hàng thực tế so với dự kiến, ngày giới hạn giao hàng của seller (`shipping_limit_date`) so với ngày giao cho nhà vận chuyển (`delivered_carrier_date`).
3. **Phán xử & Tổng hợp (Policy Agent Node - Fan-in)**:

   - Thu thập 3 phát hiện (`order_finding`, `payment_finding`, `delivery_finding`).
   - Tổng hợp ra `Verdict` chính xác theo thứ tự ưu tiên của chính sách `EC_POLICY_V1`:
     1. `canceled_order_paid`: Đơn hủy nhưng đã thanh toán.
     2. `unavailable_order_paid`: Đơn không khả dụng nhưng đã thanh toán.
     3. `late_delivery_seller`: Giao trễ do Seller giao carrier sau ngày quy định (`late_seller_ids` không rỗng).
     4. `late_delivery_logistics`: Giao trễ do bên vận chuyển (`late_seller_ids` rỗng).
     5. `valid_split_payment`: Thanh toán tách hợp lệ (khớp tiền trong mức dung sai 0.10 BRL).
     6. `unsupported_late_claim`: Đơn giao đúng hạn và tiền khớp.
4. **Tạo tài liệu bằng Tools (Assembly Tools)**:

   - Sử dụng các Tool tính toán tài chính (`build_financial_resolution`), trích xuất thực thể (`build_affected_entities`), và dựng mã bằng chứng (`build_evidence_ids`) để hoàn thiện cấu trúc JSON đầu ra.
5. **Kiểm định độc lập (Verifier Agent Node)**:

   - Chạy Tool `verify` để kiểm tra:
     - Định dạng JSON theo Schema.
     - Mọi ID trong `affected_entities` và `evidence_ids` có tồn tại thực sự trong CSVs không.
     - Định dạng tiền tệ BRL làm tròn đúng 2 chữ số thập phân (`round(val, 2)`).
     - Sự nhất quán giữa `case_status` (`action_required` / `no_action`) và số tiền đề xuất hoàn (`recommended_refund_brl`).
6. **Phát hiện & Sửa lỗi (Repair Node)**:

   - Nếu Verifier phát hiện lỗi schema hoặc bằng chứng, tài liệu sẽ được Repair Node tái dựng chuẩn xác thông qua các Tools mà không làm thay đổi quyết định phán xử của Multi-Agent.

---

## 2. Thiết kế System Prompt cho từng Agent

Mỗi Agent chỉ nhìn thấy dữ liệu trong phạm vi quyền truy cập (Least Privilege) và được cung cấp Prompt đóng để trả ra định dạng JSON chuẩn.

### 2.1. Order & Seller Agent Prompt (`ORDER_SYSTEM`)

- **Phạm vi truy cập**: Bảng `orders`, `order_items`, `sellers`.
- **Mục tiêu**: Phát hiện bất thường về trạng thái đơn hàng (hủy/không khả dụng) và thông tin sản phẩm/seller.
- **Nội dung Prompt**:

```text
You are the ORDER & SELLER AGENT. You see order status, item rows and seller IDs.
You do NOT see delivery timing or payment rows, so you can only settle rules 1 and 2.

EC_POLICY_V1 ladder:
1 canceled_order_paid: order_status=canceled and payment_total>0
2 unavailable_order_paid: order_status=unavailable and payment_total>0

JSON schema:
{
  "summary": string,
  "order_status": string,
  "status_anomaly": boolean,
  "seller_ids": [string],
  "item_count": integer,
  "suggested_primary_issue": string,
  "reason": string
}
```

---

### 2.2. Payment Agent Prompt (`PAYMENT_SYSTEM`)

- **Phạm vi truy cập**: Bảng `order_items`, `order_payments`.
- **Mục tiêu**: Kiểm tra tính đối soát tiền tệ và phát hiện giao dịch thanh toán tách (Split Payment).
- **Nội dung Prompt**:

```text
You are the PAYMENT AGENT. You see payment rows plus the price and freight of each item.
You do NOT see order status or delivery timing, so you can only settle rule 5.

EC_POLICY_V1 ladder:
5 valid_split_payment: >=2 payment rows reconciling with item+freight within 0.10 BRL

JSON schema:
{
  "summary": string,
  "payment_count": integer,
  "is_split_payment": boolean,
  "reconciled": boolean,
  "difference_brl": number,
  "suggested_primary_issue": string,
  "reason": string
}
```

---

### 2.3. Delivery Agent Prompt (`DELIVERY_SYSTEM`)

- **Phạm vi truy cập**: Mốc thời gian đơn hàng (`purchase`, `delivered_customer`, `estimated`, `delivered_carrier`, `shipping_limit_date`).
- **Mục tiêu**: Phân tích việc giao trễ hạn và xác định nguyên nhân thuộc về Seller hay Nhà vận chuyển.
- **Nội dung Prompt**:

```text
You are the DELIVERY AGENT. You see the delivery, carrier-handoff and estimate timestamps plus each item's shipping_limit_date.
You do NOT see payment rows, so you can settle rules 3, 4 and 6.

EC_POLICY_V1 ladder:
3 late_delivery_seller: delivered after estimate AND carrier handoff after that seller's shipping_limit_date
4 late_delivery_logistics: delivered after estimate AND carrier handoff not late
6 unsupported_late_claim: delivered no later than estimate and payments reconcile

Guidance for late delivery:
- If delivered_late is true AND late_seller_ids is NOT empty, suggested_primary_issue MUST be late_delivery_seller.
- If delivered_late is true AND late_seller_ids IS empty, suggested_primary_issue MUST be late_delivery_logistics.

JSON schema:
{
  "summary": string,
  "delivered_late": boolean or null,
  "responsible": "seller" | "logistics_provider" | "none",
  "late_seller_ids": [string],
  "suggested_primary_issue": string,
  "reason": string
}
```

---

## 3. Danh sách & Chức năng của các Tools trong hệ thống

Hệ thống kết hợp sức mạnh phân tích của Agent với tính chính xác tuyệt đối của các Tools deterministic:

| Tên Tool / Module                         | Vị trí File                                                                                 | Chức năng chi tiết                                                                                                                                                                                                             |
| ------------------------------------------ | --------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **`load_dataset` / `DataScope`** | `src/domain/loader.py`, `src/domain/scope.py`                                             | Load toàn bộ CSV vào bộ nhớ và tạo môi trường truy cập phân quyền (`ScopeViolationError` nếu vi phạm).                                                                                                           |
| **Fact Collection Tools**            | `src/tools/order_tools.py`, `src/tools/payment_tools.py`, `src/tools/delivery_tools.py` | Trích xuất sự thật thô (raw facts) từ CSV cho từng miền theo đúng`order_id`.                                                                                                                                          |
| **Financial Tools**                  | `src/policy/finance.py`, `src/domain/money.py`                                            | Tính toán số tiền hàng (`item_total_brl`), tiền cước (`freight_total_brl`), tổng thanh toán (`payment_total_brl`) và số tiền đề xuất hoàn (`recommended_refund_brl`) chính xác 2 chữ số thập phân. |
| **Entity Extraction Tools**          | `src/policy/entities.py`                                                                    | Trích xuất các ID thực thể liên quan (`order_ids`, `item_ids`, `seller_ids`, `payment_ids`) với giới hạn cap tối đa 5 IDs mỗi loại.                                                                          |
| **Evidence Generation Tools**        | `src/policy/evidence.py`                                                                    | Tạo danh sách bằng chứng dạng`order:xxx`, `item:xxx:1`, `payment:xxx:1`, `seller:xxx` (chỉ đưa vào khi Seller có lỗi), `policy:ROOT_CAUSE`. Tối đa 10 bằng chứng.                                        |
| **Verification Tool (`verify`)**   | `src/verifier.py`                                                                           | Kiểm định độc lập toàn bộ tài liệu đầu ra: kiểm tra sự tồn tại của IDs trong CSV, định dạng số tiền, tính khớp giữa số tiền hoàn và`case_status`.                                                  |
| **TraceWriter Tool**                 | `src/a2a/trace.py`, `src/trace.py`                                                        | Ghi lại toàn bộ lịch sử trao đổi tin nhắn, latency, số lượng token của các Agent ra file`logging/trace.jsonl`.                                                                                                     |

---

## 4. Kết luận

Sự kết hợp giữa **Multi-Agent** (LLM đọc hiểu ngữ cảnh và đưa ra đề xuất phán xử) và **Tools** (tính toán con số tài chính, trích xuất ID và kiểm tra bằng chứng) giúp hệ thống vừa đạt tính linh hoạt trí tuệ nhân tạo, vừa bảo đảm tính chuẩn xác 100% về mặt dữ liệu.
