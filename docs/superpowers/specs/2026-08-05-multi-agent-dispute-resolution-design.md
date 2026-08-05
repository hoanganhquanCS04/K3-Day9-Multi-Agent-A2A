# Design — Hệ thống Multi-Agent A2A giải quyết khiếu nại E-commerce

**Ngày:** 2026-08-05
**Trạng thái:** Đã duyệt
**Phạm vi:** Xử lý 50 case trong `input/`, sinh 50 file JSON trong `output/`, kèm `architecture.md`, `logging/trace.jsonl`, `logging/metadata.json`.

---

## 1. Bối cảnh và kết quả khảo sát dữ liệu

Trước khi thiết kế, toàn bộ 9 file CSV và 50 file input đã được khảo sát. Các kết luận dưới đây là cơ sở của mọi quyết định thiết kế sau đó.

### 1.1 Phân bố 50 case

Áp bảng quyết định `EC_POLICY_V1` lên dữ liệu thật cho kết quả cân bằng, không case nào rơi ra ngoài bảng:

| primary_issue | Số case |
|---|---:|
| `unsupported_late_claim` | 9 |
| `valid_split_payment` | 9 |
| `late_delivery_seller` | 8 |
| `canceled_order_paid` | 8 |
| `unavailable_order_paid` | 8 |
| `late_delivery_logistics` | 8 |

`order_status`: 34 `delivered`, 8 `canceled`, 8 `unavailable`.

### 1.2 Ánh xạ message → loại case

50 case chỉ có **3 message distinct**, ánh xạ 1-1 với nhóm issue:

| Message | Số case | Dẫn tới |
|---|---:|---|
| "Tôi cho rằng đơn hàng được giao trễ…" | 25 | 3 nhánh late |
| "Đơn hàng không được hoàn tất dù tôi đã thanh toán…" | 16 | canceled / unavailable |
| "Tôi thấy đơn hàng có nhiều dòng thanh toán…" | 9 | valid_split_payment |

Hệ quả thiết kế: Intake Agent cache theo hash message → chỉ 3 LLM call cho cả lượt chạy.

### 1.3 Toàn vẹn dữ liệu

- 50/50 `claimed_order_id` tồn tại trong `orders`; không có duplicate `order_id`.
- Mọi `seller_id`, `customer_id`, `product_id` của 50 case đều tồn tại ở bảng gốc → evidence `seller:<id>` an toàn.
- `payment_sequential` và `order_item_id` liên tục từ 1, không gap. Tổ hợp thực tế: payment `(1,)`×41, `(1,2)`×8, `(1,2,3)`×1; item `(1,)`×38, `(1,2)`×2, `(1,2,3)`×2, rỗng×8.
- Mọi timestamp đúng format `%Y-%m-%d %H:%M:%S`, không có biến thể.
- 8 case `unavailable` không có item row → `item_total_brl = freight_total_brl = 0.0`, `item_ids = seller_ids = []`.
- Không có case nào nhiều seller → không có tình huống mơ hồ về trách nhiệm seller.

### 1.4 Case biên đã xác định

`EC_008`: `order_status = canceled`, **có** `order_delivered_carrier_date`, **không có** `order_delivered_customer_date`, và `carrier_date > shipping_limit_date`. Nếu bảng quyết định xét nhánh late trước `canceled_order_paid` thì case này ra sai. Đây là test biên bắt buộc.

Số liệu nhất quán: 15 case thiếu `carrier_date`, 16 case thiếu `customer_date`; chênh lệch đúng 1 case chính là `EC_008`.

### 1.5 Bảng nào cần load

Chỉ load 4 bảng. Bỏ 5 bảng còn lại, trong đó `geolocation` nặng 62 MB / 1.000.163 dòng.

| Bảng | Lý do |
|---|---|
| `olist_orders_dataset.csv` | status + 5 mốc thời gian |
| `olist_order_items_dataset.csv` | `price`, `freight_value`, `seller_id`, `shipping_limit_date` |
| `olist_order_payments_dataset.csv` | `payment_value`, `payment_sequential` |
| `olist_sellers_dataset.csv` | Verifier xác minh `seller_id` tồn tại |

Bốn bảng bỏ đi (`customers`, `products`, `order_reviews`, `geolocation`, `category_translation`) không xuất hiện trong bảng quyết định, và format evidence ID chỉ chấp nhận `order/item/payment/seller/policy` nên chúng không thể trở thành bằng chứng hợp lệ.

---

## 2. Quyết định kiến trúc

