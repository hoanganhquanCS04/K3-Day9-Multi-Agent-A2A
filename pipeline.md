# Pipeline xử lý tranh chấp thương mại điện tử

Tài liệu này trình bày chi tiết pipeline hiện tại của repository: dữ liệu đi vào
từ đâu, từng agent tạo ra artifact gì, các agent handoff với nhau như thế nào,
policy được áp dụng ra sao, GPT-4o-mini tham gia ở đâu và vì sao output cuối cùng
có thể tái lập, kiểm chứng và đạt đầy đủ submission contract.

## 1. Mục tiêu bài toán

Mỗi file `input/EC_xxx.json` đại diện cho một yêu cầu hỗ trợ của khách hàng. Từ
`claimed_order_id`, hệ thống phải truy xuất dữ liệu Olist liên quan và tạo một
file JSON kết luận gồm:

- vấn đề chính và trạng thái xử lý của case;
- order, item, seller và payment liên quan;
- nguyên nhân gốc và bên chịu trách nhiệm;
- evidence IDs có thể đối chiếu trực tiếp về CSV;
- tổng tiền hàng, phí vận chuyển, thanh toán và khoản hoàn đề xuất;
- hành động xử lý theo `EC_POLICY_V1`.

Customer message là một claim cần điều tra, không phải nguồn sự thật. Dataset
Olist mới là nguồn xác minh cho trạng thái đơn, payment, thời điểm giao hàng và
seller shipping limit.

## 2. Các nguyên tắc cốt lõi

Pipeline được thiết kế theo sáu nguyên tắc:

1. CSV là nguồn sự thật, không tự tạo sự kiện ngoài dataset.
2. Rule nghiệp vụ rõ ràng phải được xử lý bằng code deterministic.
3. Mỗi agent chỉ sở hữu một domain và handoff bằng structured data.
4. Evidence phải có provenance và quan hệ nhân quả với kết luận.
5. LLM chỉ audit; LLM không được sửa output nghiệp vụ.
6. Output chỉ được ghi sau khi qua hai lần deterministic verification.

Điểm số 100 không đến từ việc model đoán đúng 50 case. Nó đến từ việc rule engine
đúng, các normalization contract đúng và Verifier khóa toàn bộ invariant trước
khi ghi output.

## 3. Sơ đồ xử lý tổng thể

```text
input/EC_xxx.json
        |
        v
Coordinator Agent
        |
        v
OlistDataStore.get_bundle(order_id)
        |
        +--------------------+--------------------+
        |                    |                    |
        v                    v                    v
Order & Seller Agent   Payment Agent        Delivery Agent
        |                    |                    |
        +--------------------+--------------------+
                             |
                             v
                     Structured facts
                             |
                             v
                        Policy Agent
                             |
                             v
                 Confidence Calibration Agent
                             |
                             v
                   Evidence Composer Agent
                             |
                             v
                  OutputBuilder (candidate)
                             |
                             v
                   Verifier (pre-LLM gate)
                             |
                             v
                    GPT-4o-mini Critic
                             |
                             v
                    Reconciliation Agent
                             |
                             v
              Evidence + OutputBuilder (final)
                             |
                             v
                     Verifier (final gate)
                             |
               +-------------+-------------+
               |                           |
               v                           v
       output/EC_xxx.json          logging/trace.jsonl
```

Đây là multi-agent pipeline chạy trong một Python process. Mỗi agent là một
class có ownership rõ ràng. Handoff là các dictionary có schema ngầm định, không
phải network call giữa nhiều service và không phải hội thoại văn bản tự do.

## 4. Bản đồ source code

| File | Vai trò |
| --- | --- |
| `src/main.py` | Điều phối toàn bộ lượt chạy và handoff giữa các agent |
| `src/data_loader.py` | Đọc, index và group dữ liệu Olist |
| `src/agents.py` | Coordinator, Order/Seller, Payment, Delivery, Confidence |
| `src/policy.py` | Rule support, priority, refund và action |
| `src/evidence.py` | Tạo evidence IDs và canonical ordering |
| `src/output_builder.py` | Lắp structured artifacts thành output schema |
| `src/verifier.py` | Kiểm tra schema, facts, entities, evidence và policy |
| `src/llm_reviewer.py` | Gọi GPT-4o-mini để audit candidate |
| `src/reconciler.py` | Ghi nhận audit nhưng giữ deterministic decision |
| `src/config.py` | Đọc `.env`, API key và model configuration |
| `src/utils.py` | Decimal money, datetime và unique-list helpers |
| `tests/test_pipeline.py` | Regression, hidden contract và mutation tests |

