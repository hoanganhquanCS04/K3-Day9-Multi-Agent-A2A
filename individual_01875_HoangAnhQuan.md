# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung                                       |
| --------------- | ---------------------------------------------- |
| Họ và tên       | Hoàng Anh Quân                                 |
| MSSV            | 2A202601875                                    |
| Khóa/Lớp        | K3                                             |
| Vai trò chính   | Team lead — A2A protocol, Coordinator, Runner  |
| Ngày hoàn thành | 2026-08-05                                     |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| --- | --- | --- | --- | --- |
| A2A message envelope | `src/a2a/message.py` — `Message`, `new_message` | task_id, from/to agent, role, payload | Envelope pydantic bất biến | Hoàn thành |
| Agent registry & dispatch | `src/a2a/registry.py` — `AgentRegistry.dispatch()` | `Message` request | `Message` response/error + 2 dòng trace | Hoàn thành |
| Agent card | `src/a2a/card.py` — `AgentCard` | Khai báo tĩnh trong từng agent | Metadata sinh `architecture.md` | Hoàn thành |
| Trace writer | `src/a2a/trace.py` — `TraceWriter.write/close` | `Message` | `logging/trace.jsonl` (truncate mỗi lượt) | Hoàn thành |
| Coordinator Agent | `src/agents/coordinator.py` — `Coordinator.handle` | `{'case': <input JSON>}` | `{output, claim_type, conflict, verified, rebuilt, issues}` | Hoàn thành |
| Runner 50 case | `src/main.py` — `run_all`, `write_outputs`, `_run` | `input/EC_001..050.json` | 50 file `output/`, `logging/*` | Hoàn thành |
| Artifact generator | `src/artifacts.py` — `render_architecture`, `build_metadata` | Danh sách `AgentCard` sống | `architecture.md`, `metadata.json` | Hoàn thành |
| Bản kế hoạch | `PLAN.md` | Đề bài README | Task breakdown 6 phase + bảng rủi ro | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| --- | --- | --- |
| Review contract `Finding` giữa domain agent và Policy | Đức (`src/agents/policy.py`) | Chốt `parts = findings[name]["facts"]` — Policy chỉ đọc `facts`, không đọc `observations`, nên LLM không chen được vào đường quyết định |
| Chuyển pipeline LangGraph (v1) sang A2A (v2) | Đăng (`src/llm/*`) | Adapter đồng bộ cũ được giữ lại ở `src/llm/sync_client.py`, không xoá, để bản v1 trong `src/graph/` vẫn chạy được làm baseline đối chiếu |
| Gộp nhánh `feat/multi-agent-dispute-resolution` và `huyduc` về `main` | Cả nhóm | Repo một nhánh chính, không mất commit của ai |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --- | --- | --- | --- |
| Ép mọi handoff đi qua đúng một đường `dispatch()` | `src/a2a/registry.py` | 700 dòng trace, 14 message/case, 350 request + 350 response cân bằng tuyệt đối | Đếm trực tiếp trên `logging/trace.jsonl` |
| Fan-out 3 domain agent song song + fan-in về Policy | `Coordinator.handle` (`asyncio.gather`) | 150 `Finding` cho 50 case | Cặp `(coordinator, order_seller/payment/delivery)` mỗi cặp đúng 50 dòng trace |
| Chạy 50 case với concurrency 10 | `src/main.py::run_all` | 50 file output, 0 error envelope | `logging/metadata.json`: `elapsed_seconds = 86.17`, `cases = 50` |
| Sinh `architecture.md` từ agent card sống | `src/artifacts.py::render_architecture` | Tài liệu kiến trúc không thể lệch khỏi code | `pytest tests/test_artifacts.py -q` → 10 passed |
| Gate an toàn: case lỗi vẫn có output | `src/main.py::run_all` (except → `rebuild_output`) | `fallbacks = 0` ở lượt chạy ghi trace | In ra ở cuối `python -m src.main` |

Nêu một output cụ thể mà phần việc của tôi tạo ra hoặc giúp xác minh:

