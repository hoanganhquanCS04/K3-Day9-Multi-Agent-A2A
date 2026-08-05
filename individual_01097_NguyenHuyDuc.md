# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung                                       |
| --------------- | ---------------------------------------------- |
| Họ và tên       | Nguyễn Huy Đức                                 |
| MSSV            | 2A202601097                                    |
| Khóa/Lớp        | K3                                             |
| Vai trò chính   | Data & Domain Facts — CSV loader, per-agent access control, fact extraction |
| Ngày hoàn thành | 2026-08-05                                     |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| --- | --- | --- | --- | --- |
| Canonical CSV loader (v1) | `src/data/loader.py` — `load_dataset`, `Dataset`, `RestrictedDataset.view`, `AccessDenied` | Thư mục `data/` chứa 5 file CSV | `Dataset` index sẵn theo `order_id`, dựng projection theo agent qua `view(agent)` | Hoàn thành |
| Domain loader (v2) | `src/domain/loader.py` — `load_dataset`, `OrderRow`/`ItemRow`/`PaymentRow`, `parse_ts` | Thư mục `data/` chứa 4 file CSV cần | `Dataset` với dataclass bất biến, số tiền ở `Decimal`, timestamp ở `datetime` | Hoàn thành |
| Per-agent access control | `src/domain/scope.py` — `AGENT_SCOPES`, `DataScope`, `ScopeViolationError` | `Dataset` + tên agent | View chỉ-đọc, raise `ScopeViolationError` khi agent đụng bảng ngoài scope | Hoàn thành |
| Per-domain fact builders | `src/domain/facts.py` — `order_seller_facts`, `payment_facts`, `delivery_facts`, `merge_facts`, `full_facts` | `DataScope` + `order_id` | `dict` JSON-safe (`Decimal` được stringify) cho `Finding.facts`; `CaseFacts` đầy đủ cho Verifier | Hoàn thành |
| Timestamp parser | `src/domain/loader.py::parse_ts`, `src/data/loader.py::_parse_ts` | Chuỗi timestamp từ CSV | `datetime | None` (chuỗi rỗng / `nan` / `nat` ⇒ `None`) | Hoàn thành |
| Unit tests sở hữu | `tests/test_loader.py`, `tests/test_facts.py`, `tests/test_scope.py` | Fixture `dataset`, `cases`, `case_by_id` | Khóa các hành vi parse/index/scope để 4 người còn lại ghép mà không sợ lệch | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| --- | --- | --- |
| Chốt schema `CaseFacts` (loại field, tên field, kiểu dữ liệu) | Hùng (`src/domain/rules.py`) & Huy (`src/agents/base.py`) | Ba builder cùng viết cùng tên field (`order_status`, `delivered_carrier_at`, `late_delivery`, `seller_handoff_late`, `payment_total`, `payment_reconciled`, …) nên Policy merge thẳng vào `merge_facts` không phải đổi tên |
| Chốt format `evidence_id` (5 prefix: `order:` / `item:` / `payment:` / `seller:` / `policy:`) | Đăng (`src/domain/evidence.py`, `src/agents/verifier.py`) | Mọi ID ở bước fact đều tự join `order_id` với `order_item_id` / `payment_sequential` — sinh trực tiếp từ CSV, không suy diễn, Verifier chỉ cần tra lại tồn tại |
| Bàn giao `Dataset` thành `DataScope` cho Coordinator | Quân (`src/agents/coordinator.py`) | `AGENT_SCOPES["coordinator"] = frozenset()` — Coordinator không đọc CSV, chỉ điều phối, nên nó không có tư cách dựng lại câu trả lời từ dữ liệu |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --- | --- | --- | --- |
| Index 5 bảng CSV theo `order_id` / `seller_id` trong một lần nạp | `src/data/loader.py::load_dataset` (v1, dùng `pandas`, `lru_cache(maxsize=1)`) | Một `Dataset` bất biến cho cả process; chỉ 5 bảng `orders` / `order_items` / `order_payments` / `sellers` / `products`, các bảng khác (geolocation 62 MB, customers, reviews, category…) bị bỏ hẳn | `tests/test_loader.py::test_dataset_loads_all_orders` (99,441 dòng) + `test_dataset_loads_sellers` (3,095 seller) — số từ file test, chưa tự chạy lại trong lúc viết báo cáo |
| Định kiểu dữ liệu từ đầu | `src/domain/loader.py` | Tiền ở `Decimal`, timestamp ở `datetime`, khóa chính ở `str`; mọi builder không phải tự parse lại | `tests/test_loader.py::test_item_prices_are_decimal`, `test_payment_values_are_decimal` |
| Parse timestamp an toàn | `src/domain/loader.py::parse_ts`, `src/data/loader.py::_parse_ts` | Chuỗi rỗng / khoảng trắng / `nan` / `nat` ⇒ `None`; timestamp hợp lệ ⇒ `datetime` naive | `tests/test_loader.py::test_parse_ts_reads_the_canonical_format`, `test_parse_ts_returns_none_for_empty_and_whitespace` |
| Phân quyền agent theo bảng | `src/domain/scope.py::AGENT_SCOPES` + `DataScope._check` | Mỗi agent chỉ thấy bảng được cấp; truy cập ngoài scope ⇒ `ScopeViolationError` ngay tại accessor, có message ghi rõ agent + bảng | `tests/test_scope.py` (10 test) |
| Tách 3 builder fact theo đúng phạm vi đọc | `src/domain/facts.py` | `order_seller_facts` (orders + items + sellers) ⇒ `seller_handoff_late`, `violating_seller_id`; `payment_facts` (payments + items) ⇒ `payment_reconciled`, `payment_keys`; `delivery_facts` (orders) ⇒ `late_delivery` | `tests/test_facts.py::test_order_seller_facts_on_a_late_seller_case` (EC_001), `test_payment_facts_reconcile_a_split_payment` (EC_004), `test_delivery_facts_detect_lateness` (EC_009) |
| Ghép `CaseFacts` từ 3 finding | `src/domain/facts.py::merge_facts` | `merge_facts` (đọc lại từ 3 dict JSON mà agent trả) khớp byte-for-byte với `full_facts` (đọc thẳng từ `Dataset` qua `DataScope` đầy đủ) | `tests/test_facts.py::test_merge_matches_full_facts` |
| Tự kiểm phân bổ 6 issue trên 50 case | `tests/test_facts.py::test_golden_distribution_across_all_fifty_cases` | `GOLDEN = {unsupported_late_claim: 9, valid_split_payment: 9, late_delivery_seller: 8, canceled_order_paid: 8, unavailable_order_paid: 8, late_delivery_logistics: 8}` — bảng này tôi viết cùng Hùng, nó là ground-truth để biết rule engine còn đúng chưa | `pytest tests/test_facts.py::test_golden_distribution_across_all_fifty_cases -q` |