## 5. Giai đoạn khởi tạo

Pipeline được chạy bằng:

```bash
python -m src.main
```

`main()` thực hiện lần lượt:

1. Đọc biến môi trường từ `.env` nếu file tồn tại.
2. Tạo `output/` và `logging/` nếu chưa có.
3. Xóa các `output/EC_*.json` của lượt chạy trước.
4. Load và index dữ liệu Olist vào bộ nhớ.
5. Khởi tạo các agent, Verifier và OutputBuilder.
6. Duyệt input theo thứ tự tên file từ `EC_001` đến `EC_050`.

Model mặc định là `gpt-4o-mini`. API key được đọc từ `OPENAI_API_KEY`. Nếu không
có key, LLM Critic trả `SKIP`; phần deterministic vẫn có thể sinh output.

## 6. OlistDataStore và evidence bundle

`OlistDataStore.load()` chỉ đọc CSV một lần:

- `olist_orders_dataset.csv` thành `orders_by_id`;
- `olist_order_items_dataset.csv` thành `items_by_order`;
- `olist_order_payments_dataset.csv` thành `payments_by_order`;
- `olist_sellers_dataset.csv` thành `sellers_by_id`.

Với mỗi `order_id`, `get_bundle()` trả một snapshot:

```python
{
    "order_id": "...",
    "order": {...},
    "items": [{...}, ...],
    "payments": [{...}, ...],
    "sellers": [{...}, ...],
}
```

Tất cả domain agent nhận cùng bundle. Không agent nào tự đọc lại CSV, vì vậy các
agent luôn phân tích cùng một phiên bản facts.

## 7. Coordinator Agent

Coordinator đọc input JSON và tạo `case_info`:

```python
{
    "case_id": "EC_001",
    "order_id": "<claimed_order_id>",
    "policy_version": "EC_POLICY_V1",
}
```

Nếu thiếu `claimed_order_id`, Coordinator dừng bằng `ValueError`. Sau khi nhận
`case_info`, `main()` lấy bundle và cũng dừng nếu order không tồn tại.

Pipeline không phân loại case dựa trên từ khóa trong customer message. Message
chỉ mô tả claim; kết luận được xác định từ order ID và dữ liệu CSV.

## 8. Order & Seller Agent

Agent này sở hữu domain order, item và seller. Nó tạo artifact dạng:

```python
{
    "order_exists": True,
    "order_status": "delivered",
    "item_total_brl": 119.90,
    "freight_total_brl": 12.04,
    "seller_ids": ["..."],
    "item_ids": ["<order_id>:1"],
    "source_evidence_ids": [...],
}
```

Các phép tính:

```text
item_total_brl = tổng price của tất cả item
freight_total_brl = tổng freight_value của tất cả item
```

Seller IDs được deduplicate và giữ thứ tự xuất hiện đầu tiên. Item IDs dùng định
dạng `<order_id>:<order_item_id>`. Output schema giới hạn tối đa năm item và năm
seller.

Tiền được cộng bằng `Decimal`, sau đó quantize về `0.01` với
`ROUND_HALF_UP`. Cách này tránh sai số binary float ở bước cộng và làm tròn.

## 9. Payment Agent

Payment Agent tạo:

```python
{
    "payment_total_brl": 131.94,
    "payment_count": 1,
    "payment_ids": ["<order_id>:1"],
    "source_evidence_ids": ["payment:<order_id>:1"],
}
```

`payment_total_brl` là tổng `payment_value` của các payment rows. Không nhân
`payment_value` với `payment_installments`, vì payment value đã là giá trị của
payment row.

Trước khi tạo entity hoặc evidence, payment rows được sắp xếp tăng dần theo
`payment_sequential`:

```text
Raw CSV order:       2, 1, 3
Canonical output:    1, 2, 3
```