`logging/trace.jsonl` — 700 dòng JSONL của lượt chạy mới nhất. Vì `dispatch()` là con đường duy nhất agent gọi được nhau, và bản thân `dispatch()` ghi trace cả chiều đi lẫn chiều về, nên file này đầy đủ **do cấu trúc** chứ không do ai nhớ gọi log. Kiểm chứng được bằng số học: 50 case × 7 lượt trao đổi × 2 chiều = 700 dòng, và số `role=request` bằng đúng số `role=response` (350/350), `role=error` = 0.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Đề bài nói rõ: "không có điểm cho việc chỉ đặt tên nhiều agent nhưng toàn bộ xử lý nằm trong một prompt duy nhất". Vậy phải chứng minh được hệ thống thật sự có **phân công — handoff — kiểm chứng**. Vấn đề của tôi không phải là nghiệp vụ tranh chấp, mà là: làm sao để việc phân công đó không thể bị lách, và làm sao để bằng chứng handoff là hệ quả tất yếu của kiến trúc chứ không phải một file log viết tay cho đẹp.

### Cách triển khai

Ba quyết định khoá chặt vào nhau:

1. **Agent không giữ tham chiếu tới agent khác.** `Coordinator` chỉ giữ `AgentRegistry`. Muốn nói chuyện với `payment` thì phải dựng một `Message` và gọi `registry.dispatch(msg)`. Không có đường tắt gọi `payment_agent.handle(...)` trực tiếp, vì Coordinator không có object đó.
2. **`dispatch()` ghi trace trước khi gọi và sau khi nhận.** Trace do đó không thể thiếu message nào — trừ khi có người bypass registry, mà điều đó lại bị (1) chặn.
3. **Error là một envelope, không phải exception xuyên qua hệ thống.** Agent nào ném exception thì `dispatch()` bọc lại thành `Message(role="error", payload={"error": ...})` và vẫn ghi trace. Coordinator gặp error envelope thì `_unwrap` raise lên trên — nó **không tự bịa kết quả**, vì `data_scope=[]` nghĩa là nó không đọc được CSV, nên không có tư cách dựng lại một câu trả lời đáng tin. Trách nhiệm đó nằm ở `run_all`, nơi có `verifier_scope` đầy đủ và gọi được `rebuild_output`.

Về concurrency: mỗi case là một task `asyncio`, chặn bởi `Semaphore(10)`. Trong một case, ba domain agent chạy bằng `asyncio.gather`, còn intake → domain → policy → verifier là tuần tự vì có phụ thuộc dữ liệu thật sự.

`src/artifacts.py` sinh `architecture.md` từ `registry.cards()` — tức là từ các agent **đang thật sự đăng ký trong registry**. Nếu ai đó thêm agent mà quên ghi tài liệu, tài liệu tự cập nhật; nếu ai đó xoá agent, dòng tương ứng biến mất. Không có cách nào để tài liệu nói dối về topology.

### Input, output và contract

| Thành phần | Mô tả |
| --- | --- |
| Input | `Message(msg_id, task_id, from_agent, to_agent, role, payload, created_at)`; `task_id` = `case_id` để trace nhóm được theo case |
| Output | `Message` phản hồi cùng `task_id`, `role` ∈ {response, error}; runner nhận `{case_id, output, claim_type, conflict, verified, rebuilt, issues}` |
| Module phụ thuộc | `src/agents/*` (mọi agent phải có `.card` và `async handle`), `src/domain/scope.py` (để dựng `verifier_scope` cho fallback) |
| Module sử dụng output | `src/main.py::write_outputs` → `output/`; `src/artifacts.py` → `architecture.md`, `metadata.json` |
| Điều kiện lỗi cần xử lý | Agent ném exception giữa chừng; LLM chết hoàn toàn; `claimed_order_id` không có trong CSV; ghi trace từ 10 task song song (đã dùng writer nối tiếp, một tiến trình một file) |

### Cách xác minh

```bash
cd Day09-2A202601875-HoangAnhQuan
.venv/Scripts/python.exe -m pytest tests/test_a2a.py tests/test_coordinator.py tests/test_artifacts.py -q
.venv/Scripts/python.exe -X utf8 -c "import json,collections; L=[json.loads(l) for l in open('logging/trace.jsonl',encoding='utf-8')]; print(len(L), collections.Counter(l['role'] for l in L), len({l['task_id'] for l in L}))"
```