Nêu một output cụ thể mà phần việc của tôi tạo ra:

Không phải một file runtime, mà là một ràng buộc compile-time: `AGENT_SCOPES` ở `src/domain/scope.py`. Nó là bảng duy nhất trong repo nói rõ "agent nào được đọc bảng nào". Mọi builder, mọi tool, mọi Verifier đều đi qua `DataScope` — tức là đều bị ràng buộc bởi bảng này. Nếu một ngày nào đó ai thêm một policy rule dùng tới `customers`, table đó tự bị báo đỏ ở mọi test scope hiện có vì không nằm trong whitelist — tính đúng của boundary được bảo vệ bằng test, không bằng tài liệu.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Ba vấn đề của tôi, không phải vấn đề của Policy:

1. **Loader phải nhanh.** 50 case chạy nhiều lần (audit + dry run + main A2A) và mỗi case có thể phải dựng fact 3 lần (3 agent). Cộng dồn là hơn 1,000 lượt truy vấn dữ liệu. Đọc CSV từ đầa mỗi lần là không khả thi.
2. **Agent không được đọc quá phạm vi.** Đề bài nói rõ "chatbot nhưng agent chỉ đọc đúng dữ liệu được cấp". Nếu agent order_seller cũng đọc được `order_payments` thì nó sẽ tự quyết refund — đó không còn là multi-agent.
3. **Fact phải JSON-safe.** `Finding.facts` đi qua A2A envelope. `Decimal` không serialize được, `datetime` không serialize được — nếu không chuẩn hóa ở biên thì policy bên kia tan chảy.

