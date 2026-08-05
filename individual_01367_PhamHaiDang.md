# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung                          |
| --------------- | ---------------------------------- |
| Họ và tên       | Phạm Hải Đăng                      |
| MSSV            | 2A202601367                        |
| Khóa/Lớp        | K3                                  |
| Vai trò chính   | Output, Verify & Ops                |
| Ngày hoàn thành | 2026-08-05                          |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| --- | --- | --- | --- | --- |
| Verifier (v1, baseline) | `src/verifier.py::verify`, `_evidence_error` | `doc` đã ký, `Dataset`, `expected_case_id` | `{ok, errors, warnings}` | Hoàn thành |
| Verifier (v2, A2A) | `src/agents/verifier.py::VerifierAgent.handle`, `resolve_evidence`, `rebuild_output` | `Message{case_id, order_id, output}` | `{output, verified, rebuilt, issues}` | Một phần — 1 assertion sai lệch, xem mục 6 |
| Evidence ID construction | `src/domain/evidence.py::build_evidence_ids`, `cap` | `CaseFacts`, `root_causes` | Danh sách `evidence_ids` ≤ 10, đúng thứ tự order→item→payment→seller→policy | Hoàn thành |
| Audit độc lập | `scripts/audit.py` | `output/*.json`, 4 bảng CSV cần | Báo cáo phân phối + đối soát tiền, exit code 0/1 | Hoàn thành |
| Dry run (không LLM) | `scripts/dry_run.py` | `input/EC_*.json` | 50 file `output/` hợp lệ qua `verify()`, làm safety net trước khi chạm vào LLM | Hoàn thành |
| Runner baseline (v1) | `run_all.py` | `input/EC_*.json` qua `src/graph` | 50 file `output/`, `logging/trace.jsonl`, `logging/metadata.json` (framework `langgraph`) | Hoàn thành, dùng làm đối chiếu |
| Metadata & architecture generator | `src/artifacts.py::render_architecture`, `build_metadata`, `write_artifacts` | `list[AgentCard]` sống từ registry | `architecture.md`, `logging/metadata.json` | Chung với Quân — xem ghi chú dưới |

Ghi chú ranh giới module: `src/artifacts.py` do Quân gọi trực tiếp trong `src/main.py::_run` để sinh tài liệu ngay sau khi A2A chạy xong, nên phần khung (chữ ký hàm, nội dung `architecture.md`) đã có sẵn từ nhánh của anh ấy; phần tôi sở hữu theo phân công là tính đúng đắn của nội dung sinh ra — `metadata.json` phải khớp `cases`, `framework`, `parameter_size_note` thật, và `architecture.md` phải khớp registry thật (kiểm bằng `tests/test_artifacts.py`, 10/10 pass — xem mục 3).

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| --- | --- | --- |
| Phát hiện và tái hiện lỗi `KeyError: 'conflict'` khi chạy toàn bộ pipeline A2A | Quân (`src/agents/coordinator.py`) ↔ Huy (`src/agents/policy.py`) | Chỉ ra chính xác dòng gây lỗi và nguyên nhân gốc (mục 6); không tự sửa vì file ngoài phạm vi phụ trách của tôi, theo đúng quy ước ở `PHAN_CONG.md` §5 |
| Chạy lại toàn bộ suite `pytest` trước khi đóng gói | Cả nhóm | 170 passed / 11 failed trên tổng repo; 47 passed / 48 trên riêng 4 file test tôi sở hữu — số liệu dùng để khoanh vùng lỗi đang nằm ở module nào |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --- | --- | --- | --- |
| Chạy 50 case qua pipeline rule-engine thuần (không LLM) | `scripts/dry_run.py` | 50/50 file `output/` hợp lệ, phân phối 6 primary issue: `unsupported_late_claim`=9, `valid_split_payment`=9, `late_delivery_seller`=8, `canceled_order_paid`=8, `unavailable_order_paid`=8, `late_delivery_logistics`=8; tổng refund đề xuất 3429.64 BRL | `python -m scripts.dry_run` → "verifier: all outputs valid" |
| Audit độc lập, tính lại tiền thẳng từ CSV | `scripts/audit.py` | Đối soát lại `item_total_brl`, `freight_total_brl`, `payment_total_brl` từ CSV cho cả 50 case, không lệch dòng nào | `python -m scripts.audit` → `AUDIT PASSED — output/ is submission-ready` |
| Test bộ verifier + evidence + output contract + artifacts | `tests/test_verifier.py`, `tests/test_evidence.py`, `tests/test_output_contract.py`, `tests/test_artifacts.py` | 47/48 pass; 1 fail đã khoanh vùng và giải thích ở mục 6, không phải lỗi ngẫu nhiên | `python -m pytest tests/test_verifier.py tests/test_evidence.py tests/test_output_contract.py tests/test_artifacts.py -q` |
| Chạy pipeline A2A đầy đủ để lấy `trace.jsonl`/`metadata.json` đúng schema v2 | `src/main.py` (gọi `src/artifacts.py` của tôi) | `logging/trace.jsonl` có `task_id` cho đủ 50 case, `logging/metadata.json` có khóa `cases=50` đúng như `tests/test_output_contract.py` yêu cầu | `python -m src.main` → `logging/metadata.json`: `"cases": 50`, `"elapsed_seconds": 6.92` |