| Quyết định | Lựa chọn | Lý do |
|---|---|---|
| Model | `gpt-4o-mini` | Người dùng chỉ định. Rủi ro đã ghi nhận ở §12.1 |
| Giao thức A2A | In-process theo chuẩn A2A | Transport chiếm <0.5% wall-clock; HTTP thật chỉ thêm rủi ro vận hành |
| Vai trò LLM | LLM luận, tool tính, verifier chặn | Mọi con số phải deterministic; LLM không được chạm số học |
| Xử lý conflict | Retry 1 lần có feedback, rule engine thắng | Rule engine đã chứng minh đúng 100% trên 50 case |
| Số agent | 7 | Ranh giới theo quyền truy cập dữ liệu, không theo "có gọi LLM hay không" |

### 2.1 Vì sao ranh giới agent là quyền truy cập dữ liệu

README yêu cầu `architecture.md` ghi rõ "vai trò, **quyền truy cập** và luồng handoff". Nếu mọi agent đều đọc được mọi bảng, handoff chỉ là trang trí — Policy Agent có thể tự tra dữ liệu và bỏ qua finding.

Thiết kế này cưỡng chế scope trong code: mỗi agent nhận một `DataScope` chỉ mở đúng bảng được phép; truy cập ngoài scope raise `ScopeViolationError`.

Hai ràng buộc quan trọng nhất:

- **Policy Agent không được đọc CSV nào.** Nó vật lý không thể tự tra dữ liệu, buộc phải tin vào `Finding` được bàn giao. Handoff trở thành bắt buộc về kiến trúc.
- **Verifier đọc lại dữ liệu độc lập.** Nó không tin finding; tự mở CSV kiểm lại mọi evidence ID và mọi con số. Đây là cơ chế chống LLM bịa bằng chứng.

---

## 3. Agent roster

| Agent | Data scope | LLM | Trách nhiệm |
|---|---|:---:|---|
| **Intake** | Chỉ input JSON | ✓ | Message tiếng Việt → `claim_type` + kỳ vọng khách hàng |
| **Coordinator** | Không | ✗ | Fan-out, thu finding, định tuyến handoff, ghi trace |
| **Order & Seller** | `orders`, `order_items`, `sellers` | ✓ | Status, item, seller, seller có bàn giao đúng hạn không, `item_total` |
| **Payment** | `order_payments`, `order_items` | ✓ | `payment_total`, đối soát vs item+freight (sai số 0.10 BRL) |
| **Delivery** | `orders` | ✓ | Carrier có giao đúng hẹn không |
| **Policy** | **Không bảng nào** | ✓ | Áp `EC_POLICY_V1`, rank root cause, chấm confidence |
| **Verifier** | Toàn bộ 4 bảng, read-only | ✗ | Xác minh độc lập evidence ID, số tiền, schema, cap limit |

### 3.1 Ranh giới chia theo câu hỏi nghiệp vụ

Quy tắc `late_delivery_seller` cần `order_delivered_carrier_date` (bảng `orders`) so với `shipping_limit_date` (bảng `order_items`) — hai bảng khác nhau. Vì vậy ranh giới chia theo **câu hỏi nghiệp vụ**, không theo bảng:

| Agent | Câu hỏi | Root cause sở hữu |
|---|---|---|
| Order & Seller | Seller có bàn giao đúng hạn không? | `SELLER_HANDOFF_AFTER_LIMIT` |
| Delivery | Carrier có giao đúng hẹn không? | `CARRIER_DELIVERED_AFTER_ESTIMATE`, `DELIVERY_WITHIN_ESTIMATE` |
| Payment | Tiền có khớp không? | `MULTIPLE_PAYMENTS_RECONCILED` |

Hai root cause còn lại — `ORDER_CANCELED_AFTER_PAYMENT` và `ORDER_UNAVAILABLE_AFTER_PAYMENT` — cần `order_status` (Order & Seller) **và** `payment_total > 0` (Payment). Không agent nào tự kết luận được; Policy buộc phải tổng hợp từ hai finding.

Kết quả: mọi root-cause code truy ngược được về agent đã chứng minh nó.

---

## 4. Luồng xử lý một case

```
input/EC_xxx.json
   │
   ▼
Intake ──claim_type──► Coordinator
                          │
              ┌───────────┼───────────┐   (asyncio.gather)
              ▼           ▼           ▼
        Order&Seller   Payment    Delivery
              │           │           │
              └───────────┼───────────┘
                          ▼
                    Finding[] × 3
                          │
                          ▼
                   Policy Agent ──► Draft assessment
                          │
                          ▼
                     Verifier ──┬── PASS ──► output/EC_xxx.json
                                │
                                └── CONFLICT ──► retry Policy (1 lần, kèm bằng chứng)
                                                      │
                                                      └── vẫn lệch → rule engine thắng,
                                                          ghi cả 2 kết luận vào trace,
                                                          confidence × 0.85
```

Critical path: 3 stage LLM. 50 case chạy song song 10 luồng.

