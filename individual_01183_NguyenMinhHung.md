# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung                                                        |
| --------------- | --------------------------------------------------------------- |
| Họ và tên       | Nguyễn Minh Hùng                                                |
| MSSV            | 2A202601183                                                     |
| Khóa/Lớp        | K3                                                              |
| Vai trò chính   | Business Rules & Money (Rule Engine, Money Arithmetic, Policy Arbiter) |
| Ngày hoàn thành | 2026-08-05                                                      |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| --- | --- | --- | --- | --- |
| Deterministic Rule Engine | `src/domain/rules.py` — `apply_policy`, `CaseFacts`, `RuleOutcome` | `CaseFacts` từ domain findings | `RuleOutcome` (issue, status, causes, parties, refund, actions) | Hoàn thành |
| Money Arithmetic Module | `src/domain/money.py` — `to_money`, `money_sum`, `as_float`, `SPLIT_TOLERANCE` | Chuỗi/Số tiền | `Decimal` tròn 2 chữ số thập phân, JSON-safe float | Hoàn thành |
| Policy Ladder & Finance Arbiter | `src/policy/rules.py`, `src/policy/finance.py` — `apply_policy`, `build_financial_resolution` | `order_facts`, `payment_facts`, `delivery_facts` | `Verdict`, `financial_resolution` dict | Hoàn thành |
| Policy Agent (A2A Node) | `src/agents/policy.py` — `PolicyAgent.handle`, `compute_confidence` | `Message` chứa `findings` từ 3 domain agents | Result dict chứa `output`, `conflict`, `rule_issue`, `llm_issue` | Hoàn thành |
| Unit Tests sở hữu | `tests/test_rules.py`, `tests/test_money.py`, `tests/test_policy.py` | Fixture facts & synthetic inputs | 20/20 test core rules & money passed 100% | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| --- | --- | --- |
| Thống nhất schema `CaseFacts` & `Finding` | Đức (`src/domain/facts.py`) & Huy (`src/agents/base.py`) | Chốt cấu trúc dữ liệu facts đồng nhất giữa Data Loader, Domain Agents và Policy Engine |
| Phối hợp giao thức arbitration & retry logic | Quân (`src/agents/coordinator.py`) | Xây dựng cơ chế 1-retry khi LLM bất đồng ý kiến với Rule Engine, đảm bảo Ground Truth của Rule Engine luôn là chốt chặn cuối cùng |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --- | --- | --- | --- |
| Cài đặt 6 primary issue theo thứ tự load-bearing | `src/domain/rules.py::apply_policy` | Bảng quyết định 100% deterministic cho cả 50 case | `pytest tests/test_rules.py -q` → 14 passed |
| Triển khai chuẩn hóa tính toán tiền tệ | `src/domain/money.py` | Không bị trôi số float, sai số đối chiếu split payment ≤ 0.10 BRL | `pytest tests/test_money.py -q` → 6 passed |
| Xây dựng Policy Arbiter trong luồng Multi-Agent A2A | `src/agents/policy.py::PolicyAgent` | Kết hợp Ground Truth từ Rule Engine và kiểm tra sự đồng thuận của LLM | `pytest tests/test_policy.py` |
| Phân định chính xác trách nhiệm seller vs logistics | `src/domain/rules.py` (Rule #3 & Rule #4) | Không quy nhầm lỗi giao muộn cho carrier khi seller trễ handoff | `test_late_with_seller_handoff_refunds_freight`, `test_late_without_seller_handoff_blames_logistics` |

Nêu một output cụ thể mà phần việc của tôi tạo ra hoặc giúp xác minh:

`src/domain/rules.py` và `src/domain/money.py` là trái tim quyết định tài chính của toàn bộ hệ thống. Toàn bộ 50 case trong `output/` có tổng tiền hoàn đề xuất **3429.64 BRL** và phân bổ 6 primary issue đạt độ chính xác tuyệt đối nhờ Rule Engine thuần (đã qua kiểm chứng độc lập bởi `scripts/dry_run.py` và `scripts/audit.py`). Mọi phép tính tiền tệ đều được bảo chứng ở mức `Decimal` chính xác đến từng xu (0.01 BRL), loại bỏ hoàn toàn rủi ro suy diễn sai tiền hoặc hallucination từ LLM.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Trong bài toán E-commerce Dispute Resolution:
1. LLM có tính chất ngẫu nhiên (non-deterministic) và dễ bị suy diễn sai luật hoặc hallucinate số tiền hoàn tệ (refund BRL).
2. Phép tính số thực (`float`) trong Python dễ bị trôi sai số thập phân (floating-point precision drift), dẫn đến việc đối chiếu thanh toán bị lệch ranh giới tolerance 0.10 BRL.
3. Thứ tự ưu tiên xử lý tranh chấp phải cực kỳ chặt chẽ: ví dụ, đơn hàng bị hủy (`canceled`) phải được hoàn 100% tiền thanh toán trước khi xét đến việc vận chuyển trễ.

### Cách triển khai

**1. Chuẩn hóa toán tiền tệ (`src/domain/money.py`):**
Cấm sử dụng phép tính `float` trực tiếp. Tất cả số tiền được ép về `Decimal` với `ROUND_HALF_UP` 2 chữ số thập phân (`Decimal("0.01")`). Hàm `money_sum` duy trì tính chính xác tuyệt đối khi cộng dồn các dòng thanh toán split-payment. Đặt ngưỡng `SPLIT_TOLERANCE = Decimal("0.10")` BRL cho đối chiếu thanh toán.

**2. Bảng quyết định deterministic (`src/domain/rules.py` & `src/policy/rules.py`):**
Thứ tự đánh giá (Branch Order) là **load-bearing** (có tính quyết định kiến trúc):
- **Rule 1 (`canceled_order_paid`)**: Đơn bị `canceled` và `payment_total > 0` → Hoàn 100% `payment_total`, quy trách nhiệm `platform`.
- **Rule 2 (`unavailable_order_paid`)**: Đơn bị `unavailable` và `payment_total > 0` → Hoàn 100% `payment_total`, quy trách nhiệm `platform`.
- **Rule 3 (`late_delivery_seller`)**: Đơn giao muộn (`late_delivery == True`) VÀ seller trễ hạn handoff (`seller_handoff_late == True`) → Hoàn phí vận chuyển (`freight_total`), quy trách nhiệm seller vi phạm.
- **Rule 4 (`late_delivery_logistics`)**: Đơn giao muộn nhưng seller giao đúng hạn → Hoàn phí vận chuyển (`freight_total`), quy trách nhiệm đơn vị vận chuyển (`LOGISTICS_PROVIDER`).
- **Rule 5 (`valid_split_payment`)**: Đơn giao đúng hạn, có ≥ 2 dòng thanh toán và tổng tiền thanh toán khớp với tổng tiền hàng + cước trong khoảng ±0.10 BRL → Không hoàn tiền (`no_action`), giải thích split payment hợp lệ.
- **Rule 6 (`unsupported_late_claim`)**: Đơn giao đúng hạn (`late_delivery == False`) → Từ chối yêu cầu hoàn tiền (`no_action`).

**3. Tích hợp PolicyAgent trong A2A Protocol (`src/agents/policy.py`):**
`PolicyAgent` nhận `findings` từ 3 domain agents (`order_seller`, `payment`, `delivery`). Nó chạy Rule Engine để lấy Ground Truth Verdict. Sau đó, nếu có LLM client, nó sẽ hỏi LLM để kiểm tra sự nhất quán. Nếu LLM đưa ra kết quả bất đồng (`conflict`), PolicyAgent kích hoạt cơ chế 1-retry truyền thông tin phản hồi chứa verdict của Rule Engine. Nếu LLM vẫn không đồng ý hoặc bị lỗi/không có API key, kết quả từ Rule Engine sẽ tự động ghi đè bảo vệ tính đúng đắn (Ground Truth Override).

### Input, output và contract

| Thành phần | Mô tả |
| --- | --- |
| Input | `CaseFacts` / `order_facts`, `payment_facts`, `delivery_facts` gom từ 3 domain agent |
| Output | `RuleOutcome` / `Verdict` (primary_issue, case_status, root_causes, responsible_parties, refund, actions) |
| Module phụ thuộc | `src/domain/money.py`, `src/config.py` |
| Module sử dụng output | `src/agents/policy.py`, `src/agents/verifier.py`, `src/verifier.py`, `scripts/dry_run.py`, `scripts/audit.py` |
| Điều kiện lỗi cần xử lý | Dữ liệu thiếu mốc thời gian delivery; `payment_total` trôi lẻ xu; đơn canceled nhưng bị seller ngâm hàng |

### Cách xác minh

```bash
.venv/Scripts/python.exe -m pytest tests/test_rules.py tests/test_money.py -v
```

- **Kết quả mong đợi:** 20/20 test pass 100%.
- **Kết quả thực tế:** 20 passed in 0.05s (14 test rules, 6 test money).
- **Artifact/log:** Kết quả đối soát từ `scripts/audit.py` báo `AUDIT PASSED`.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Lựa chọn vai trò của LLM trong việc đưa ra quyết định tranh chấp (Dispute Resolution Decision): Nên để LLM làm trọng tài chính tự suy luận issue/tiền refund, hay dùng Deterministic Rule Engine làm trọng tài Ground Truth?
- **Các phương án đã cân nhắc:**
  1. *LLM-First Arbitration*: Gửi toàn bộ observations và facts vào prompt của LLM, để LLM trả về `primary_issue` và `recommended_refund_brl`.
  2. *Deterministic Rule Engine với LLM Validation*: Dùng Rule Engine làm Ground Truth quyết định issue và refund; LLM chỉ đóng vai trò phân tích thêm reasoning hoặc phản biện. Nếu LLM bất đồng, cho retry 1 lần; nếu vẫn lệch thì lấy kết quả của Rule Engine.
- **Phương án đã chọn:** Phương án (2) — Deterministic Rule Engine với LLM Validation.
- **Lý do:** Tranh chấp thương mại điện tử và số tiền hoàn trả đòi hỏi tính pháp lý và chính xác tuyệt đối 100%. LLM có nguy cơ bị hallucination (bịa ra số tiền hoàn hoặc nhầm lẫn giữa carrier delay và seller delay). Việc đặt Rule Engine làm Ground Truth đảm bảo hệ thống tuyệt đối tuân thủ `EC_POLICY_V1` và chuẩn mực kế toán tài chính.
- **Bằng chứng quyết định phù hợp:** 50/50 case chạy qua `scripts/dry_run.py` và `scripts/audit.py` đạt kết quả chính xác 100%, không xảy ra bất kỳ lỗi vi phạm quy tắc tài chính hay sai phân bổ primary issue nào.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:**
  - Trong quá trình phát triển ban đầu, case EC_001 bị tính toán `payment_total` ra `131.94000000000003` khi cộng chuỗi số thực bằng `float`, làm câu lệnh kiểm tra `reconciled` trong split-payment bị đứt ranh giới tolerance `0.10` BRL.
  - Case EC_008 (đơn hàng bị `canceled` nhưng seller cũng quá hạn `shipping_limit_date`) nếu xếp nhánh kiểm tra `seller_handoff_late` lên trước sẽ đưa ra `primary_issue = late_delivery_seller` và chỉ hoàn tiền phí vận chuyển (`freight_total`), thay vì hoàn toàn bộ tiền mua hàng (`payment_total`).
- **Lệnh hoặc bước tái hiện:** Chạy unit test `test_canceled_beats_late_seller_the_ec008_boundary` và `test_money_sum_has_no_float_drift`.
- **Nguyên nhân gốc:** Trôi số floating point trong Python và sai lệch thứ tự ưu tiên các quy tắc (branch priority order) trong decision table.
- **Cách xử lý:**
  1. Viết module `src/domain/money.py` dùng `Decimal` ép kiểu `ROUND_HALF_UP` 2 chữ số thập phân cho mọi phép tính tiền.
  2. Cập nhật thứ tự nhánh trong `src/domain/rules.py` và `src/policy/rules.py`: Đưa kiểm tra `canceled` và `unavailable` lên hai vị trí đầu tiên (Rule 1 & Rule 2) trước các quy tắc giao hàng muộn.
- **Cách xác minh sau khi sửa:** Chạy `pytest tests/test_rules.py tests/test_money.py -q` → 20/20 passed.
- **Điều học được:** Trong các ứng dụng xử lý tài chính & quy tắc kinh doanh (Business Rules Engine), bắt buộc phải tách biệt hoàn toàn phần tính toán deterministic khỏi LLM và phải sử dụng kiểu dữ liệu Decimal chính xác thay cho float.

## 7. Hiểu biết về luồng end-to-end

1. **Dữ liệu đi từ nguồn đến "index" như thế nào:** Nguồn dữ liệu gồm 9 file CSV của Olist. `src/domain/loader.py` nạp dữ liệu từ các bảng `orders`, `order_items`, `order_payments`, `sellers`. Dữ liệu được index dưới dạng dictionary theo `order_id` / `seller_id` trong bộ nhớ RAM để đảm bảo truy xuất O(1) phục vụ tính toán `CaseFacts`.
2. **Evaluation set và ground-truth ID:** Evaluation set là 50 file JSON trong `input/EC_001..050.json`. Ground-truth IDs là các mã thực thể (`order:`, `item:`, `payment:`, `seller:`, `policy:`) được trích xuất trực tiếp từ các dòng CSV thực tế. Verifier và Audit script sẽ kiểm tra độ tồn tại thực tế của các ID này để chống hiện tượng bịa ID.
3. **Quality check khác freshness monitoring ở chỗ nào:** Quality check (thực hiện bởi `VerifierAgent` và `scripts/audit.py`) tập trung kiểm tra tính hợp lệ về mặt cấu trúc, ràng buộc schema, tính đúng đắn của phép cộng tiền và sự khớp của `case_status` với khoản refund. Freshness monitoring quản lý việc đảm bảo các artifacts (`trace.jsonl`, `metadata.json`) luôn phản ánh lượt chạy mới nhất của hệ thống thông qua cơ chế truncate log mỗi khi khởi chạy pipeline.
4. **Vì sao phải dùng cùng một test set cho baseline / bản lỗi / bản sửa:** Giữ nguyên 50 case input cố định giúp tạo ra môi trường đối chứng khoa học (controlled testbed). Bất kỳ sự thay đổi nào về kết quả refund hay phân bổ `primary_issue` đều phản ánh chính xác sự thay đổi trong code thuật toán/rule engine chứ không phải do sự biến động của dữ liệu đầu vào.
5. **Repair thành công dựa vào artifact và metric nào:** Repair được đánh giá thành công khi: (a) `VerifierAgent` trả về `verified = True` cho 50/50 case; (b) `scripts/audit.py` chạy qua 50 file JSON trong `output/` báo `AUDIT PASSED` (khớp 100% số tiền từ CSV); (c) Mọi `evidence_id` trong output đều giải mã được về dòng tương ứng trong CSV.

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi “đã chạy thành công” cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Nguyễn Minh Hùng
**Ngày xác nhận:** 2026-08-05
