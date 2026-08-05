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
