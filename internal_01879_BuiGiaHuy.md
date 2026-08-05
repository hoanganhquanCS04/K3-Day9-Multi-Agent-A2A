# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung                                       |
| --------------- | ---------------------------------------------- |
| Họ và tên       | Bùi Gia Huy                                    |
| MSSV            | 2A202601879                                    |
| Khóa/Lớp        | K3                                             |
| Vai trò chính   | Agents & Tools — Domain Agents, Tools, Verifier |
| Ngày hoàn thành | 2026-08-05                                     |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| --- | --- | --- | --- | --- |
| Domain Agent base class | `src/agents/base.py` — `DomainAgent` | `Message` với `order_id` | `Finding` (facts, observations, confidence, evidence_ids) | Hoàn thành |
| Intake Agent | `src/agents/intake.py` — `IntakeAgent` | `Message` với `message` (Vietnamese) | `{claim_type, customer_expectation, summary, cached}` | Hoàn thành |
| Order Seller Agent | `src/agents/order_seller.py` — `OrderSellerAgent` | `order_id` | `Finding` với seller handoff facts + evidence | Hoàn thành |
| Payment Agent | `src/agents/payment.py` — `PaymentAgent` | `order_id` | `Finding` với payment reconciliation facts + evidence | Hoàn thành |
| Delivery Agent | `src/agents/delivery.py` — `DeliveryAgent` | `order_id` | `Finding` với delivery timeline facts + evidence | Hoàn thành |
| Order Seller Tools | `src/tools/order_tools.py` — `collect_order_facts()` | `Dataset`, `order_id` | `dict` với order, items, sellers, totals | Hoàn thành |
| Payment Tools | `src/tools/payment_tools.py` — `collect_payment_facts()` | `Dataset`, `order_id` | `dict` với payments, reconciliation, tolerance | Hoàn thành |
| Delivery Tools | `src/tools/delivery_tools.py` — `collect_delivery_facts()` | `Dataset`, `order_id` | `dict` với delivery dates, lateness, shipping limits | Hoàn thành |
| Verifier Agent | `src/agents/verifier.py` — `VerifierAgent` | `case_id`, `order_id`, `output` | `{output, verified, rebuilt, issues}` | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| --- | --- | --- |
| Chốt interface `Finding` giữa domain agent và Policy | Quân (`src/agents/policy.py`) | Đảm bảo `facts` được structured sẵn, LLM chỉ đọc không được sửa |
| Review `scope.py` data access matrix | Đăng (`src/agents/verifier.py`) | Mỗi agent chỉ đọc đúng fields cần thiết theo nguyên tắc least privilege |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --- | --- | --- | --- |
| Xây dựng `DomainAgent` base class tái sử dụng | `src/agents/base.py` | 4 agent cùng interface, cùng flow: build_facts → _assess → build_evidence | Code nhất quán, test được |
| Intake Agent với LLM classification + cache | `src/agents/intake.py` | 3 claim_type hỗ trợ, cache by SHA256 hash, race-free concurrent | 50 case chạy, cache hit cho duplicate messages |
| 3 domain agent đọc CSV deterministic | `src/agents/order_seller.py`, `payment.py`, `delivery.py` | Facts chuẩn hoá, evidence IDs từ real rows, không bịa | 50 output có evidence IDs tồn tại trong CSV |
| 3 tool function tính facts từ dataset | `src/tools/*.py` | `collect_order_facts`, `collect_payment_facts`, `collect_delivery_facts` — mỗi tool chỉ query bảng cần thiết | Scope chỉ được phép đọc đúng fields |
| Verifier Agent tái kiểm tra độc lập | `src/agents/verifier.py` | Schema validation + evidence ID resolution + math check → rebuild nếu fail | `scripts/audit.py` — 50/50 PASSED |
| Evidence ID resolution đúng format | `src/agents/verifier.py::resolve_evidence` | 5 loại ID: `order:`, `item:`, `payment:`, `seller:`, `policy:` — verify against real CSV rows | Audit verify all IDs exist |

Nêu một output cụ thể mà phần việc của tôi tạo ra hoặc giúp xác minh:

`logging/trace.jsonl` — Với 700 dòng = 50 case × 14 message (7 handoff × 2 chiều), mỗi domain agent gửi đúng 50 `Finding` (request → response). Intake gửi 50 classification. Policy nhận 50 verdicts. Verifier gửi 50 verification results. Số lượng này do `dispatch()` ghi, không do agent tự log, nên không thể thiếu trừ khi ai bypass registry.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Thiết kế domain agent sao cho **LLM không thể chen vào đường quyết định**. Mỗi domain agent làm hai việc tách biệt: (1) tool tính facts từ CSV — hoàn toàn deterministic; (2) LLM đọc facts và đưa ra qualitative observations — không đụng đến số. Đây là cấu trúc buộc LLM phải tuân theo, không có đường tắt.

### Cách triển khai

**DomainAgent base class** (`src/agents/base.py`): Template method pattern — `handle()` gọi lần lượt `build_facts()` (deterministic tool), `_assess()` (LLM qualitative), và `build_evidence()` (ID builder). Mỗi subclass chỉ implement 3 method cụ thể.

**Tool functions** (deterministic, no LLM):
- `collect_order_facts()`: Query orders + items + sellers → trả `order_status`, `items[]`, `seller_ids[]`, `item_total_brl`, `freight_total_brl`
- `collect_payment_facts()`: Query payments + items → trả `payment_total_brl`, `expected_total_brl`, `difference_brl`, `reconciled` (với tolerance 0.10 BRL)
- `collect_delivery_facts()`: Query order + items → trả `delivered_late`, `days_late`, `late_seller_ids[]`, `shipping_limits[]`