Nêu một output cụ thể mà phần việc của tôi tạo ra hoặc giúp xác minh:

`AUDIT PASSED` từ `scripts/audit.py` là output cụ thể nhất: nó không đọc lại `output/` để tin tưởng, mà tự tải 4 bảng CSV, tự tính `item_total_brl + freight_total_brl` và `payment_total_brl` từ dữ liệu gốc rồi so với số trong từng file JSON. Đây là lớp kiểm chứng độc lập với cả rule engine lẫn LLM — nếu ai đó vô tình sửa sai công thức tiền ở `src/policy/rules.py` hay `src/domain/rules.py`, `audit.py` vẫn bắt được vì nó không dùng lại code tính tiền của pipeline, nó tính lại từ đầu.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

README §8 nói rõ: "Case bị hard gate nhận 0 điểm". Một `evidence_id` bịa, một trường tiền sai 2 chữ số thập phân, hay một `case_status` không khớp dấu của `recommended_refund_brl` đều có thể khiến cả case về 0 dù root cause đúng. Việc của tôi không phải là quyết định case đúng hay sai (đó là Policy Agent), mà là đứng ở cửa cuối cùng, giả định mọi thứ phía trên có thể sai, và không cho bất cứ thứ gì không thể kiểm chứng bằng CSV lọt ra `output/`.

### Cách triển khai

Ba lớp kiểm tra tách bạch, cố ý không tin lẫn nhau:

1. **Cấu trúc & giới hạn (schema-level).** `verify()` kiểm `primary_issue` ∈ 6 issue của `EC_POLICY_V1`, `case_status` ∈ {`action_required`, `no_action`}, `confidence` ∈ [0,1], 4 trường tiền được làm tròn đúng 2 chữ số (`_is_rounded`) và không âm, và mọi cap (5 entity, 10 evidence, 3 cause, 3 party, 5 action) từ `src/config.py`.
2. **Tồn tại thật (existence-level).** Mọi `order_id`, `seller_id`, cặp `(order_id, item_index)`, cặp `(order_id, payment_index)` xuất hiện trong `affected_entities` hoặc `evidence_ids` đều phải resolve được qua `Dataset.has_order/has_seller/has_item/has_payment` (bản v1) hoặc `DataScope.get_order/seller_exists/get_items/get_payments` (bản v2, `resolve_evidence`). `_evidence_error` phân loại theo tiền tố (`order:`, `item:`, `payment:`, `seller:`, `policy:`) rồi gọi đúng hàm tồn tại tương ứng — một ID sai định dạng hay sai tiền tố bị bắt trước khi kịp tra dữ liệu.
3. **Nhất quán chéo (consistency-level).** `recommended_refund_brl > 0` bắt buộc `case_status = action_required` và ngược lại; nếu vi phạm, verifier không tự sửa số mà báo lỗi để tầng trên rebuild.

Ở `src/domain/evidence.py`, ngân sách 10 evidence được chia nhỏ trước (order 1 + item 3 + payment 3 + seller 2 + policy 1 = 10) để tổng không bao giờ vượt cap dù case có bao nhiêu item/payment. `seller:` chỉ được liệt khi `SELLER_HANDOFF_AFTER_LIMIT` thực sự là root cause đang dùng — liệt seller trên một case do carrier trễ hoặc đơn bị huỷ sẽ là buộc tội sai đối tượng, bị tính là false positive theo bảng trọng số ở README §8.

### Input, output và contract

