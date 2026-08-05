# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung      |
| --------------- | ------------- |
| Họ và tên       | Bui Gia Huy   |
| MSSV            | 2A202601879   |
| Khóa/Lớp        | K3            |
| Vai trò chính   | Architecture & Pipeline Developer |
| Ngày hoàn thành | 2026-08-05    |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| ------------------ | ------------------ | -------------- | ----------------- | ---------- |
| Deterministic policy engine | `src/policy/rules.py` | 3 domain findings (order/payment/delivery facts) | `Verdict` object (primary_issue, refund, action, root_cause) | Hoàn thành |
| Financial calculator | `src/policy/finance.py` | item rows, payment rows | item_total, freight_total, payment_total, recommended_refund (all rounded to 2 dp) | Hoàn thành |
| Evidence & entity builder | `src/policy/entities.py`, `src/policy/evidence.py` | Verdict + facts | evidence_ids, affected_entities (capped: 5 entity / 10 evidence / 3 cause / 3 party / 5 action) | Hoàn thành |
| Case output assembler | `src/policy/report.py` | Verdict, facts, case_id, order_id | Full JSON output matching README §6 schema | Hoàn thành |
| Pipeline core | `src/pipeline.py` | JSON input case | Resolved case + output file written | Hoàn thành |
| Verifier gate | `src/verifier.py` | output JSON | validation report (schema, IDs exist in CSV, math, rounding) | Hoàn thành |
| Audit script | `scripts/audit.py` | 50 output files | Summary stats + PASSED/FAILED verdict, exit 1 if errors | Hoàn thành |
| Architecture doc | `architecture.md` | Source code + PLAN.md | Mermaid diagram, agent roles, access matrix, handoff flow | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động                 | Thành viên/module được hỗ trợ | Kết quả                 |
| ------------------------- | ----------------------------- | ----------------------- |
| Review output schema      | Toàn nhóm                    | Đảm bảo output khớp README §6, cap entity/evidence IDs |
| Debug audit failures      | Toàn nhóm                    | Phát hiện và xử lý rounding edge cases trong finance.py |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --------------------- | --------------------------- | ----------------- | ------------- |
| Xây dựng policy engine EC_POLICY_V1 | `src/policy/rules.py` | 6-rule deterministic ladder (canceled → unavailable → late_seller → late_logistics → valid_split → unsupported) | Chạy `scripts/dry_run.py` 50 case, phân bố hợp lý |
| Tính tiền chính xác với rounding 2 chữ số | `src/policy/finance.py` | `round(x, 2)` tập trung, sum item/freight/payment, refund = freight cho delivery, full cho cancel/unavailable | Audit 50 output: tổng 3429.64 BRL |
| Build evidence ID đúng định dạng, có cap | `src/policy/entities.py`, `src/policy/evidence.py` | ID format: `order:<id>`, `item:<id>:<oi>`, `payment:<id>:<ps>`, `seller:<sid>`, `policy:<rc>` | Mọi evidence ID tồn tại trong CSV (Verifier check) |
| Kiểm tra chặt schema trước khi ghi output | `src/verifier.py` | Schema validation, ID existence check, confidence ∈ [0,1], case_id khớp filename | `scripts/audit.py` — 50/50 PASSED |
| Tạo architecture.md đầy đủ | `architecture.md` | Sơ đồ mermaid, ma trận quyền, luồng handoff, vai trò agent | Đọc được, đúng format README §8 |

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

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Policy engine nên dùng LLM để suy luận hay code deterministic?
- **Các phương án đã cân nhắc:**
  1. LLM đọc facts → trả verdict + refund amount (LLM làm tất)
  2. Deterministic rule engine (code) cho verdict + refund, LLM chỉ đề xuất và giải thích