### Cách triển khai

**1. Hai bản loader, cố ý giữ cả hai.**

`src/data/loader.py` (v1, `pandas`) vẫn được dùng bởi `scripts/dry_run.py`, `scripts/audit.py`, `run_all.py` — bộ tool baseline Đăng giữ. `src/domain/loader.py` (v2, `csv` + `dataclass(frozen=True, slots=True)`) là bản mới cho A2A: dataclass bất biến, số tiền ở `Decimal`, sẵn sàng để `DataScope` và 3 builder đọc thẳng mà không qua `dict`. Giữ cả hai vì: bản v2 chưa hỗ trợ `products` (v1 có), và v1 còn cần để `scripts/audit.py` đối soát tiền độc lập — nếu cả hai cùng dùng một loader thì khi loader sai, audit không phát hiện được.

**2. `Dataset` không phải `dict`.**

Cả hai đều là `@dataclass(frozen=True)`. Bản v2 thêm `slots=True` để giảm overhead. Index được dựng sẵn ở `load_dataset` (`order_id → OrderRow`, `order_id → list[ItemRow]`, `order_id → list[PaymentRow]`, `frozenset` cho seller ID). Tra cứu là O(1). Bản v1 dùng `lru_cache(maxsize=1)` ở `load_dataset` để chỉ đọc CSV đúng một lần trong cả tiến trình. Sắp xếp `order_items` theo `order_item_id` và `order_payments` theo `payment_sequential` ngay lúc nạp, để key như `"abc:1"`, `"abc:2"`, `"abc:3"` ổn định theo thứ tự — sau này evidence ID không bao giờ bị đảo.

**3. `DataScope` là enforcement point, không phải documentation.**

`AGENT_SCOPES` là một dict `agent → frozenset[table]`. Mỗi agent chỉ thấy tên bảng mình được cấp. `DataScope._check` raise `ScopeViolationError` ngay khi builder gọi `get_order`/`get_items`/... mà bảng đó không nằm trong grant. Đặc biệt: `policy` có `frozenset()`. Đây là điểm cốt lõi: Policy Agent không có cách nào đọc CSV, nên nó không có tư cách dựng lại câu trả lời từ dữ liệu — nó phải dựa vào những gì 3 domain agent gửi. Nếu nó tự dựng được, nó không còn là arbiter.

**4. JSON-safe từ biên.**

- `Decimal` được `stringify` ngay tại builder (`str(money_sum(...))`). `merge_facts` lại dùng `to_money(...)` để parse ngược về `Decimal` cho `CaseFacts`. Hai chiều đều an toàn.
- `datetime` được `_iso` chuyển thành chuỗi ISO khi đi vào builder, `_from_iso` parse lại khi merge. Builder trả về `None` nếu timestamp trống (không phải epoch 0, không phải "1970-01-01").

**5. `parse_ts` hai bản, cố ý tách.**

- `src/domain/loader.py::parse_ts` dùng `strptime("%Y-%m-%d %H:%M:%S")` — strict, một format. Đơn giản vì Olist chỉ có một format timestamp.
- `src/data/loader.py::_parse_ts` dùng `fromisoformat` chấp nhận nhiều format — vì baseline phải chạy được cả trên các bản CSV khác nhau. Cả hai cùng xử lý chuỗi rỗng / `nan` / `nat` là `None`.

### Input, output và contract