| Thành phần | Mô tả |
| --- | --- |
| Input | `doc: dict` (draft JSON theo `CaseOutput` schema), `Dataset`/`DataScope` (đọc-chỉ, đủ 4 bảng cần), `expected_case_id` hoặc `order_id` |
| Output | `{ok/verified, errors/issues, warnings}`; khi có lỗi ở bản v2, `rebuild_output()` trả một `CaseOutput` mới dựng thẳng từ rule engine, không patch từng phần |
| Module phụ thuộc | `src/data/loader.py` (bản v1) / `src/domain/loader.py`, `src/domain/scope.py` (bản v2) để tra tồn tại; `src/config.py` cho các cap |
| Module sử dụng output | `scripts/dry_run.py`, `scripts/audit.py`, `run_all.py` dùng bản v1; `src/agents/coordinator.py` (qua `_unwrap(verified)`) và `src/main.py::run_all` (nhánh fallback gọi thẳng `rebuild_output`) dùng bản v2 |
| Điều kiện lỗi cần xử lý | `evidence_id` bịa hoặc sai định dạng; tiền không làm tròn 2 chữ số; `case_status` không khớp dấu refund; entity vượt cap hoặc trùng lặp; schema Pydantic không hợp lệ (bản v2 bắt qua `ValidationError`) |

### Cách xác minh

```bash
python -m pytest tests/test_verifier.py tests/test_evidence.py tests/test_output_contract.py tests/test_artifacts.py -q
python -m scripts.dry_run
python -m scripts.audit
```

- **Kết quả mong đợi:** toàn bộ test pass, `dry_run` báo "all outputs valid", `audit` báo "AUDIT PASSED".
- **Kết quả thực tế:** `dry_run` và `audit` đúng như mong đợi (50/50, phân phối issue khớp `GOLDEN` trong `tests/test_output_contract.py`, tổng refund 3429.64 BRL). Riêng pytest: **47 passed, 1 failed** — `tests/test_verifier.py::test_a_tampered_primary_issue_is_rebuilt` fail vì thông điệp lỗi mà `VerifierAgent` sinh ra không chứa chuỗi con `"primary_issue"` dù hành vi rebuild vẫn đúng (chi tiết mục 6). Toàn bộ suite của nhóm: **170 passed, 11 failed** trong 15.5s.
- **Artifact/log:** `output/` (50 file, từ `scripts.dry_run`), `logging/trace.jsonl` + `logging/metadata.json` (từ `python -m src.main`, có `task_id` và `cases: 50` đúng contract), `architecture.md`. Không file nào chứa key hay token — pipeline chạy hoàn toàn ở chế độ không LLM vì repo không có `.env`/`OPENAI_API_KEY` trong môi trường tôi kiểm thử.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Repo có hai stack rule-engine/verifier song song: bản v1 (`src/policy/`, `src/tools/`, `src/verifier.py`, dùng bởi `scripts/dry_run.py`, `scripts/audit.py`, `run_all.py`) và bản v2 A2A (`src/domain/`, `src/agents/`, `src/agents/verifier.py`, dùng bởi `src/main.py`). Câu hỏi: `scripts/audit.py` và `scripts/dry_run.py` — hai công cụ tôi sở hữu — nên import từ stack nào?
- **Các phương án đã cân nhắc:**
  1. Chuyển `scripts/` sang dùng thẳng `src.agents.verifier.VerifierAgent` và `src.main.build_registry` để nhất quán 100% với pipeline chính đang chạy thật (A2A).
  2. Giữ `scripts/` dùng `src.verifier.verify` + `src.pipeline` (bản v1), hoàn toàn tách khỏi `asyncio`/`AgentRegistry`/LLM client.
- **Phương án đã chọn:** (2).
- **Lý do:** Công cụ kiểm chứng cuối cùng trước khi nộp bài không nên phụ thuộc vào chính cái nó cần kiểm chứng. Nếu `scripts/audit.py` import từ `src.agents`, một lỗi contract giữa hai agent bất kỳ (đúng như đã xảy ra ở mục 6) sẽ kéo sập luôn công cụ audit, và lúc đó tôi mất công cụ độc lập để phát hiện ra chính lỗi đó.
- **Bằng chứng quyết định phù hợp:** Thực tế đúng kịch bản trên đã xảy ra: khi `python -m src.main` (stack v2, A2A) gặp `KeyError: 'conflict'` ở toàn bộ 50/50 case, `scripts/dry_run.py` và `scripts/audit.py` (stack v1, độc lập) vẫn chạy sạch và PASS 50/50 vì chúng không đụng đến `src/agents/coordinator.py` hay `src/agents/policy.py` — hai file đang có lỗi. Nếu tôi đã chọn phương án (1), tôi sẽ không có cách nào chạy audit để phát hiện và báo lỗi này trước khi nhóm nộp bài.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** Chạy `python -m src.main` (không có `OPENAI_API_KEY`) ra `wrote 50 outputs in 6.9s (conflicts=0 rebuilt=50 fallbacks=50)` — nghĩa là **cả 50/50 case đều rơi vào nhánh fallback**, không case nào thật sự đi hết đường Coordinator → Policy → Verifier. `pytest tests/test_coordinator.py` xác nhận độc lập: `test_coordinator_produces_a_valid_output` fail với `AssertionError: assert 'error' == 'response'`.
- **Lệnh hoặc bước tái hiện:**
  ```bash
  python -m src.main
  python -m pytest tests/test_coordinator.py -q
  ```
  Dispatch trực tiếp một case (`EC_001`) qua `AgentRegistry.dispatch()` để lấy traceback đầy đủ cho thấy lỗi gốc là `KeyError: 'conflict'`.
