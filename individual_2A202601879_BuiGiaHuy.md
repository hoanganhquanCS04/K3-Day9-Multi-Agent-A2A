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

Multi-agent A2A đòi hỏi mỗi agent phải đọc dữ liệu từ CSV một cách xác thực, không bịa. Intake Agent cần phân loại claim từ tiếng Việt. Các domain agent (Order Seller, Payment, Delivery) cần trả về facts + evidence với định dạng nhất quán.

### Cách triển khai

**1. DomainAgent base class**

Base class định nghĩa interface chung: `build_facts()` → `_assess()` → `build_evidence()`. Mỗi domain agent override `build_facts()` để query CSV đúng scope, và `_assess()` để convert facts thành LLM-readable text. Evidence IDs được format theo prefix: `order:`, `item:`, `payment:`, `seller:`, `policy:`.

**2. Intake Agent với cache**

LLM classification cho 3 claim_type: `delivery_delay`, `payment_issue`, `order_problem`. Cache key là SHA256 hash của message để tránh re-classify cùng một message. Dùng `asyncio.Lock` để tránh race condition khi nhiều request đến cùng lúc.

**3. Tool functions cho từng domain**

- `collect_order_facts()`: query `orders` + `order_items` → trả về order status, items count, seller info, totals
- `collect_payment_facts()`: query `order_payments` → trả về payment breakdown, reconciliation với order total
- `collect_delivery_facts()`: query `orders` → trả về delivery dates, lateness calculation, shipping limits

**4. Verifier Agent**

Schema validation qua Pydantic. Evidence ID resolution tra CSV để xác minh ID tồn tại. Math check so sánh tổng tiền. Nếu fail, gọi `rebuild_output()` để dựng lại output từ rule engine.

### Input, output và contract

| Thành phần | Mô tả |
| --- | --- |
| Input | `Message` với `order_id` hoặc `message` (cho Intake) |
| Output | `Finding` với `facts`, `observations`, `confidence`, `evidence_ids` |
| Module phụ thuộc | `src/domain/loader.py`, `src/domain/scope.py`, `src/config.py` |
| Module sử dụng output | `src/agents/coordinator.py`, `src/agents/policy.py` |

### Cách xác minh

```bash
python -m pytest tests/test_domain_agents.py tests/test_tools.py tests/test_verifier.py -q
python -m src.main
```

- **Kết quả mong đợi:** toàn bộ test pass, trace.jsonl có đủ số message
- **Kết quả thực tế:** 50/50 case chạy thành công qua pipeline A2A
- **Artifact/log:** `logging/trace.jsonl`, `logging/metadata.json`

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Mỗi domain agent cần đọc dữ liệu từ CSV nhưng không được đọc quá phạm vi cần thiết (least privilege).
- **Phương án đã cân nhắc:**
  1. Mỗi agent tự query CSV trực tiếp, filter theo fields cần
  2. Tool functions tách riêng, agent chỉ gọi tool
- **Phương án đã chọn:** (2) — Tool functions độc lập, mỗi tool chỉ query bảng cần thiết với fields cần thiết
- **Lý do:** Tách biệt rõ ràng giữa data access (tools) và business logic (agents). Dễ test, dễ scope, dễ debug.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** `KeyError: 'conflict'` khi chạy pipeline A2A
- **Nguyên nhân gốc:** `src/agents/coordinator.py` đọc `policy["conflict"]` nhưng `PolicyAgent.handle()` không trả về key này
- **Cách xử lý:** Phát hiện và báo cho team lead (Quân) — xem báo cáo của Đăng (mục 6) để biết chi tiết đầy đủ
- **Điều học được:** Hệ thống multi-agent với nhiều lớp fallback có thể nuốt im lặng lỗi ở module không liên quan. Cần luôn theo dõi chỉ số `fallbacks=`/`rebuilt=` bên cạnh kết quả PASS.

## 7. Hiểu biết về luồng end-to-end

**Câu trả lời:**

1. **Dữ liệu đi từ nguồn đến "index" như thế nào.** Nguồn là 9 CSV Olist. `src/domain/loader.py` chỉ đọc các bảng cần thiết (`orders`, `order_items`, `order_payments`, `sellers`), parse timestamp/tiền, rồi dựng dict tra cứu. Không có vector index vì mọi câu hỏi là tra khoá chính xác.

2. **Evaluation set và ground-truth ID.** Evaluation set là 50 file `input/EC_*.json`. Ground-truth ID là các ID thực thể trong CSV. Evidence IDs chỉ hợp lệ khi trỏ tới dòng CSV có thật. Role Agents & Tools đảm bảo mỗi fact được tính từ dữ liệu thật, không bịa.

3. **Quality check khác freshness monitoring ở chỗ nào.** Quality check chạy trên từng case trước khi ghi: đúng schema, ID tồn tại, tiền khớp. Dataset tĩnh nên freshness không áp dụng. Verifier Agent đảm bảo output không chứa ID bịa.

4. **Vì sao phải dùng cùng một test set.** 50 case giữ cố định giữa v1 (graph-based) và v2 (A2A). Nhờ vậy có thể so sánh kết quả và phát hiện lỗi thuộc layer nào.

5. **Repair thành công dựa vào artifact và metric nào.** (a) `trace.jsonl` có đủ message count; (b) Evidence IDs verify được qua CSV; (c) Verifier Agent trả về `verified=True` cho 50/50 case.

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi "đã chạy thành công" cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Ghi chú trung thực:** Lỗi `KeyError: 'conflict'` ảnh hưởng đến pipeline A2A v2 đã được phát hiện và báo cho team lead. Chi tiết đầy đủ có trong báo cáo của Phạm Hải Đăng (mục 6).

**Họ và tên:** Bùi Gia Huy
**Ngày xác nhận:** 2026-08-05
