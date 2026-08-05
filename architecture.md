# Architecture — Multi-Agent E-commerce Dispute Resolution

Policy: `EC_POLICY_V1` · Framework: **LangGraph** · Model: **`gpt-4o-mini`** (khai báo tại
`src/config.py`, README §9.4)

> **Ghi chú về ràng buộc ≤10B (README §9.1).** OpenAI không công bố số parameter của
> `gpt-4o-mini`; ước tính của bên thứ ba đặt nó quanh 8B nhưng không có xác nhận chính thức.
> `logging/metadata.json` vì vậy khai `parameter_size: "undisclosed"` kèm ghi chú, thay vì
> điền một con số không kiểm chứng được. Adapter tại `src/llm/client.py` là OpenAI-compatible
> nên đổi sang một model có param công khai (ví dụ `llama-3.1-8b-instant` 8B trên Groq) chỉ
> cần sửa `MODEL_NAME` / `MODEL_PROVIDER` trong `src/config.py`, không đụng phần còn lại.

---

## 1. Nguyên tắc thiết kế

> **LLM đề xuất, code deterministic quyết định.**

40% điểm của bài (financial 20% + affected entities 20%) nằm ở việc so sánh timestamp và
cộng tiền tới 2 chữ số thập phân. Một model nhỏ không đáng tin cho việc đó. Vì vậy:

- Mỗi domain agent gọi **tool pandas deterministic** để lấy *fact* có cấu trúc, rồi LLM đọc
  fact và đưa ra **finding trong domain của mình** (kèm lý giải).
- **Policy engine** (`src/policy/rules.py`) áp ladder EC_POLICY_V1 lên fact và quyết định
  `primary_issue`, tiền và mọi ID.
- Khi agent LLM đề xuất khác engine → ghi `discrepancy` vào trace, và hạ `confidence` **chỉ khi
  bất đồng đó có cơ sở** (§6.1) — không bao giờ đổi kết luận.
- **Verifier** kiểm tra mọi ID có tồn tại thật trong CSV trước khi ghi file.

---

## 2. Sơ đồ agent

```mermaid
flowchart TD
    IN["input/EC_xxx.json"] --> C["Coordinator<br/>parse case · resolve order_id<br/>gọi 3 tool deterministic"]

    C -->|task_assignment| A1["Order &amp; Seller Agent<br/>LLM"]
    C -->|task_assignment| A2["Payment Agent<br/>LLM"]
    C -->|task_assignment| A3["Delivery Agent<br/>LLM"]

    A1 -->|order_finding| P["Policy Agent<br/>EC_POLICY_V1 ladder<br/>deterministic"]
    A2 -->|payment_finding| P
    A3 -->|delivery_finding| P

    P -->|verdict| V["Verifier Agent<br/>schema · ID tồn tại · caps<br/>math · rounding"]
    V -->|pass| OUT["output/EC_xxx.json"]
    V -->|fail| R["Repair<br/>tối đa 1 vòng"]
    R --> V

    P -.->|discrepancy| C
    V -.->|validation_report| C

    C -.-> T["logging/trace.jsonl"]
    A1 -.-> T
    A2 -.-> T
    A3 -.-> T
    P -.-> T
    V -.-> T
```

Ba domain agent là một **fan-out song song**; LangGraph chờ đủ cả ba finding rồi mới chạy
Policy Agent (**fan-in**). Mỗi agent ghi vào một key riêng của state nên không cần reducer.

---

## 3. Vai trò từng agent

| Agent | File | Nhiệm vụ | Có LLM? |
|---|---|---|:--:|
| **Coordinator** | `src/graph/nodes.py::make_coordinator` | Parse case, resolve `claimed_order_id`, chạy 3 tool deterministic, phát `task_assignment` cho từng domain agent kèm đúng phần fact họ được phép thấy | Không |
| **Order & Seller Agent** | `src/tools/order_tools.py` + node | Trạng thái đơn, danh sách item, seller, hạn bàn giao. Chốt được rule 1–2 | Có |
| **Payment Agent** | `src/tools/payment_tools.py` + node | Đối soát payment row với item + freight, phát hiện split payment. Chốt được rule 5 | Có |
| **Delivery Agent** | `src/tools/delivery_tools.py` + node | So `order_delivered_customer_date` với estimate, so `order_delivered_carrier_date` với `shipping_limit_date` từng item. Chốt được rule 3, 4, 6 | Có |
| **Policy Agent** | `src/policy/*.py` | Áp ladder, dựng entity/evidence/tiền, so kết luận với 3 finding → `discrepancy` | Không (cố ý) |
| **Verifier Agent** | `src/verifier.py` | Hard gate trước khi ghi file | Không (cố ý) |