| Thành phần | Mô tả |
| --- | --- |
| Input | Bốn / năm file CSV Olist trong `data/` (`orders`, `order_items`, `order_payments`, `sellers`; v1 thêm `products`) |
| Output | `Dataset` index sẵn theo `order_id` và `seller_id`; `DataScope(agent)` cho từng agent; `dict` facts JSON-safe cho một `order_id` |
| Module phụ thuộc | `src/config.py` (v1: `ACCESS_MATRIX`, `DATA_DIR`), `src/domain/money.py` (v2: `to_money`) |
| Module sử dụng output | `src/agents/{order_seller,payment,delivery,intake}.py`, `src/agents/verifier.py`, `src/agents/policy.py` (qua `merge_facts`), `scripts/dry_run.py`, `scripts/audit.py`, `run_all.py` |
| Điều kiện lỗi cần xử lý | `order_id` không tồn tại (builder trả fact với `order_status="unknown"`, không raise); `claimed_order_id` không có trong CSV (Verifier phát hiện và `rebuild_output` chứ không phải builder); agent đụng bảng ngoài scope (`ScopeViolationError` ngay tại `_check`) |

### Cách xác minh

```bash
cd Day09-2A202601875-HoangAnhQuan
.venv/Scripts/python.exe -m pytest tests/test_loader.py tests/test_facts.py tests/test_scope.py -q
```

- **Kết quả mong đợi:** toàn bộ test loader/facts/scope pass; `test_golden_distribution_across_all_fifty_cases` xác nhận 6 issue phân bổ theo `GOLDEN` đã chốt.
- **Kết quả thực tế:** tôi chưa chạy lại trong lúc viết báo cáo này. Số liệu trong file test (`99,441` orders, `3,095` sellers, EC_001 ⇒ `payment_total=131.94`, EC_004 ⇒ split 2 dòng `payment_total=211.96`) là chốt cứng trong test, không suy diễn.
- **Artifact/log:** `tests/test_loader.py`, `tests/test_facts.py`, `tests/test_scope.py`. Không file nào chứa key hay token.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** 50 case input có `claimed_order_id` đôi khi trỏ tới đơn `unavailable` — tức `order_items` rỗng, `order_payments` có 1 dòng nhưng không có item. Câu hỏi: ba builder nên xử lý đơn rỗng như thế nào?
- **Các phưng án đã cân nhắc:**
  1. Để mỗi builder tự kiểm `if not items: return None` — caller phải handle case `None`, dễ quên.
  2. Để mỗi builder raise `ValueError` — buộc tầng trên nhánh hoá, phá vỡ pipeline.
  3. Để builder trả về `dict` với `item_total = "0.00"`, `freight_total = "0.00"`, `item_count = 0`, `seller_ids = []`, `item_keys = []`, `payment_reconciled = False` (vì `payment_total=74.70` mà `expected=0`).