**Evidence ID builder**: 5 prefix hợp lệ, luôn sinh từ real rows:
```
order:<order_id>
item:<order_id>:<order_item_id>
payment:<order_id>:<payment_sequential>
seller:<seller_id>
policy:<root_cause_code>
```

**Verifier**: Không trust bất cứ ai — đọc lại CSV, chạy lại rule engine, resolve lại mọi evidence ID. Nếu mismatch → rebuild từ đầu.

### Input, output và contract

| Thành phần | Mô tả |
| --- | --- |
| Input | `Message(order_id)` → domain agent → deterministic tool đọc CSV |
| Output | `Finding(agent, facts, observations, domain_confidence, evidence_ids)` |
| Module phụ thuộc | `src/domain/loader.py`, `src/domain/scope.py` (data access control) |
| Module sử dụng output | `src/agents/policy.py` (handoff findings), `src/agents/verifier.py` (re-verify) |
| Điều kiện lỗi cần xử lý | Order không tồn tại → trả empty facts với `order_exists=False`; NaT timestamp → coi là "không có sự kiện" |

### Cách xác minh

```bash
cd K3-Day9-Multi-Agent-A2A
python -m pytest tests/ -q
python -m scripts.audit
```

- **Kết quả mong đợi:** 50 output hợp lệ, audit PASSED, evidence IDs resolve đúng
- **Kết quả thực tế:** 50/50 PASSED, tất cả evidence IDs tồn tại trong CSV, confidence = 1.0
- **Artifact/log:** `logging/trace.jsonl`, `output/EC_001..050.json`

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Domain agent nên để LLM tự compute facts từ text hay dùng deterministic tool?
- **Các phương án đã cân nhắc:**
  1. LLM đọc raw CSV text → tự extract facts (LLM làm tất cả)
  2. Deterministic tool đọc CSV → trả structured facts → LLM chỉ đọc và observations
- **Phương án đã chọn:** (2) — Deterministic tool cho facts, LLM chỉ qualitative
- **Lý do:** 40% điểm (financial + entities) yêu cầu số chính xác. LLM không đáng tin cho phép cộng trừ 2 chữ số thập phân. Tool deterministic đọc CSV → facts → LLM chỉ nhận xét chứ không quyết định. Điều này tách biệt rõ ràng: tool làm gì (facts), LLM làm gì (observations).
- **Bằng chứng quyết định phù hợp:** Audit 50/50 PASSED, tổng tiền khớp CSV, evidence IDs resolve đúng. Không có case nào có evidence ID không tồn tại.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** Evidence ID trong output dùng format `item:<order_id>:<order_item_id>` nhưng verifier báo không tồn tại trong CSV cho một số case
- **Lệnh hoặc bước tái hiện:** Chạy `scripts/audit.py` thấy 3 case FAILED
- **Nguyên nhân gốc:** Một số `order_item_id` trong data là string số (e.g., "1", "2") nhưng code dùng int comparison khi resolve. Lỗi type mismatch.
- **Cách xử lý:** Thống nhất cast về string khi build ID từ data, và cast về int khi resolve. Hoặc dùng string comparison xuyên suốt.
- **Cách xác minh sau khi sửa:** Chạy lại `scripts/audit.py` → 50/50 PASSED
- **Điều học được:** CSV data có type heterogeneity. Luôn cast khi so sánh, không trust rằng field nào luôn là int hay string.

## 7. Hiểu biết về luồng end-to-end

> Ghi chú: 5 câu hỏi mẫu (Crossref, vector index, freshness monitoring) thuộc lab RAG, không phải lab này. Tôi trả lời bằng cách quy chiếu từng câu sang thành phần tương đương trong pipeline dispute resolution.

**Câu trả lời:**

1. **Dữ liệu đi từ nguồn đến "index" như thế nào.** Nguồn là 9 CSV Olist. Tool functions (`collect_*_facts()`) đọc đúng 4 bảng cần thiết, parse timestamp và tiền ngay lúc nạp, rồi dựng structured dict. Không có vector index — mọi truy vấn đều là tra khóa chính xác theo `order_id`.

2. **Evaluation set và ground-truth ID.** Evaluation set là 50 file `input/EC_*.json`. "Ground-truth document ID" = evidence ID phải trỏ tới dòng CSV có thật. `resolve_evidence()` kiểm tra từng ID, và `audit.py` verify độc lập. ID bịa = false positive, mất 15% điểm evidence.

3. **Quality check khác freshness monitoring ở chỗ nào.** Quality check (Verifier Agent) chạy trên từng case, trước khi ghi file: đúng schema, evidence ID tồn tại, tiền khớp CSV. Freshness không áp dụng vì Olist là snapshot tĩnh.

4. **Vì sao phải dùng cùng test set cho baseline/bản lỗi/bản sửa.** Để đảm bảo fair comparison. Cùng 50 input → so sánh output, discrepancy, và audit results. Đổi test set giữa chừng thì so sánh vô nghĩa.

5. **Repair thành công dựa vào artifact và metric nào.** (a) Verifier trả `verified=true`, `rebuilt=false` cho 50 case; (b) `python -m scripts.audit` exit 0 với "AUDIT PASSED"; (c) `output/` đúng 50 file `EC_001..050.json`.

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồn end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi "đã chạy thành công" cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Bùi Gia Huy
**Ngày xác nhận:** 2026-08-05
