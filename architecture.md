# Kiến trúc hệ thống

## 1. Tổng quan

Repository này triển khai một pipeline multi-agent lai để xử lý tranh chấp
thương mại điện tử trên dữ liệu Olist. Mỗi input chứa một `claimed_order_id`.
Pipeline dùng ID này để truy xuất order, item, seller và payment tương ứng, sau
đó áp dụng `EC_POLICY_V1` theo đúng thứ tự ưu tiên, tạo evidence từ các dòng dữ
liệu nguồn, nhờ `gpt-4o-mini` kiểm tra candidate output, xác minh lần cuối và ghi
một file JSON cho mỗi case.

Quyết định nghiệp vụ có tính deterministic và có thể tái lập. GPT-4o-mini là
Critic Agent độc lập, không có quyền thay đổi output nộp bài. Kết quả audit của
model được lưu trong trace; mọi giá trị cuối cùng đều được lấy từ CSV và các ánh
xạ policy cố định.

## 2. Nguyên tắc thiết kế

Pipeline tuân theo các nguyên tắc sau:

1. CSV là nguồn sự thật; nội dung khiếu nại chỉ là claim cần kiểm tra.
2. Rule nghiệp vụ rõ ràng được xử lý bằng code deterministic.
3. Các agent handoff bằng structured data, không dùng văn bản tự do.
4. Mọi evidence phải truy ngược được về dòng dữ liệu nguồn.
5. Evidence chỉ được đưa vào khi có liên hệ nhân quả với kết luận.
6. LLM chỉ audit, không tạo ID, số tiền, issue, party hoặc action.
7. Output phải qua hai cổng Verifier trước khi được ghi ra đĩa.

## 3. Các agent

### 3.1 Coordinator Agent

File: `src/agents.py`

Trách nhiệm:

- Đọc case object.
- Trích xuất `case_id`, `claimed_order_id` và `policy_version`.
- Từ chối case không có claimed order ID.
- Khởi tạo handoff cho các domain agent.

### 3.2 Order & Seller Agent

File: `src/agents.py`

Quyền truy cập dữ liệu:

- `data/olist_orders_dataset.csv`
- `data/olist_order_items_dataset.csv`
- `data/olist_sellers_dataset.csv`

Trách nhiệm:

- Kiểm tra order có tồn tại hay không.
- Đọc `order_status`.
- Tính `item_total_brl` từ tổng `price`.
- Tính `freight_total_brl` từ tổng `freight_value`.
- Tạo danh sách `item_ids` và `seller_ids` liên quan.
- Gắn provenance cho order, item và seller.

### 3.3 Payment Agent

File: `src/agents.py`

Quyền truy cập dữ liệu:

- `data/olist_order_payments_dataset.csv`

Trách nhiệm:

- Tính `payment_total_brl` từ tổng `payment_value`.
- Đếm số payment row để phát hiện split payment.
- Sắp xếp payment theo `payment_sequential` tăng dần.
- Tạo affected `payment_ids` và payment evidence theo thứ tự canonical.

### 3.4 Delivery Agent

File: `src/agents.py`

Quyền truy cập dữ liệu:

- Các timestamp giao hàng trong `olist_orders_dataset.csv`.
- `shipping_limit_date` trong `olist_order_items_dataset.csv`.

Trách nhiệm:

- Phát hiện khách nhận hàng sau ngày giao dự kiến.
- Phát hiện carrier nhận hàng sau giới hạn bàn giao của seller.
- Xác định item và seller gây ra seller-side late delivery.
- Tạo provenance cho các facts về giao hàng.

### 3.5 Policy Agent

File: `src/policy.py`

Trách nhiệm:

- Đánh giá toàn bộ rule trong `EC_POLICY_V1`.
- Chọn rule đúng đầu tiên theo thứ tự ưu tiên:
  1. `canceled_order_paid`
  2. `unavailable_order_paid`
  3. `late_delivery_seller`
  4. `late_delivery_logistics`
  5. `valid_split_payment`
  6. `unsupported_late_claim`
- Chọn root-cause code.
- Chọn responsible party.
- Tính recommended refund.
- Chọn resolution action.
- Xuất rule-support matrix để các agent sau kiểm chứng.

### 3.6 Confidence Calibration Agent

File: `src/agents.py`

Trách nhiệm:

- Chạy sau deterministic policy selection.
- Kiểm tra `primary_issue` có bằng highest-priority selected rule hay không.
- Gán confidence `1.0` khi quyết định được xác định hoàn toàn bằng verified CSV
  facts.
- Từ chối gán full confidence cho quyết định không nhất quán.

### 3.7 Evidence Composer Agent

File: `src/evidence.py`

Trách nhiệm:

- Tạo evidence từ row-level provenance của các domain agent.
- Dùng thứ tự canonical `order -> item -> payment -> seller -> policy`.
- Giữ đầy đủ source row cần thiết trong giới hạn 10 evidence IDs.
- Chỉ thêm seller evidence cho `SELLER_HANDOFF_AFTER_LIMIT`.
- Ngăn việc cắt evidence làm mất item hoặc payment cần thiết.
- Ngăn seller evidence trở thành false positive ở các issue không do seller.

### 3.8 LLM Critic Agent

File: `src/llm_reviewer.py`

Provider/model:

- OpenAI `gpt-4o-mini`

Trách nhiệm:

- Nhận computed facts, rule-support matrix, candidate output và canonical
  evidence.