Policy Agent và Verifier Agent **không dùng LLM** — đó là chỗ tính đúng đắn được đảm bảo
bằng code chứ không bằng xác suất.

---

## 4. Ma trận quyền truy cập (least privilege)

Khai báo tại `src/config.py::ACCESS_MATRIX`, **cưỡng chế lúc đọc** bởi
`src/data/loader.py::RestrictedDataset`. Agent xin bảng ngoài whitelist → `AccessDenied`;
row trả về đã bị **chiếu xuống đúng các cột được cấp**.

| Agent | orders | order_items | order_payments | sellers | products |
|---|---|---|---|---|---|
| Coordinator | `order_id`, `order_status` | — | — | — | — |
| Order & Seller | tất cả | tất cả | — | tất cả | tất cả |
| Payment | — | `order_id`, `order_item_id`, `price`, `freight_value` | tất cả | — | — |
| Delivery | tất cả | `order_id`, `order_item_id`, `seller_id`, `shipping_limit_date` | — | — | — |
| Policy | — | — | — | — | — |
| Verifier | read-only | read-only | read-only | read-only | read-only |

Hai hệ quả thiết kế:

- **Payment Agent không nhìn thấy `order_status` hay timestamp giao hàng** → nó không thể tự
  kết luận `late_delivery_*`, buộc phải handoff. Đây là thứ làm cho việc chia agent có ý
  nghĩa thật, không phải đặt tên cho có.
- **Policy Agent mù hoàn toàn với CSV thô** — chỉ đọc 3 finding đã được bàn giao.

`olist_geolocation_dataset.csv` (62 MB) cùng bảng reviews / customers / category-translation
**không được load**: không rule nào trong EC_POLICY_V1 cần đến chúng.

---

## 5. Luồng handoff (A2A)

Mỗi lượt trao đổi là **một dòng trong `logging/trace.jsonl`**:

```json
{"ts": "...", "case_id": "EC_001", "from_agent": "delivery_agent",
 "to_agent": "policy_agent", "msg_type": "delivery_finding",
 "payload": {...}, "latency_ms": 412.3, "tokens": 386}
```

Trình tự một case (8–9 message):

| # | from → to | `msg_type` | Nội dung |
|:-:|---|---|---|
| 1–3 | coordinator → 3 domain agent | `task_assignment` | fact đã lọc theo quyền + `policy_version` |
| 4–6 | mỗi domain agent → policy_agent | `order_finding` / `payment_finding` / `delivery_finding` | JSON finding + `suggested_primary_issue` |
| 7 | policy_agent → coordinator | `discrepancy` | chỉ phát khi có agent đề xuất khác engine |
| 8 | policy_agent → verifier_agent | `verdict` | rule khớp, root cause, rationale, document đầy đủ |
| 9 | verifier_agent → coordinator | `validation_report` | `ok`, danh sách lỗi, cảnh báo |
| (10) | coordinator → policy_agent | `repair_request` | chỉ khi verify fail |

File được **truncate mỗi lần chạy** (README §8: chỉ giữ lượt chạy mới nhất).

---

## 6. Cơ chế kiểm chứng

### 6.1 Discrepancy — ai được quyền phản đối

Mỗi rule có một **agent chủ domain**; chỉ bất đồng của agent đó mới hạ `confidence`:

| Rule | primary_issue | Chủ domain |
|:-:|---|---|
| 1, 2 | `canceled_order_paid`, `unavailable_order_paid` | `order_seller_agent` |
| 3, 4, 6 | `late_delivery_*`, `unsupported_late_claim` | `delivery_agent` |
| 5 | `valid_split_payment` | `payment_agent` |

Một bất đồng chỉ **ràng buộc** (được phép hạ `confidence`) khi thoả cả ba:

1. Đến từ **agent chủ domain** của rule đã khớp;
2. Đề xuất nằm trong **đúng enum** `primary_issue`;
3. **`verdict.inputs_complete == False`** — tức phép so sánh quyết định có input bị thiếu.

Điều kiện 3 là điều kiện quan trọng nhất, và nó đến từ quan sát thực tế trong lượt chạy đầu:
5 case (`EC_010/017/031/049/050`) bị model đề xuất `late_delivery_seller` trong khi engine kết
luận `late_delivery_logistics`. Đối chiếu tay CSV cho thấy **engine đúng cả 5** — ví dụ EC_050,
seller bàn giao `2018-02-14 20:07:06` trong khi hạn là `2018-02-15 12:48:42`, tức sớm hơn ~17
giờ. Model chỉ đơn giản so sánh datetime sai. Khi mọi timestamp đều có mặt thì verdict thuần
là số học, và một model bất đồng với số học là model sai — không phải tín hiệu bất định.