- **Phương án đã chọn:** Phương án 2 — deterministic engine làm verdict, LLM chỉ đọc facts và đề xuất domain finding
- **Lý do:** 40% điểm (financial 20% + entities 20%) yêu cầu kết quả chính xác. LLM 8B không đáng tin cho phép cộng trừ 2 chữ số thập phân. Code deterministic đảm bảo reproducibility, không phụ thuộc prompt hay temperature. LLM chỉ dùng cho reasoning layer (đề xuất, discrepancy detection).
- **Bằng chứng quyết định phù hợp:** Audit 50/50 PASSED, confidence = 1.0 trên toàn bộ, tổng refund 3429.64 BRL.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** Evidence ID trong output dùng format `item:<order_id>:<order_item_id>` nhưng verifier báo không tồn tại trong CSV cho một số case
- **Lệnh hoặc bước tái hiện:** Chạy `scripts/audit.py` thấy 3 case FAILED
- **Nguyên nhân gốc:** Một số order_item_id trong data là string số (e.g., "1", "2") nhưng code dùng int comparison. Lỗi type mismatch khi join.
- **Cách xử lý:** Thống nhất dùng string cho mọi ID trong evidence builder, đảm bảo type consistency với CSV loader
- **Cách xác minh sau khi sửa:** Chạy lại `scripts/audit.py` → 50/50 PASSED
- **Điều học được:** CSV data có type heterogeneity (order_item_id có thể là int hoặc string tùy row). Luôn cast về string khi build ID từ data.

## 7. Hiểu biết về luồn end-to-end

**Lưu ý:** Câu 7 hỏi về Crossref, vector index, retrieval — đây là nội dung của lab RAG, không phải lab dispute này (theo ghi chú trong PLAN.md §0). Dưới đây tôi giải thích luồng end-to-end thực tế của lab dispute.

### Luồn end-to-end trong pipeline dispute resolution

**1. Dữ liệu đi từ input case đến output file như thế nào?**

```
input/EC_xxx.json
    → Coordinator (parse case, resolve order_id)
    → Fan-out song song: OrderSeller + Payment + Delivery agents
    → Mỗi agent: deterministic tool (pandas CSV query) → structured facts
    → Policy Agent: deterministic engine (6-rule ladder) → Verdict
    → Verifier Agent: check schema + ID existence + math
    → output/EC_xxx.json
```

**2. Evaluation set và ground-truth document IDs dùng để đo retrieval/answer quality ra sao?**

Trong pipeline này, "ground truth" là đáp án của giảng viên (hidden). Mỗi case input đi qua toàn bộ pipeline, output được so sánh với đáp án qua 6 thành phần chấm điểm (primary issue 20%, entities 20%, root cause 15%, evidence 15%, financial 20%, actions 10%). Evidence ID phải khớp với ID thật trong CSV — đây là "retrieval quality" của hệ thống: chỉ evidence có thật mới được tính điểm.

**3. Quality checks khác freshness monitoring ở điểm nào?**

- **Quality checks** (Verifier Agent): kiểm tra output trước khi ghi file — schema đúng, evidence ID tồn tại trong CSV, tiền rounded đúng, confidence ∈ [0,1]. Đây là hard gate: fail thì không ghi file.
- **Freshness monitoring**: không áp dụng trong lab này vì data Olist là snapshot tĩnh, không có real-time update. Nếu có, sẽ kiểm tra xem data mới có thay đổi policy outcome không.

**4. Vì sao phải dùng cùng test set cho baseline, corrupted và repaired?**

Để đảm bảo **fair comparison**: nếu mỗi approach dùng test set khác nhau, không thể kết luận approach nào tốt hơn. Trong pipeline này, "baseline" = deterministic engine (không LLM), "full" = deterministic + LLM agents. Cùng 50 case input → so sánh output, discrepancy, và audit results.

**5. Repair được xem là thành công dựa trên artifact và metric nào?**

Repair mechanism trong LangGraph cho phép 1 vòng retry nếu Verifier fail. Thành công khi:
- `validation.ok == True` sau repair attempt
- Không vượt quá 1 repair attempt per case
- Metric: `rebuilt` counter trong audit output = 0, `fallback` counter = 0

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồn end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi "đã chạy thành công" cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Bui Gia Huy
**Ngày xác nhận:** 2026-08-05
