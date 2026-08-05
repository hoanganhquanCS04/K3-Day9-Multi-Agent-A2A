## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --------------------- | --------------------------- | ----------------- | ------------- |
| Xây dựng policy engine EC_POLICY_V1 | `src/policy/rules.py` | 6-rule deterministic ladder (canceled → unavailable → late_seller → late_logistics → valid_split → unsupported) | Chạy `scripts/dry_run.py` 50 case, phân bố hợp lý |
| Tính tiền chính xác với rounding 2 chữ số | `src/policy/finance.py` | `round(x, 2)` tập trung, sum item/freight/payment, refund = freight cho delivery, full cho cancel/unavailable | Audit 50 output: tổng 3429.64 BRL |
| Build evidence ID đúng định dạng, có cap | `src/policy/entities.py`, `src/policy/evidence.py` | ID format: `order:<id>`, `item:<id>:<oi>`, `payment:<id>:<ps>`, `seller:<sid>`, `policy:<rc>` | Mọi evidence ID tồn tại trong CSV (Verifier check) |
| Kiểm tra chặt schema trước khi ghi output | `src/verifier.py` | Schema validation, ID existence check, confidence ∈ [0,1], case_id khớp filename | `scripts/audit.py` — 50/50 PASSED |
| Tạo architecture.md đầy đủ | `architecture.md` | Sơ đồ mermaid, ma trận quyền, luồng handoff, vai trò agent | Đọc được, đúng format README §8 |