Agent trả `insufficient_evidence` được hiểu là **abstain** ("ngoài domain tôi"), không tính là
bất đồng. Bất đồng ngoài domain vẫn ghi đầy đủ vào trace nhưng không ràng buộc.

`confidence` do đó là **deterministic**, LLM không bao giờ tự bịa con số:

| Giá trị | Điều kiện |
|:-:|---|
| `0.95` | Rule khớp sạch, đủ field, không có bất đồng ràng buộc |
| `0.85` | Rule khớp nhưng input của phép so sánh quyết định không đầy đủ **và** agent chủ domain đề xuất khác |
| `0.70` | Thiếu timestamp / thiếu item row / không rule nào khớp → phải fallback |

Trên bộ 50 case chính thức, cả 50 đều rơi vào nhánh `0.95`: mọi rule đều khớp trên dữ liệu đầy
đủ. 27/50 case có ghi `discrepancy` trong trace, nhưng **không case nào ràng buộc**.

### 6.2 Verifier — hard gate

`src/verifier.py` chặn file trước khi ghi, kiểm:

- `case_id` khớp tên file và đúng định dạng `EC_\d{3}`
- `primary_issue`, `cause_code`, `party_type`, `resolution_action` thuộc đúng enum
- `confidence ∈ [0, 1]`
- Mọi khoản tiền là số, **không âm**, **đúng 2 chữ số thập phân**
- `case_status` nhất quán với `recommended_refund_brl` (`> 0` ⇔ `action_required`)
- Caps README §6: 5 entity / 10 evidence / 3 cause / 3 party / 5 action, không trùng lặp
- **Mọi ID tồn tại thật trong CSV** — `order:`, `item:`, `payment:`, `seller:` được tra ngược
  về bảng gốc; `policy:` phải là root-cause code hợp lệ. Đây là lá chắn chống false positive.

Fail → node `repair` dựng lại document thuần từ engine deterministic (bỏ mọi ảnh hưởng LLM)
rồi verify lại, **tối đa 1 vòng**.

### 6.3 Audit độc lập

`scripts/audit.py` quét lại `output/` **không tin gì từ pipeline**: tự cộng lại tiền từ CSV,
đối chiếu `order_ids[0]` với `claimed_order_id` trong `input/`, kiểm đúng 50 file và không có
file lạ. Exit code 1 nếu có lỗi.

---

## 7. Xử lý edge case

| Tình huống | Cách xử lý |
|---|---|
| Order không có item row | `item_ids` = `seller_ids` = `[]`; `item_total_brl` = `freight_total_brl` = `0.0` (README §6) |
| Timestamp rỗng / `NaT` | Coi là "không có sự kiện", **không suy diễn** — `delivered_late = None` |
| `order_delivered_carrier_date` rỗng nhưng giao trễ | Không chứng minh được seller bàn giao muộn → rule 4 (logistics), `degraded` → `confidence 0.70` |
| Order `canceled` với `payment_total = 0` | **Không** khớp rule 1, tiếp tục rơi xuống ladder |
| Nhiều seller | Seller muộn nếu `order_delivered_carrier_date > shipping_limit_date` của item **thuộc seller đó** |
| Cap 5 ID cắt mất entity | Item/seller bị quy trách nhiệm được **xếp lên đầu** trước khi cắt |
| LLM trả JSON hỏng / rate limit | Retry 3 lần (exponential backoff, bắt `429`/`5xx`), sau đó dùng finding fallback dựng từ chính fact của agent — pipeline **không bao giờ chết vì LLM** |
| Agent bịa lý lẽ ngoài quyền được cấp | Ghi vào trace, nhưng không ràng buộc `confidence` (§6.1). Quan sát thật: `order_seller_agent` ở EC_001 viện dẫn timestamp giao hàng và payment — hai thứ nó không hề được cấp quyền đọc |

---

## 8. Chạy lại

```bash
python -m scripts.dry_run          # baseline deterministic, không cần API key
python run_all.py                  # full multi-agent, concurrency 4
python run_all.py --no-llm         # cùng con số, không gọi API
python -m scripts.audit            # hard gate trước khi nộp
```

Cấu trúc code: `src/config.py` (model name hard-code theo README §9.4 + ma trận quyền) ·
`src/data/` (load + cưỡng chế quyền) · `src/tools/` (fact deterministic) · `src/policy/`
(ladder, tiền, entity, evidence) · `src/llm/` (adapter OpenAI-compatible) · `src/graph/`
(LangGraph) · `src/verifier.py` · `src/trace.py`.