- **Kết quả mong đợi:** 28 test pass; trace có đúng 700 dòng, 350 request / 350 response / 0 error, 50 `task_id` phân biệt.
- **Kết quả thực tế:** đúng như trên. Toàn bộ suite của nhóm là **181 passed in 8.58s**.
- **Artifact/log:** `logging/trace.jsonl`, `logging/metadata.json`, `architecture.md`. Không file nào chứa key hay token.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Cần bằng chứng handoff cho `trace.jsonl`. Câu hỏi là đặt việc ghi trace ở đâu.
- **Các phương án đã cân nhắc:**
  1. Mỗi agent tự gọi `trace.write()` ở đầu và cuối `handle`. Đơn giản, nhưng trace đầy đủ hay không phụ thuộc vào việc 5 người có nhớ gọi đủ không.
  2. Decorator bọc `handle`. Đỡ lặp code, nhưng vẫn phải nhớ dán decorator, và không thấy được cặp from/to — decorator chỉ biết agent đích.
  3. Registry là điểm duy nhất agent gọi được nhau, và chính registry ghi trace.
- **Phương án đã chọn:** (3).
- **Lý do:** Đây là đánh đổi giữa "trace đúng nếu mọi người cẩn thận" và "trace đúng vì không thể sai". Với (3), muốn có một handoff không được ghi trace thì phải viết code gọi thẳng method của agent khác — mà agent không giữ tham chiếu tới nhau nên không viết được. Chi phí: mỗi handoff phải dựng một object `Message`, tốn hơn một lời gọi hàm; với 700 message thì chi phí này không đáng kể so với 86 giây chạy.
- **Bằng chứng quyết định phù hợp:** 700 dòng = 50 × 14, không thừa không thiếu; số request bằng đúng số response. Nếu trace do từng agent tự ghi, con số này gần như chắc chắn sẽ lệch — thực tế trong bản LangGraph (v1) ở `src/graph/nodes.py`, trace do từng node tự `trace.emit()` và số message mỗi case không đều nhau vì nhánh discrepancy chỉ ghi khi có bất đồng.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** Khi cố tình cho một domain agent ném lỗi để thử, cả case biến mất khỏi `output/` — chạy xong chỉ còn 49 file, không có thông báo gì rõ ràng.
- **Lệnh hoặc bước tái hiện:** Sửa tạm `PaymentAgent.build_facts` để `raise RuntimeError("boom")` với một `order_id`, rồi `python -m src.main`.
- **Nguyên nhân gốc:** Ban đầu tôi để Coordinator tự nuốt lỗi và trả về một dict rỗng cho "chắc ăn". Nhưng Coordinator có `data_scope=[]` — nó không đọc được CSV, nên cái nó trả về không thể là một câu trả lời đúng, chỉ là một câu trả lời **trông giống** đúng. Sau đó `write_outputs` ghi ra file thiếu key và pydantic đã kịp fail ở chỗ khác, làm case rơi mất.
- **Cách xử lý:** Đảo ngược trách nhiệm. Coordinator giờ `_unwrap` và **raise** khi gặp error envelope (docstring của `src/agents/coordinator.py` ghi rõ lý do). `run_all` bắt exception đó, ghi một dòng trace `role="error"`, rồi gọi `rebuild_output(verifier_scope, case_id, order_id, BASE_CONFIDENCE)` — hàm này có full scope nên dựng lại được câu trả lời thật từ CSV bằng rule engine.
- **Cách xác minh sau khi sửa:** Chạy lại với lỗi cố ý → vẫn đủ 50 file, case lỗi có `"fallback": true` và một dòng trace `role="error"`; bỏ lỗi cố ý đi thì `fallbacks=0`, `rebuilt=0`, `conflicts=0`.
- **Điều học được:** Fallback phải đặt ở nơi có đủ quyền đọc dữ liệu để dựng lại câu trả lời, không đặt ở nơi tiện tay nhất. Một component không có quyền đọc dữ liệu thì cũng không có tư cách đoán kết quả — nó chỉ nên báo lỗi lên trên.

## 7. Hiểu biết về luồng end-to-end

> Ghi chú: 5 câu hỏi mẫu (Crossref, vector index, freshness monitoring) thuộc lab RAG, không phải lab này. Tôi trả lời bằng cách quy chiếu từng câu sang thành phần tương đương trong pipeline dispute resolution, đúng như đã ghi ở `PLAN.md` §0.