**Ngân sách:** ~250 LLM call/lượt chạy (3 intake cached + 150 domain + 50 policy + retry), ước tính 60–90 giây wall-clock, chi phí dưới $0.15.

---

## 5. Contract

### 5.1 A2A envelope

Không agent nào gọi trực tiếp method của agent khác. Mọi handoff qua `AgentRegistry.dispatch()`:

```python
Message(msg_id, task_id, from_agent, to_agent, role, payload, created_at)
AgentCard(name, description, data_scope, inputs, outputs, uses_llm, model)
```

Registry log mọi message vào `logging/trace.jsonl`. `architecture.md` sinh tự động từ agent card nên sơ đồ luôn khớp code.

### 5.2 Finding

```python
Finding(
    agent: str,
    facts: dict,               # số liệu deterministic — tool tính
    observations: list[str],   # LLM: bất thường phát hiện được
    domain_confidence: float,  # LLM: [0,1] độ tin cậy domain này
    evidence_ids: list[str],   # ID dựng từ row thật
)
```

`facts` do Python tính, LLM **không được sửa**. LLM chỉ đóng góp `observations` và `domain_confidence`. Việc tách hai nhóm trường ở tầng schema khiến LLM về mặt cấu trúc không có chỗ can thiệp vào số tiền.

---

## 6. Rule engine

### 6.1 Thứ tự ưu tiên

`rules.py` áp đúng thứ tự README, dừng ở nhánh khớp đầu tiên:

1. `order_status == "canceled"` và `payment_total > 0` → `canceled_order_paid`
2. `order_status == "unavailable"` và `payment_total > 0` → `unavailable_order_paid`
3. Giao sau estimated **và** carrier nhận hàng sau `shipping_limit_date` → `late_delivery_seller`
4. Giao sau estimated **và** carrier nhận hàng không muộn hơn `shipping_limit_date` → `late_delivery_logistics`
5. Có ≥2 payment row và `|payment_total − (item_total + freight_total)| ≤ 0.10` → `valid_split_payment`
6. Giao không muộn hơn estimated và payment khớp → `unsupported_late_claim`

Thứ tự này không phải chi tiết vụn: `valid_split_payment` phải xét **sau** hai nhánh late vì cả 9 case split đều có status `delivered`. Đảo thứ tự sẽ sai. Tương tự, `canceled` phải xét trước nhánh late — đó là nội dung case biên `EC_008`.

### 6.2 Refund và action

| primary_issue | case_status | Responsible | Refund | Action |
|---|---|---|---|---|
| `canceled_order_paid` | `action_required` | `platform` / `OLIST_PLATFORM` | `payment_total` | `issue_full_refund` |
| `unavailable_order_paid` | `action_required` | `platform` / `OLIST_PLATFORM` | `payment_total` | `issue_full_refund` |
| `late_delivery_seller` | `action_required` | `seller` / seller ID vi phạm | `freight_total` | `refund_freight` |
| `late_delivery_logistics` | `action_required` | `logistics_provider` / `LOGISTICS_PROVIDER` | `freight_total` | `refund_freight` |
| `valid_split_payment` | `no_action` | — | `0` | `explain_valid_split_payment` |
| `unsupported_late_claim` | `no_action` | — | `0` | `reject_late_refund` |

### 6.3 Số học

Toàn bộ phép tiền dùng `Decimal` với `ROUND_HALF_UP` 2 chữ số, **không dùng float**. Khảo sát bằng float cho ra `-0.00` ở nhiều case — đúng loại sai số cần loại bỏ. `money.py` giữ toàn bộ số học ở một chỗ: `item_total`, `freight_total`, `payment_total`, `refund`.

### 6.4 Quy ước null timestamp

Timestamp rỗng parse thành `None`. **Mọi phép so sánh có `None` trả `False`** — không kết luận trễ. Trên toàn dataset có 8 order `delivered` thiếu `customer_date`; không rơi vào 50 case này, nhưng quy ước phải rõ để rule engine không crash. Domain agent flag đó là data anomaly và hạ `domain_confidence`.

---

## 7. Confidence

```
confidence = round(base × mean(domain_confidence) × conflict_penalty, 2)
```

- `base = 0.95` khi rule khớp không mơ hồ (đúng với toàn bộ 50 case)
- `mean(domain_confidence)` trung bình từ 3 domain agent; mặc định `1.0` nếu LLM lỗi
- `conflict_penalty = 1.0` nếu Policy LLM đồng ý với rule engine, `0.85` nếu rule engine phải ghi đè

Giá trị luôn clamp về `[0, 1]` và làm tròn 2 chữ số. Đây là kênh duy nhất mà đánh giá của LLM domain agent đi thẳng vào output có tính điểm.

---

## 8. Evidence ID

### 8.1 Dựng và giới hạn