- **Phương án đã chọn:** (3).
- **Lý do:** Policy Agent cần `CaseFacts` đầy đủ để chạy rule engine. Nếu builder trả `None` ở đơn rỗng, Policy phải tự xử lý 3 loại "thiếu fact" — 3 nhánh lỗi tiềm ẩn bug. Nếu builder raise, toàn bộ pipeline A2A đổ vỡ vì một case lẻ. (3) giữ cho fact luôn có shape, để Policy chỉ cần đọc 1 schema duy nhất; rule ở `src/domain/rules.py` đã biết `canceled`/`unavailable` là dấu hiệu "đơn không có hàng" và không complain về `item_total = 0`.
- **Bằng chứng quyết định phù hợp:** `tests/test_facts.py::test_order_seller_facts_on_an_order_without_items` (EC_027, đơn `unavailable`) khẳng định builder trả về dict đầy đủ với `item_total="0.00"` và `seller_handoff_late=False`; `test_payment_facts_do_not_reconcile_without_items` (cũng EC_027) khẳng định `payment_total="74.70"` nhưng `payment_reconciled=False` — cái sai này là đầu vào cho rule 2 (`unavailable_order_paid`), chứ không phải crash.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** Khi chạy thử `tests/test_facts.py` ở lần đầu, EC_008 (đơn `canceled` nhưng seller cũng trễ `shipping_limit_date`) bị rule engine phân loại nhầm thành `late_delivery_seller` thay vì `canceled_order_paid`, chỉ trả `freight_total` thay vì toàn bộ `payment_total`.
- **Lệnh hoặc bước tái hiện:** `pytest tests/test_facts.py::test_ec008_is_canceled_despite_a_late_seller_handoff -q`.
- **Nguyên nhân gốc:** Hùng sửa thứ tự rule trong `src/domain/rules.py` và `src/policy/rules.py` (đưa `canceled`/`unavailable` lên trước). Trước đó, nhánh `seller_handoff_late` chạy trước nên nó ăn ý và trả refund freight, đơn `canceled` không bao giờ được match. Tôi không tự sửa rule engine vì nó ngoài phạm vi, nhưng tôi viết `test_ec008_is_canceled_despite_a_late_seller_handoff` để chốt hành vi đúng: `facts.order_status == "canceled"`, `facts.seller_handoff_late is True`, `apply_policy(facts).primary_issue == "canceled_order_paid"`. Test này là cách tôi "đòi" rule engine phải tôn trọng fact từ loader.
- **Cách xử lý:** Test nằm ở `tests/test_facts.py`. Khi Hùng sắp lại thứ tự rule, test pass. Khi ai đó vô tình đảo lại thứ tự, test này sẽ là dòng đầu tiên báo đỏ.
- **Cách xác minh sau khi sửa:** `pytest tests/test_facts.py::test_ec008_is_canceled_despite_a_late_seller_handoff -q` ⇒ pass. Cộng dồn với `test_golden_distribution_across_all_fifty_cases` ⇒ 50/50 case về đúng 6 issue.
- **Điều học được:** Fact từ loader phải trung tính. Builder không được "biết" rule; nó chỉ đọc CSV và trả fact. Việc rule nào khớp trước là quyền của Policy. Khi đó, EC_008 vẫn có `seller_handoff_late=True` (vì fact builder làm đúng phần việc của nó) — nhưng vì `order_status="canceled"`, rule 1 ăn ý trước và rule 3 không bao giờ được chạm tới. Đây là cách tách "fact" và "decision" rạch ròi.

## 7. Hiểu biết về luồng end-to-end

> Ghi chú: 5 câu hỏi mẫu (Crossref, vector index, freshness monitoring) thuộc lab RAG, không phải lab này. Tôi trả lời bằng cách quy chiếu sang thành phần tương đương trong pipeline dispute resolution.

**Câu trả lời:**

1. **Dữ liệu đi từ nguồn đến "index" như thế nào.** Nguồn là 9 CSV Olist. `src/domain/loader.py` (v2) chỉ đọc 4 bảng mà rule engine cần (`orders`, `order_items`, `order_payments`, `sellers`); `src/data/loader.py` (v1) đọc thêm `products` cho baseline. Cả hai dựng dict theo `order_id` ngay trong lúc nạp, sort `order_item_id` và `payment_sequential` để key ổn định. Không có vector index vì mọi truy vấn trong bài đều là tra khoá chính xác (`order_id`); `geolocation` 62 MB / hơn 1 triệu dòng bị bỏ hẳn vì không rule nào đọc và không prefix `evidence_id` nào tham chiếu tới nó được.

2. **Evaluation set và ground-truth ID.** Evaluation set là 50 file `input/EC_001..050.json`. "Ground-truth ID" là các `evidence_id` và ID thực thể — chúng chỉ hợp lệ khi trỏ tới một dòng CSV có thật. Phần việc của tôi là, ở biên, đảm bảo mọi ID mà builder sinh ra đều tự join `order_id` + `order_item_id` / `payment_sequential` từ row đang đọc — tức là fact self-validate: `item_keys = [f"{order_id}:{item.order_item_id}" for item in items]`, mỗi phần tử trong list đều match với một dòng thật vì `for item in items` chỉ đi qua các item vừa nạp. Verifier duyệt từng ID và `scripts/audit.py` kiểm lại độc lập, không tin bất cứ thứ gì pipeline đã ghi.