**Câu trả lời:**

1. **Dữ liệu đi từ nguồn đến "index" như thế nào.** Nguồn ở đây là 9 CSV Olist, không phải Crossref. `src/domain/loader.py` chỉ đọc 4 bảng mà EC_POLICY_V1 thật sự cần (`orders`, `order_items`, `order_payments`, `sellers`), parse timestamp và tiền ngay lúc nạp, rồi dựng "index" là các dict `order_id → row` / `order_id → list[row]`. Không có embedding và không có vector index, vì mọi truy vấn trong bài đều là tra khoá chính xác theo `order_id` — dùng vector search ở đây sẽ vừa chậm hơn vừa sai. `geolocation` (62 MB, hơn 1 triệu dòng) bị bỏ hẳn: không rule nào đọc nó, và định dạng `evidence_id` cũng không tham chiếu tới nó được.

2. **Evaluation set và ground-truth ID.** Evaluation set là 50 file `input/EC_*.json`. Thứ đóng vai "ground-truth document ID" là các `evidence_id` và ID thực thể: chúng chỉ hợp lệ khi trỏ tới một dòng CSV có thật. Nên "retrieval quality" ở lab này đo bằng tỉ lệ ID phân giải được — `resolve_evidence()` của Verifier duyệt từng ID, và `scripts/audit.py` kiểm lại độc lập sau khi đã ghi file. ID bịa bị tính false positive, mất 15% điểm evidence.

3. **Quality check khác freshness monitoring ở chỗ nào.** Quality check chạy **trên từng case, trước khi ghi file**: đúng schema, đúng cap, ID tồn tại thật, tiền khớp CSV, `case_status` khớp dấu của refund. Freshness thì nói về việc dữ liệu có cũ đi không — dataset Olist tĩnh nên câu này gần như không áp dụng. Thứ gần nhất mà nhóm thật sự làm là ràng buộc "artifact phải thuộc về lượt chạy mới nhất": `TraceWriter` truncate `trace.jsonl` mỗi lần chạy, và `metadata.json` được `src/artifacts.py` ghi đè kèm `generated_at`. Nói cách khác, quality check bảo vệ *tính đúng* của từng output, còn cơ chế truncate bảo vệ *tính tươi* của bằng chứng.

4. **Vì sao phải dùng cùng một test set cho baseline / bản lỗi / bản sửa.** Vì 50 case này là biến duy nhất được giữ cố định. Nhóm có hai bản pipeline (LangGraph v1 trong `src/graph/` và A2A v2 trong `src/agents/`), và cả hai đều chạy trên đúng 50 input đó. Nhờ vậy khi phân bố `primary_issue` thay đổi thì biết chắc nguyên nhân nằm ở code, không phải ở dữ liệu. Đổi test set giữa chừng thì mọi so sánh trở nên vô nghĩa.

5. **Repair thành công dựa vào artifact và metric nào.** Ba mốc, theo thứ tự chặt dần: (a) Verifier trả `verified=true`, `rebuilt=false` cho cả 50 case — nghĩa là bản nháp của Policy sống sót qua vòng kiểm tra độc lập; (b) `python -m scripts.audit` exit 0 với "AUDIT PASSED", sau khi tự tính lại tiền từ CSV chứ không tin output; (c) `output/` đúng 50 file, đúng tên `EC_001..EC_050.json`, không file lạ. Artifact chứng minh là `output/`, `logging/trace.jsonl` và `logging/metadata.json`.

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi "đã chạy thành công" cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Ghi chú trung thực bắt buộc:** ở lượt chạy được ghi trong `logging/trace.jsonl`, toàn bộ lời gọi LLM đều rơi về nhánh fallback (chi tiết ở báo cáo của Phạm Hải Đăng — mục 6). Các con số output vẫn đúng vì rule engine là bên quyết định, nhưng phần bình luận của LLM thì chưa được chứng minh là đã chạy. Ngoài ra `metadata.json` khai `gpt-4o-mini` với `parameter_size: "not disclosed by provider"` — đây là rủi ro với ràng buộc ≤10B của đề mục 9.1, nhóm đã ghi nhận thay vì khai một con số không có nguồn.

**Họ và tên:** Hoàng Anh Quân
**Ngày xác nhận:** 2026-08-05