Đây là normalization contract. Nó không thay đổi số tiền, nhưng bảo đảm output
có thứ tự ổn định và khớp submission schema.

## 10. Delivery Agent

Delivery Agent tạo hai facts chính:

```text
delivered_late
  = order_delivered_customer_date > order_estimated_delivery_date

seller_handoff_late
  = order_delivered_carrier_date > shipping_limit_date của item
```

Nếu carrier nhận hàng sau `shipping_limit_date`, agent ghi item và seller tương
ứng vào `late_item_ids` và `late_seller_ids`.

Ba trường hợp trách nhiệm:

- Giao khách muộn và seller handoff muộn: seller chịu trách nhiệm.
- Giao khách muộn nhưng seller handoff đúng hạn: logistics chịu trách nhiệm.
- Giao khách đúng hạn: claim giao muộn không được dữ liệu ủng hộ.

Timestamp được parse từ định dạng Olist và so sánh trực tiếp. Pipeline không tự
suy diễn timezone hoặc tracking checkpoint không có trong dataset.

## 11. Payment reconciliation

Payment được coi là reconciled khi:

```text
expected = round(item_total_brl + freight_total_brl, 2)
difference = abs(payment_total_brl - expected)
reconciled = difference <= 0.10 BRL
```

Sai số `0.10 BRL` đến từ `EC_POLICY_V1`. Tất cả giá trị tham gia phép tính được
chuyển qua Decimal-compatible representation.

## 12. Policy Agent và thứ tự ưu tiên

Policy Agent đánh giá toàn bộ rule theo đúng thứ tự:

| Priority | Primary issue | Điều kiện | Party | Refund | Action |
| ---: | --- | --- | --- | ---: | --- |
| 1 | `canceled_order_paid` | canceled và payment > 0 | platform | payment total | `issue_full_refund` |
| 2 | `unavailable_order_paid` | unavailable và payment > 0 | platform | payment total | `issue_full_refund` |
| 3 | `late_delivery_seller` | giao muộn và seller handoff muộn | seller vi phạm | freight total | `refund_freight` |
| 4 | `late_delivery_logistics` | giao muộn, seller handoff đúng hạn | logistics | freight total | `refund_freight` |
| 5 | `valid_split_payment` | ít nhất 2 payment và reconciled | không có | 0 | `explain_valid_split_payment` |
| 6 | `unsupported_late_claim` | giao đúng hạn và reconciled | không có | 0 | `reject_late_refund` |

Kết quả đánh giá có dạng:

```python
{
    "supported_rules": {
        "canceled_order_paid": False,
        "unavailable_order_paid": False,
        "late_delivery_seller": True,
        "late_delivery_logistics": False,
        "valid_split_payment": False,
        "unsupported_late_claim": False,
    },
    "selected_issue": "late_delivery_seller",
    "payment_reconciled": True,
}
```

Nếu nhiều rule cùng đúng, rule có priority cao hơn thắng. Ví dụ order giao đúng
hạn và có nhiều payment hợp lệ có thể đồng thời hỗ trợ `valid_split_payment` và
`unsupported_late_claim`; pipeline phải chọn `valid_split_payment`.

Sau khi chọn issue, Policy Agent ánh xạ deterministic sang:

- `case_status`;
- `cause_code`;
- `responsible_parties`;
- `recommended_refund_brl`;
- `resolution_actions`.

LLM không tham gia bước chọn policy.

## 13. Confidence Calibration Agent

Confidence Agent chạy sau Policy Agent và kiểm tra:

```text
decision.primary_issue == rule_evaluation.selected_issue
```

Nếu không khớp, pipeline dừng. Nếu khớp, agent copy decision và gán:

```python
confidence = 1.0
```

`1.0` có nghĩa quyết định được xác định hoàn toàn bằng verified CSV facts và
deterministic policy. Đây không phải xác suất do LLM dự đoán. Final Verifier sẽ
từ chối verified deterministic output có confidence khác `1.0`.

## 14. Evidence Composer Agent

Evidence Composer chuyển source-row provenance thành evidence IDs theo thứ tự:

```text
order -> item -> payment -> seller -> policy
```