- **Nguyên nhân gốc:** `src/agents/coordinator.py` dòng 68 đọc `policy["conflict"]` từ dict mà `PolicyAgent.handle()` trả về, nhưng `src/agents/policy.py::PolicyAgent.handle()` **không bao giờ đặt khóa `"conflict"`** trong return dict, ở cả hai nhánh `decided_by="llm"` lẫn `decided_by="rule_engine_fallback"`. Đây là lỗi hợp đồng (contract mismatch) giữa hai file thuộc hai người khác nhau (`coordinator.py` — Quân; `policy.py` — Huy), độc lập với việc có LLM key hay không: nhánh nào của `_decide()` cũng dẫn tới cùng một `KeyError`.
- **Cách xử lý:** Theo đúng quy ước ở `PHAN_CONG.md` §5 ("đụng file ngoài phạm vi phải báo team lead"), tôi không tự sửa `coordinator.py` hay `policy.py` vì cả hai đều ngoài phạm vi phụ trách của tôi (`src/verifier.py`, `artifacts.py`, `src/domain/evidence.py`, `scripts/`, `run_all.py`). Tôi đã ghi lại bằng chứng tái hiện và báo cho Quân (team lead) — xem mục 2, bảng "Việc hỗ trợ ngoài phạm vi chính".
- **Cách xác minh sau khi sửa:** Chưa sửa — xem "Nếu chưa xử lý xong" bên dưới.
- **Điều học được:** Một hệ thống có nhiều lớp fallback lồng nhau (`VerifierAgent.rebuild_output` ở lớp trong, `main.py`'s `try/except` ở lớp ngoài) có thể nuốt hoàn toàn im lặng một lỗi ở module không liên quan — `output/` vẫn ra đủ 50 file hợp lệ, `audit.py` vẫn PASS, nhìn qua tưởng hệ thống khỏe, nhưng thực chất 100% case đi qua đường an toàn nhất chứ không phải đường multi-agent thật. Vai trò Verify/Ops vì vậy không chỉ là "output có hợp lệ không" mà còn phải luôn đọc thêm chỉ số `fallbacks=`/`rebuilt=` bên cạnh kết quả PASS, để phân biệt "PASS vì đúng" với "PASS vì fallback".

Nếu chưa xử lý xong:

- **Phạm vi bị ảnh hưởng:** Toàn bộ pipeline A2A v2 (`src/main.py`) — kể cả khi chạy với `OPENAI_API_KEY` thật, lỗi vẫn xảy ra vì nó không phụ thuộc vào LLM. `output/` hiện tại trong repo phản ánh lượt chạy `scripts/dry_run.py` (stack v1, không bị ảnh hưởng); nếu ai chạy `python -m src.main` trước khi nộp mà không kiểm tra `fallbacks=`, `output/` sẽ bị ghi đè bằng 50 case toàn fallback.
- **Những gì đã loại trừ:** Không phải do thiếu `OPENAI_API_KEY` (lỗi xảy ra ngay tại điểm đọc payload trả về, trước khi kết quả LLM có ý nghĩa gì); không phải lỗi dữ liệu CSV hay rule engine (bằng chứng: `scripts/dry_run.py` + `scripts/audit.py` trên cùng bộ dữ liệu này chạy sạch 50/50).
- **Bước tiếp theo:** Thêm khóa `"conflict"` (tối thiểu `"conflict": False`, hoặc giá trị thật nếu về sau bổ sung cơ chế so sánh LLM-vs-rule-engine như các test trong `tests/test_policy.py` đang mong đợi) vào return dict của `PolicyAgent.handle()`. Sau khi Huy/Quân merge, tôi sẽ chạy lại `pytest tests/test_coordinator.py tests/test_policy.py -q` và `python -m src.main`, kiểm tra `fallbacks=0`, rồi cập nhật `output/`, `logging/`, `architecture.md` bằng lượt chạy A2A thật trước khi đóng gói `output.zip` cuối cùng.

## 7. Hiểu biết về luồng end-to-end

> Ghi chú: 5 câu hỏi mẫu thuộc lab RAG (Crossref, vector index, freshness monitoring), không phải lab này. Tôi trả lời bằng cách quy chiếu sang thành phần tương đương trong pipeline dispute resolution.

**Câu trả lời:**

1. **Dữ liệu đi từ nguồn đến "index" như thế nào.** Nguồn là 9 CSV Olist. `src/data/loader.py` (v1) và `src/domain/loader.py` (v2) chỉ đọc các bảng thật sự cần (`orders`, `order_items`, `order_payments`, `sellers`, `products`), parse timestamp/tiền ngay lúc nạp, rồi dựng dict tra cứu theo khóa chính `order_id`/`seller_id`. Không có vector index vì mọi câu hỏi trong bài là tra khoá chính xác, không phải tìm kiếm ngữ nghĩa.

2. **Evaluation set và ground-truth ID.** Evaluation set là 50 file `input/EC_*.json`. "Ground-truth ID" là các ID thực thể và `evidence_id` — chúng chỉ hợp lệ khi trỏ tới một dòng CSV có thật. Vai trò của tôi là chính phần đo lường này: `verify()`/`resolve_evidence()` duyệt từng ID, và `scripts/audit.py` kiểm lại độc lập, không tin bất cứ thứ gì pipeline đã ghi. ID bịa bị tính vào phần "Evidence IDs" (15% trọng số theo README §8) và có thể kéo case xuống hard gate 0 điểm.

3. **Quality check khác freshness monitoring ở chỗ nào.** Quality check của tôi chạy trên từng case, *trước khi ghi file*: đúng schema, đúng cap, ID tồn tại thật, tiền khớp CSV, `case_status` khớp dấu refund. Dataset Olist tĩnh nên "freshness" gần như không áp dụng; thứ gần nhất là đảm bảo artifact thuộc về lượt chạy mới nhất — `TraceWriter` ghi `logging/trace.jsonl` của lượt chạy hiện tại, và `metadata.json` mang `generated_at`/`elapsed_seconds` của chính lượt đó. Quality check bảo vệ *tính đúng* của từng output; cơ chế đó bảo vệ *tính mới* của bằng chứng.

4. **Vì sao phải dùng cùng một test set cho baseline / bản lỗi / bản sửa.** Vì 50 case này là biến duy nhất giữ cố định giữa hai stack (v1 `src/graph`+`src/policy`, v2 `src/agents`+`src/domain`). Nhờ chạy cùng 50 input, tôi phát hiện được rằng lỗi ở mục 6 chỉ xuất hiện ở stack v2 chứ không phải do dữ liệu — nếu đổi test set giữa chừng, không thể tách bạch nguyên nhân là do code hay do input.

5. **Repair thành công dựa vào artifact và metric nào.** Ba mốc: (a) `scripts/dry_run.py` báo "all outputs valid" cho cả 50 case; (b) `python -m scripts.audit` exit code 0 với "AUDIT PASSED", sau khi tự tính lại tiền từ CSV; (c) khi stack A2A được sửa (mục 6), chỉ số `fallbacks=0` trong log của `python -m src.main` — không chỉ 50 file đúng schema, mà phải đúng *vì đi qua multi-agent thật*, không phải vì rơi vào an toàn.

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi "đã chạy thành công" cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Ghi chú trung thực bắt buộc:** báo cáo của Quân (team lead) có ghi "toàn bộ lời gọi LLM đều rơi về nhánh fallback (chi tiết ở báo cáo của Phạm Hải Đăng — mục 6)". Mục 6 ở trên là chi tiết đó: nguyên nhân không phải do thiếu LLM key mà do `src/agents/coordinator.py` đọc một khóa (`"conflict"`) mà `src/agents/policy.py` không bao giờ trả về, khiến **mọi** case — có LLM hay không — đều bị bắt exception và rơi về `rebuild_output`. Tôi chưa sửa lỗi này vì nó nằm ngoài phạm vi module được phân công cho tôi; đã báo lại team lead kèm bước tái hiện ở trên.

**Họ và tên:** Phạm Hải Đăng
**Ngày xác nhận:** 2026-08-05
