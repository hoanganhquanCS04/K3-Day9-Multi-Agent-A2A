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