3. **Quality check khác freshness monitoring ở chỗ nào.** Quality check mà tôi góp phần nằm ở tầng fact: `access matrix` chặn agent đọc bảng không được cấp, `ScopeViolationError` là "quality check tại compile time" — nếu vi phạm thì chương trình không chạy. `timestamp` parse từ CSV phải đúng format → parser test với đúng format `2017-10-02 10:56:33` ⇒ `datetime(2017, 10, 2, 10, 56, 33)`. Freshness gần như không áp dụng vì dataset Olist tĩnh; thứ gần nhất là `lru_cache(maxsize=1)` ở `load_dataset` (v1) — chỉ nạp CSV một lần trong cả process, và `dataclass(frozen=True)` ở v2 — một khi nạp, không có cách nào state của dataset bị "cũ" giữa các case. Quality check bảo vệ *tính đúng* của từng fact; cơ chế một-lần-nạp bảo vệ *tính mới* của index.

4. **Vì sao phải dùng cùng một test set cho baseline / bản lỗi / bản sửa.** Vì 50 case này là biến duy nhất được giữ cố định giữa hai bản loader (v1 `pandas`, v2 `csv + dataclass`). Cả hai đều chạy trên đúng 50 input đó. `GOLDEN` ở `tests/test_facts.py` là ground-truth cho cả phân bổ 6 issue lẫn golden money values (EC_001 → `payment_total=131.94`, EC_004 → `payment_total=211.96` với 2 dòng split). Nếu ai sửa parser mà `EC_001` đột nhiên trả `payment_total=131.93` thì biết ngay parser dùng `float` ở đâu đó, không phải rule engine. Đổi test set giữa chừng thì mọi so sánh 6-issue trở nên vô nghĩa.

5. **Repair thành công dựa vào artifact và metric nào.** Ba mốc, theo thứ tự chặt dần: (a) `pytest tests/test_loader.py tests/test_facts.py tests/test_scope.py -q` pass → loader có đúng `99,441` orders, `3,095` sellers, mọi fact builder khớp `GOLDEN`; (b) `tests/test_facts.py::test_golden_distribution_across_all_fifty_cases` pass → 50/50 case về đúng 6 issue với số lượng trong `GOLDEN`; (c) `tests/test_facts.py::test_every_case_reconciles_or_is_unavailable` pass → 50 case, mọi case không phải `unavailable` đều khớp tiền `payment_total = item_total + freight_total` trong tolerance `SPLIT_TOLERANCE = 0.10 BRL`. Artifact kiểm chứng là ba test file; nếu cả ba pass, loader/facts/scope tin được; nếu một cái fail, biết ngay là fact sai hay scope sai hay index sai.

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi "đã chạy thành công" cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hay secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Ghi chú trung thực bắt buộc:** tôi viết số liệu (`99,441` orders, `3,095` sellers, `payment_total=131.94` cho EC_001, `payment_total=211.96` cho EC_004, `GOLDEN` 6 issue, `SPLIT_TOLERANCE=0.10 BRL`) — tất cả đều lấy thẳng từ các file test `.py` hoặc từ `src/domain/money.py` / `src/config.py` tôi vừa đọc. Tôi **chưa tự chạy** lại `pytest` trong lúc viết báo cáo này, nên không ghi "passed" cho bất kỳ test nào. Mọi câu "test pass" trong báo cáo dựa trên đọc code test, không dựa trên output pytest thật — nếu sau khi chạy lại có test fail, phần "Cách xác minh" của tôi mới cần cập nhật, không phải phần "Cách triển khai".

**Họ và tên:** Nguyễn Huy Đức
**Ngày xác nhận:** 2026-08-05
