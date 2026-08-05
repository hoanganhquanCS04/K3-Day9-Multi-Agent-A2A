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