Quy tắc cụ thể:

1. Luôn thêm `order:<order_id>`.
2. Thêm tối đa ba item evidence.
3. Thêm tối đa ba payment evidence đã sort theo sequence.
4. Chỉ thêm seller evidence nếu cause là `SELLER_HANDOFF_AFTER_LIMIT`.
5. Giữ tối đa chín source evidence.
6. Thêm `policy:<cause_code>` ở cuối.
7. Tổng evidence không vượt quá mười IDs.

### Affected entity khác causal evidence

Seller có thể xuất hiện trong `affected_entities.seller_ids` nhưng không xuất
hiện trong `evidence_ids`:

- affected entity trả lời: seller nào liên quan tới order;
- causal evidence trả lời: dòng nào trực tiếp chứng minh nguyên nhân.

Seller evidence chỉ hợp lệ khi seller handoff sau giới hạn. Thêm seller evidence
vào canceled, unavailable, logistics, split payment hoặc unsupported claim là
false positive.

### Ví dụ split payment

```text
order:<id>
item:<id>:1
payment:<id>:1
payment:<id>:2
policy:MULTIPLE_PAYMENTS_RECONCILED
```

Không có seller evidence vì seller không phải nguyên nhân của split payment.

## 15. Output Builder

OutputBuilder không phân tích nghiệp vụ. Nó chỉ lắp các artifact đã được agent
tạo thành schema cuối:

```text
assessment
affected_entities
root_cause_analysis
evidence_ids
financial_resolution
resolution_actions
```

Builder nhận:

- `case_info` từ Coordinator;
- entity và totals từ domain agents;
- issue, cause, party, refund và action từ Policy Agent;
- confidence từ Confidence Agent;
- evidence từ Evidence Composer.

Candidate được build trước LLM để Verifier kiểm tra toàn bộ deterministic
contract trước khi gửi candidate sang model.

## 16. Deterministic Verifier

Verifier không chỉ kiểm tra JSON hợp lệ. Nó dựng lại expected contract từ facts
và bundle rồi so sánh exact value, kể cả thứ tự của arrays.

### 16.1 Schema và giới hạn

- Có đủ bảy top-level keys.
- Issue và status thuộc enum cho phép.
- Confidence nằm trong `[0, 1]`.
- Entity sets không vượt quá năm phần tử.
- Evidence không vượt quá mười IDs.
- Root causes, parties và actions không vượt giới hạn.
- Evidence IDs đúng regex.

### 16.2 Cross-field mapping

- Issue phải khớp cause code.
- Issue phải khớp case status.
- Issue phải khớp resolution action.
- Responsible party phải khớp issue.

### 16.3 Financial contract

- Item, freight và payment totals phải khớp domain facts.
- Canceled/unavailable refund bằng payment total.
- Late delivery refund bằng freight total.
- No-action issues refund bằng `0.0`.
- Split payment phải có nhiều payment rows và reconciled.

### 16.4 Rule và confidence

- Output issue phải bằng highest-priority selected rule.
- Verified deterministic decision phải có confidence `1.0`.

### 16.5 Entity contract

- Order ID phải là order trong bundle.
- Item IDs phải khớp item rows.
- Seller IDs phải khớp unique sellers.
- Payment IDs phải khớp payment rows và đúng canonical sequence order.

### 16.6 Evidence contract

- Evidence sequence phải bằng Evidence Composer output.
- Mỗi evidence ID phải tồn tại trong evidence catalog.
- Policy evidence phải khớp root cause.
- Không được mất item/payment cần thiết.
- Không được có seller evidence ngoài seller-caused late delivery.

## 17. GPT-4o-mini Critic Agent

LLM nhận:

- order, payment và delivery facts;
- rule-support matrix;
- expected evidence IDs;
- candidate output;
- authoritative audit contract.

Request được cấu hình:

```text
model: gpt-4o-mini
temperature: 0
seed: 42
response_format: strict JSON Schema
```

Model chỉ được trả:

```python
{
    "verdict": "ACCEPT" | "REVIEW",
    "reason": "...",
    "field_checks": {
        "assessment": "PASS" | "REVIEW",
        "affected_entities": "PASS" | "REVIEW",
        "root_cause": "PASS" | "REVIEW",
        "evidence": "PASS" | "REVIEW",
        "financial": "PASS" | "REVIEW",
        "actions": "PASS" | "REVIEW",
    },
    "evidence_issues": [...],
}
```

Model không được trả patch, ID mới, amount mới, issue mới, party mới hoặc action
mới. Nếu API lỗi, timeout, trả sai JSON hoặc không có API key, agent trả artifact
`ERROR` hoặc `SKIP` thay vì thay đổi deterministic facts.

## 18. Reconciliation Agent

Reconciliation Agent giữ trust boundary rõ ràng:

```python
final_decision = candidate_decision
llm_output_applied = False
review_required = llm_verdict == "REVIEW"
```

Nếu LLM không đồng ý, ý kiến được ghi vào trace để con người xem. LLM không có
quyền thay đổi output nộp bài. Thiết kế này giữ được audit trail của multi-agent
nhưng không cho hallucination đi vào decision path.

## 19. Final build và final verification

Sau reconciliation, pipeline:

1. Compose lại evidence theo final cause.
2. Build lại final output.
3. Chạy Verifier lần thứ hai.
4. Chỉ ghi `output/EC_xxx.json` khi mọi check đều pass.

Hai cổng xác minh có mục đích khác nhau:

- Pre-LLM gate chứng minh candidate ban đầu đúng.
- Final gate chứng minh output sau audit/reconciliation vẫn đúng.

## 20. Trace và metadata

Mỗi case tạo một dòng trong `logging/trace.jsonl`, gồm:

- case ID và order ID;
- danh sách agent tham gia;
- full rule-support matrix;
- deterministic issue;
- LLM verdict, reason và field checks;
- LLM output có được áp dụng hay không;
- final issue, status, refund và execution status.

Trace được ghi vào `trace.jsonl.tmp`. Chỉ khi xử lý xong toàn bộ case, file tạm
mới replace `trace.jsonl`. Nếu process timeout giữa chừng, trace hoàn chỉnh của
lượt chạy trước không bị ghi đè bằng file nửa vời.

`logging/metadata.json` ghi model, provider, framework, runtime, policy version
và thời điểm generate.

## 21. Ví dụ đầy đủ với EC_001

### 21.1 Dữ liệu nguồn

```text
order_status: delivered
delivered_customer: 2017-12-15 18:56:35
estimated_delivery: 2017-12-12 00:00:00
carrier_handoff: 2017-12-13 13:45:24
seller_shipping_limit: 2017-12-04 11:50:50
item price: 119.90
freight: 12.04
payment: 131.94
```

### 21.2 Domain facts

```text
delivered_late = true
seller_handoff_late = true
payment_reconciled = true
```

Giải thích:

- Khách nhận hàng sau ngày estimated delivery.
- Carrier nhận hàng sau shipping limit của seller.
- Payment bằng item price cộng freight.

### 21.3 Policy decision

```text
primary_issue = late_delivery_seller
case_status = action_required
cause = SELLER_HANDOFF_AFTER_LIMIT
responsible party = seller f7496d659ca9fdaf323c0aae84176632
refund = freight total = 12.04 BRL
action = refund_freight
confidence = 1.0
```

### 21.4 Evidence

```text
order:e2a03ccf5ea816036608b2d8c3ab8e60
item:e2a03ccf5ea816036608b2d8c3ab8e60:1
payment:e2a03ccf5ea816036608b2d8c3ab8e60:1
seller:f7496d659ca9fdaf323c0aae84176632
policy:SELLER_HANDOFF_AFTER_LIMIT
```

Seller evidence xuất hiện vì seller trực tiếp gây ra late handoff. Nếu đây là
`late_delivery_logistics`, seller vẫn có thể nằm trong affected entities nhưng
seller evidence sẽ bị loại khỏi causal evidence.

### 21.5 LLM audit

LLM có thể trả `ACCEPT` hoặc `REVIEW`. Dù verdict nào, final decision vẫn là kết
quả deterministic ở trên nếu hai Verifier gate đều pass.

## 22. Test strategy

`tests/test_pipeline.py` bao gồm:

1. Build và strict-verify toàn bộ 50 case.
2. Regression test cho order có ba item để không mất evidence.
3. Hidden contract tests:
   - confidence luôn `1.0`;
   - payment sequence luôn tăng dần;
   - seller evidence chỉ có trong seller-caused issue.
4. Mutation tests cố tình sửa:
   - evidence;
   - refund;
   - affected seller;
   - primary issue;
   - responsible party.
5. Strict JSON Schema test cho LLM audit.

Chạy test:

```bash
python -m unittest discover -s tests -v
```

Mutation tests chứng minh Verifier không chỉ kiểm tra happy path. Một output có
schema hợp lệ nhưng sai nghiệp vụ vẫn bị từ chối.

## 23. Các submission contract quan trọng

Ba normalization contract có ảnh hưởng trực tiếp tới output:

### 23.1 Confidence

Mọi official case đều được xác định hoàn toàn bằng verified rule, do đó
confidence phải là `1.0`.

### 23.2 Payment ordering

`affected_entities.payment_ids` và payment evidence phải được sort theo
`payment_sequential`, không giữ thứ tự ngẫu nhiên trong CSV.

### 23.3 Causal seller evidence

Seller evidence chỉ được phép xuất hiện khi cause là
`SELLER_HANDOFF_AFTER_LIMIT`. Việc seller liên quan tới order không tự động biến
seller row thành evidence cho nguyên nhân.

Các contract này là rule tổng quát. Production source không chứa điều kiện theo
`EC_001` đến `EC_050`.

## 24. Những việc pipeline không làm

- Không hardcode decision theo case ID.
- Không dùng customer message để tạo facts không có trong CSV.
- Không suy diễn refund transaction vì dataset không có refund ledger.
- Không suy diễn tracking checkpoint theo item.
- Không nhân payment value với installments.
- Không cho LLM sinh evidence ID.
- Không cho LLM thay đổi policy priority.
- Không cho LLM ghi output trực tiếp.

Case IDs chỉ xuất hiện trong regression tests để khóa lỗi đã biết. Production
logic chỉ phụ thuộc vào order facts, payment facts, delivery facts và
`EC_POLICY_V1`.

## 25. Failure handling

| Tình huống | Hành vi |
| --- | --- |
| Thiếu claimed order ID | Coordinator raise `ValueError` |
| Order không tồn tại | Main dừng case bằng `ValueError` |
| Sai schema hoặc mapping | Verifier raise `ValueError` |
| Sai totals/refund | Verifier raise `ValueError` |
| Evidence không tồn tại | Verifier raise `ValueError` |
| Evidence sai thứ tự | Verifier raise `ValueError` |
| LLM HTTP error | Critic trả `ERROR`, không sửa decision |
| LLM timeout | Critic trả `ERROR`, không sửa decision |
| Không có API key | Critic trả `SKIP`, deterministic path vẫn chạy |
| LLM trả `REVIEW` | Ghi trace, không áp dụng output của LLM |

## 26. Vì sao pipeline có thể tái lập

Với cùng input và CSV, deterministic agents luôn tạo cùng:

- monetary totals;
- delivery/payment booleans;
- rule-support matrix;
- selected issue;
- responsible party;
- refund và action;
- entity ordering;
- evidence sequence;
- confidence.

LLM verdict có thể khác trong một số lượt chạy, nhưng
`llm_output_applied = false`, nên submitted output không thay đổi. Đây là ranh
giới rõ ràng giữa decision path và audit path.

```text
Decision path: CSV -> facts -> policy -> normalization -> verifier -> output
Audit path:                                candidate -> LLM -> trace
```

## 27. Artifact đầu ra

Sau một lượt chạy thành công:

- `output/EC_001.json` đến `output/EC_050.json` chứa final decisions;
- `logging/trace.jsonl` chứa 50 trace records;
- `logging/metadata.json` chứa runtime metadata;
- `output.zip` là archive nộp bài, chứa đúng thư mục `output/` và 50 JSON.

Pipeline không tự đóng ZIP trong `main.py`. ZIP được tạo sau khi output đã qua
xác minh và phải được kiểm tra để không chứa `.gitkeep`, trace, metadata, source
code hoặc file lạ.
