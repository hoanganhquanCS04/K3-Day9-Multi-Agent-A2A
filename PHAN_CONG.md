# Bảng phân công — K3 Day 09: Multi-Agent E-commerce Dispute Resolution (Olist)

## 1. Danh sách nhóm

| # | Họ và tên | MHV | Vai trò |
|---|---|---|---|
| 1 | Nguyễn Huy Đức | 2A202601097 | Data & Domain Facts |
| 2 | Nguyễn Minh Hùng | 2A202601183 | Business Rules & Money |
| 3 | Bùi Gia Huy | 2A202601879 | Agents & Tools |
| 4 | Hoàng Anh Quân | 2A202601875 | Orchestration & LLM (Team lead) |
| 5 | Phạm Hải Đăng | 2A202601367 | Output, Verify & Ops |

## 2. Phân công chi tiết

| # | Người phụ trách | Module | Việc cụ thể | Test sở hữu | Deliverable |
|---|---|---|---|---|---|
| 1 | **Nguyễn Huy Đức**<br>2A202601097 | `src/data/`, `src/domain/loader.py`, `facts.py`, `scope.py` | Load 9 file CSV Olist; join theo `order_id` / `customer_id` / `product_id` / `seller_id`; dựng `OrderFacts` (timestamps, items, sellers, payments); cache & tối ưu tốc độ đọc | `test_loader`, `test_facts`, `test_scope` | Lớp truy xuất dữ liệu ổn định cho mọi agent |
| 2 | **Nguyễn Minh Hùng**<br>2A202601183 | `src/domain/rules.py`, `money.py`, `src/policy/` | Cài 6 primary issue theo đúng thứ tự ưu tiên; map root-cause code; tính refund (tổng payment / tổng freight); làm tròn 2 chữ số; đối chiếu payment với sai số 0.10 BRL | `test_rules`, `test_money`, `test_policy` | Engine quyết định issue + responsible party + refund + action |
| 3 | **Bùi Gia Huy**<br>2A202601879 | `src/agents/` (intake, order_seller, delivery, payment, policy), `src/tools/` | Viết từng domain agent và tool tương ứng; mỗi agent chỉ đọc domain của mình và trả về evidence đã chuẩn hoá | `test_domain_agents`, `test_intake` | Các agent domain chạy độc lập, có tool riêng |
| 4 | **Hoàng Anh Quân**<br>2A202601875 | `src/graph/`, `src/a2a/`, `src/llm/`, `src/agents/coordinator.py` | Dựng graph node/state; handoff A2A (card, message, registry, trace); LLM client + schema có structured output; coordinator tổng hợp bằng chứng ra kết luận cuối. Kiêm review PR & chốt interface giữa các nhóm | `test_a2a`, `test_coordinator`, `test_llm_client` | Luồng multi-agent end-to-end + trace đầy đủ |
| 5 | **Phạm Hải Đăng**<br>2A202601367 | `src/verifier.py`, `artifacts.py`, `src/domain/evidence.py`, `scripts/`, `run_all.py` | Validate output schema; chặn evidence ID bịa (`order:` / `item:` / `payment:` / `seller:` / `policy:`); chạy 50 case ra `output/`; `audit.py` + `dry_run.py`; logging; đóng gói `output.zip`; cập nhật README & architecture | `test_verifier`, `test_evidence`, `test_output_contract`, `test_artifacts` | 50 file JSON hợp lệ + báo cáo audit |

## 3. Thứ tự phụ thuộc & tiến độ

```
Đức (1) ──> Hùng (2) ──> Huy (3) ──> Quân (4) ──> Đăng (5)
```

| Giai đoạn | Người làm chính | Kết quả cần có |
|---|---|---|
| Ngày 1 | Đức, Hùng | Loader chạy được + rule engine pass unit test |
| Ngày 2 | Huy, Quân (song song) | Agent domain + graph/A2A ghép được 1 case mẫu (EC_001) |
| Ngày 3 | Đăng (Quân review) | Chạy đủ 50 case, verifier pass 100%, nộp `output.zip` |

## 4. Interface cần chốt sớm để chạy song song

| Interface | Giữa ai với ai | Nội dung |
|---|---|---|
| Schema `OrderFacts` | Đức ↔ Hùng, Huy | Tên field + kiểu dữ liệu của bundle facts một order |
| Chữ ký hàm rule | Hùng ↔ Quân | Trả về `(primary_issue, responsible_party, refund_amount, action, ranked_causes)` |
| Format evidence ID | Huy ↔ Đăng | 5 dạng ID hợp lệ, sinh trực tiếp từ CSV, không suy diễn |

## 5. Quy ước làm việc chung

- Mỗi người chỉ commit trong module được giao; đụng file ngoài phạm vi phải báo team lead.
- Mọi PR phải pass `pytest` trước khi merge.
- Không hard-code kết quả theo case; không tạo evidence không tồn tại trong CSV.
- Mỗi thành viên nộp thêm file `individual_<5 số cuối MHV>_<HoVaTen>.md` mô tả phần việc của mình.