`evidence.py` dựng ID **từ row thật đã đọc**, không ghép string thủ công — nên không thể sinh ID không tồn tại.

Format hợp lệ: `order:<order_id>`, `item:<order_id>:<order_item_id>`, `payment:<order_id>:<payment_sequential>`, `seller:<seller_id>`, `policy:<root_cause_code>`.

Cap 10 evidence. Thứ tự ưu tiên khi cắt: `order:` và `policy:` luôn giữ, sau đó `payment:` → `item:` → `seller:`.

Với 8 case `unavailable` không có item row: chỉ còn `order:` + `payment:` + `policy:`.

### 8.2 Lưu ý về `affected_entities`

`item_ids` và `payment_ids` trong `affected_entities` dùng format **không có prefix**: `<order_id>:<n>`. Chỉ `evidence_ids` mới mang prefix. Khác biệt này dễ nhầm và phải được test riêng.

Cap: 5 ID mỗi entity set, 10 evidence, 3 root cause, 3 responsible party, 5 action.

---

## 9. Error handling

Nguyên tắc: **zip phải đủ đúng 50 file**, nên mọi đường lỗi đều kết thúc bằng một output hợp lệ.

| Lỗi | Xử lý |
|---|---|
| LLM trả JSON sai | Structured output (`json_schema`) → gần như không xảy ra; retry 1 lần |
| LLM timeout / rate limit | Exponential backoff, tối đa 3 lần |
| LLM chết hẳn | `domain_confidence = 1.0`, `observations = []`, rule engine chạy tiếp bình thường |
| Policy LLM lệch rule | Retry kèm bằng chứng → vẫn lệch thì rule engine thắng, penalty `0.85` |
| Verifier fail schema | Rebuild output từ rule engine thuần |
| Case crash bất kỳ | Fallback pure-rule output, ghi `ERROR` vào trace |

Hệ thống suy biến về rule engine deterministic ở mọi tầng — và rule engine đã chứng minh đúng 100% trên bộ 50 case.

---

## 10. Cấu trúc module

```
src/
  a2a/        message.py  card.py  registry.py  trace.py
  agents/     intake.py  coordinator.py  order_seller.py
              payment.py  delivery.py  policy.py  verifier.py
  domain/     loader.py  scope.py  rules.py  evidence.py  money.py
  llm/        client.py  schemas.py
  models.py   main.py
tests/
```

Mỗi file một trách nhiệm, mục tiêu không file nào vượt ~200 dòng. `rules.py` là bảng quyết định thuần, không import gì từ `llm/` — test được độc lập hoàn toàn.

---

## 11. Testing

| Test | Nội dung |
|---|---|
| Golden distribution | 50 case ra đúng `9/9/8/8/8/8`; lệch là regression |
| Schema strict | Pydantic validate cả 50 output, cap limit (5/10/3/3/5), `confidence ∈ [0,1]` |
| Evidence resolvable | Mọi ID trong output resolve ngược về row CSV thật |
| Số học | `\|payment_total − (item_total + freight_total)\| ≤ 0.10` (trừ 8 case `unavailable`) |
| Case biên | `EC_008` (canceled *và* seller trễ hạn) phải ra `canceled_order_paid` |
| Entity format | `item_ids`/`payment_ids` không có prefix; `evidence_ids` có prefix |
| Scope enforcement | Policy Agent truy CSV phải raise `ScopeViolationError` |
| Null timestamp | Order thiếu `customer_date` không crash, không kết luận trễ |

---

## 12. Artifact nộp bài

| Artifact | Nội dung |
|---|---|
| `output/EC_001.json` … `EC_050.json` | Đúng 50 file, không thừa file lạ |
| `logging/trace.jsonl` | Ghi đè mỗi lượt chạy (không append), mọi A2A message |
| `logging/metadata.json` | Model, parameter size, framework, runtime |
| `architecture.md` | Sinh tự động từ agent card: sơ đồ, vai trò, quyền truy cập, luồng handoff |
| `.env` + `.gitignore` | API key không commit; tên model khai trong source code |

### 12.1 Ghi chú về parameter size

OpenAI **không công bố** số tham số của `gpt-4o-mini`. Đề bài yêu cầu model ≤10B và bắt buộc khai `parameter size`. Người dùng đã cân nhắc rủi ro này và quyết định vẫn dùng `gpt-4o-mini`.

`metadata.json` sẽ ghi trung thực: nhà cung cấp không công bố parameter count, kèm ước tính cộng đồng ~8B — không khẳng định con số như thể là chính thức.

Tầng LLM đi qua interface OpenAI-compatible với `base_url` và tên model đọc từ cấu hình, nên đổi sang model open-weight có published size chỉ cần sửa biến môi trường, không sửa code.
