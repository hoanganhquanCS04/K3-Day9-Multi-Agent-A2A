## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Thiết kế và implement policy engine — phần **deterministic** giữa LLM agent. Mục tiêu: 40% điểm (financial 20% + entities 20%) phải **chính xác tuyệt đối** vì so sánh timestamp và cộng tiền 2 chữ số thập phân — model 8B không đáng tin cho việc này. Code quyết định, không phải LLM.

### Cách triển khai

**Policy ladder** (`rules.py`): 6 rule đặt theo thứ tự ưu tiên, dừng ở rule khớp đầu tiên. Mỗi rule kiểm tra điều kiện trên facts đã structured sẵn (không để LLM suy luận raw text).

```
Rule 1: canceled_order_paid     → platform refund
Rule 2: unavailable_order_paid → platform refund
Rule 3: late_delivery_seller    → seller refund freight
Rule 4: late_delivery_logistics → logistics refund freight
Rule 5: valid_split_payment     → no refund
Rule 6: unsupported_late_claim  → no refund
```

**Finance calculator** (`finance.py`): `round(x, 2)` bắt buộc cho mọi phép toán tiền. Tổng item = sum(price), tổng freight = sum(freight_value), tổng payment = sum(payment_value). Refund logic phụ thuộc rule.

**Evidence builder** (`entities.py`, `evidence.py`): Dựng ID từ CSV data thật, không bịa. Cap 5/10/3/3/5. Sort ổn định (alphabetical) để deterministic.

**Verifier** (`verifier.py`): 3-tier check:
1. Schema: required fields, types, enum values
2. ID existence: verify every evidence_id exists in the actual CSV rows
3. Math: confidence ∈ [0,1], financial fields rounded to 2 dp, item+freight vs payment tolerance ≤ 0.10

### Input, output và contract

| Thành phần              | Mô tả                                  |
| ----------------------- | -------------------------------------- |
| Input                   | 3 domain findings (dict) từ tools gọi CSV |
| Output                  | `Verdict` (namedtuple): primary_issue, responsible_party, recommended_refund, action, root_cause_code, confidence |
| Module phụ thuộc        | `src/tools/order_tools.py`, `payment_tools.py`, `delivery_tools.py` |
| Module sử dụng output   | `src/policy/report.py` (build output JSON), `src/verifier.py` |
| Điều kiện lỗi cần xử lý | NaT timestamp (canceled orders): coi là "không có sự kiện", không so sánh. Order không có item row: totals = 0. |

### Cách xác minh

```bash
python scripts/dry_run.py
python scripts/audit.py
```

- **Kết quả mong đợi:** 50 output hợp lệ, audit PASSED, phân bố primary_issue cân bằng
- **Kết quả thực tế:** 50/50 PASSED, tổng refund 3429.64 BRL, phân bố 6 loại issue
- **Artifact/log:** `output/EC_001..050.json`, `logging/trace.jsonl`, `logging/metadata.json`