- Audit assessment, entities, root cause, evidence, financials và actions.
- Trả strict structured JSON với verdict `ACCEPT` hoặc `REVIEW`.
- Không được đề xuất hoặc ghi replacement IDs, amounts, issues, parties hay
  actions.

### 3.9 Reconciliation Agent

File: `src/reconciler.py`

Trách nhiệm:

- Giữ deterministic candidate làm final decision.
- Ghi nhận Critic Agent có yêu cầu human review hay không.
- Ghi rõ `llm_output_applied = false`.
- Không áp dụng bất kỳ nội dung sinh bởi LLM vào output nộp bài.

### 3.10 Verifier Agent

File: `src/verifier.py`

Trách nhiệm:

- Kiểm tra đầy đủ top-level output keys.
- Kiểm tra issue, status, confidence và các giới hạn schema.
- Kiểm tra evidence ID format và sự tồn tại trong CSV bundle.
- Yêu cầu evidence đầy đủ và đúng thứ tự canonical.
- Kiểm tra affected entities so với source rows.
- Kiểm tra issue, cause, status và action mapping.
- Kiểm tra highest-priority selected rule và confidence `1.0`.
- Kiểm tra responsible party và refund so với computed facts.
- Từ chối seller evidence ở issue không do seller gây ra.

## 4. Luồng handoff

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

Handoff artifact là structured data có source provenance. Điều này giúp kết quả
có thể tái lập và từng quyết định có thể kiểm tra độc lập.

## 5. Data contracts chính

### 5.1 Domain facts

Các domain agent không trả kết luận tự do. Chúng trả các facts như:

```python
{
    "order_status": "delivered",
    "item_total_brl": 119.90,
    "freight_total_brl": 12.04,
    "payment_total_brl": 131.94,
    "payment_count": 1,
    "delivered_late": True,
    "seller_handoff_late": True,
}
```

### 5.2 Rule evaluation

Policy Agent trả cả selected issue và trạng thái hỗ trợ của từng rule:

```python
{
    "supported_rules": {
        "canceled_order_paid": False,
        "unavailable_order_paid": False,
        "late_delivery_seller": True,
        "late_delivery_logistics": False,
        "valid_split_payment": False,
        "unsupported_late_claim": False,
    },
    "selected_issue": "late_delivery_seller",
    "payment_reconciled": True,
}
```

### 5.3 Candidate và final output

OutputBuilder nhận facts đã được chuẩn hóa và tạo đúng output schema. Nó không tự
tính policy, refund hoặc evidence.

## 6. Evidence IDs

Evidence Composer chỉ phát sinh các ID có thể truy ngược về dữ liệu:

- `order:<order_id>`
- `item:<order_id>:<order_item_id>`
- `payment:<order_id>:<payment_sequential>`
- `seller:<seller_id>`
- `policy:<root_cause_code>`

Quy tắc evidence:

1. Order evidence luôn đứng đầu.
2. Item evidence giữ thứ tự item.
3. Payment evidence được sắp xếp theo sequence tăng dần.
4. Seller evidence chỉ xuất hiện khi seller thực sự gây ra late delivery.
5. Policy evidence luôn đứng cuối.

Affected entity và causal evidence là hai khái niệm khác nhau. Seller có thể là
entity liên quan tới order nhưng không phải evidence chứng minh nguyên nhân.

## 7. Hai cổng xác minh

Candidate output được verify trước khi gửi sang GPT-4o-mini. Sau LLM audit và
reconciliation, output được build lại và verify lần thứ hai.

```text
candidate -> deterministic verifier -> LLM audit
          -> reconciliation -> final verifier -> output
```

Pre-LLM gate chứng minh candidate ban đầu đúng. Final gate chứng minh output sau
audit vẫn đúng. Vì Reconciliation Agent không áp dụng LLM output, hai gate cũng
giúp phát hiện regression trong code build hoặc evidence.

## 8. Trust boundary của LLM

LLM nằm ngoài decision path:

```text
Decision path: CSV -> facts -> policy -> confidence/evidence -> verifier -> output
Audit path:                              candidate -> LLM -> trace
```

LLM có thể trả `ACCEPT`, `REVIEW`, `ERROR` hoặc `SKIP`, nhưng không thay đổi
deterministic result. Nếu thiếu API key hoặc API gặp lỗi, pipeline vẫn có thể tạo
output từ verified facts.

## 9. Trace và metadata

- `logging/trace.jsonl`: một execution trace cho mỗi case.
- `logging/metadata.json`: model, provider, framework, runtime và policy version.

Trace được ghi vào file tạm rồi atomically replace file cũ sau khi xử lý đủ 50
case. Một lượt chạy bị dừng giữa chừng không ghi đè trace hoàn chỉnh trước đó.

## 10. Runtime artifacts

- `output/EC_001.json` đến `output/EC_050.json`: final case decisions.
- `output.zip`: archive nộp bài chứa đúng thư mục `output/` và 50 JSON.
- `logging/trace.jsonl`: trace của lượt chạy mới nhất.
- `logging/metadata.json`: thông tin runtime và model.

## 11. Cách chạy

```bash
python -m src.main
```

Lệnh này reload CSV, tạo lại toàn bộ `output/EC_*.json`, ghi trace mới nhất và
cập nhật metadata. Việc đóng `output.zip` được thực hiện sau khi output đã qua
xác minh.

## 12. Tài liệu chi tiết

Luồng xử lý từng bước, công thức, field contracts, failure handling, ví dụ
`EC_001` và test strategy được trình bày đầy đủ trong `pipeline.md`.
