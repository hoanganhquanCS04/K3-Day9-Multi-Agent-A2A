# Pipeline xu ly tranh chap thuong mai dien tu

Tai lieu nay mo ta day du pipeline hien tai cua repository: du lieu di vao dau,
tung agent tao ra gi, cac agent handoff voi nhau nhu the nao, policy duoc ap dung
ra sao, GPT-4o-mini tham gia o dau, va vi sao output cuoi cung co the tai lap va
kiem chung duoc.

## 1. Muc tieu cua pipeline

Moi file `input/EC_xxx.json` dai dien cho mot yeu cau ho tro cua khach hang. Tu
`claimed_order_id`, he thong phai truy xuat cac dong du lieu Olist lien quan va
tao mot file JSON ket luan gom:

- van de chinh va trang thai case;
- order, item, seller va payment lien quan;
- nguyen nhan goc va ben chiu trach nhiem;
- cac evidence ID co the doi chieu ve CSV;
- tong tien hang, phi van chuyen, thanh toan va khoan hoan de xuat;
- hanh dong xu ly theo `EC_POLICY_V1`.

Pipeline duoc thiet ke theo nguyen tac:

1. CSV la nguon su that, khong phai noi dung khieu nai.
2. Rule nghiep vu ro rang phai duoc xu ly deterministic.
3. Moi handoff la structured data, khong phai doan van tu do.
4. Evidence phai co provenance va quan he nhan qua voi ket luan.
5. LLM chi audit; LLM khong duoc tao hay sua output nghiep vu.
6. Output chi duoc ghi sau khi qua hai lan deterministic verification.

## 2. Kien truc tong the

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

Day la multi-agent pipeline chay trong mot Python process. Moi agent la mot class
co ownership ro rang va trao doi bang `dict`. He thong khong khoi tao nhieu
service doc lap va khong dung network de handoff giua cac domain agent.

## 3. Cac file chinh

| File | Vai tro |
| --- | --- |
| `src/main.py` | Dieu phoi toan bo luong chay 50 case |
| `src/data_loader.py` | Doc, index va group cac CSV Olist |
| `src/agents.py` | Coordinator, Order/Seller, Payment, Delivery, Confidence |
| `src/policy.py` | Danh gia rule, priority, refund va action |
| `src/evidence.py` | Tao evidence ID va thu tu canonical |
| `src/output_builder.py` | Lap rap structured facts thanh output schema |
| `src/verifier.py` | Kiem tra schema, facts, policy, entity, evidence, tien |
| `src/llm_reviewer.py` | Goi GPT-4o-mini de audit candidate |
| `src/reconciler.py` | Ghi nhan LLM review, giu deterministic decision |
| `src/config.py` | Doc `.env`, API key va model configuration |
| `src/utils.py` | Decimal money, datetime va unique-list helpers |
| `tests/test_pipeline.py` | Regression, hidden contract va mutation tests |

## 4. Giai doan khoi tao

Khi chay:

```bash
python -m src.main
```

`main()` thuc hien cac buoc khoi tao sau:

1. Doc bien moi truong tu `.env` neu file ton tai.
2. Tao `output/` va `logging/` neu chua co.
3. Xoa cac `output/EC_*.json` cua lan chay truoc.
4. Load du lieu Olist vao bo nho.
5. Khoi tao tat ca agent va helper.
6. Duyet input theo thu tu `EC_001` den `EC_050`.

Model mac dinh la `gpt-4o-mini`. API key doc tu `OPENAI_API_KEY`. Neu khong co
API key, LLM Critic tra `SKIP`; deterministic pipeline van co the tao output.

## 5. Data Store va bundle

`OlistDataStore.load()` chi doc CSV mot lan:

- `olist_orders_dataset.csv` thanh `orders_by_id`;
- `olist_order_items_dataset.csv` thanh `items_by_order`;
- `olist_order_payments_dataset.csv` thanh `payments_by_order`;
- `olist_sellers_dataset.csv` thanh `sellers_by_id`.

Voi moi `order_id`, `get_bundle()` tra:

```python
{
    "order_id": "...",
    "order": {...},
    "items": [{...}, ...],
    "payments": [{...}, ...],
    "sellers": [{...}, ...],
}
```

Bundle la snapshot du lieu dau vao chung cho moi domain agent. Agent khong tu
doc lai CSV, do do cac agent cung phan tich dung mot phien ban facts.

## 6. Coordinator Agent

Coordinator doc input JSON va tao `case_info`:

```python
{
    "case_id": "EC_001",
    "order_id": "<claimed_order_id>",
    "policy_version": "EC_POLICY_V1",
}
```

Neu `claimed_order_id` bi thieu hoac order khong ton tai trong CSV, pipeline dung
ngay bang `ValueError`. Noi dung `customer_request.message` khong duoc dung de
tu tao facts; message chi la claim can kiem tra.

## 7. Order & Seller Agent

Agent nay so huu domain order, item va seller. Dau ra chinh:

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

`item_total_brl` la tong `price`; `freight_total_brl` la tong `freight_value` cua
tat ca item trong order. Seller ID duoc deduplicate va giu thu tu xuat hien dau
tien. Output schema gioi han toi da nam item va nam seller.

Tien duoc cong bang `Decimal`, khong cong truc tiep bang binary float. Ket qua
duoc quantize ve `0.01` voi `ROUND_HALF_UP`.

## 8. Payment Agent

Payment Agent tinh:

```python
{
    "payment_total_brl": 131.94,
    "payment_count": 1,
    "payment_ids": ["<order_id>:1"],
    "source_evidence_ids": ["payment:<order_id>:1"],
}
```

`payment_value` la gia tri cua tung payment row, khong nhan tiep voi
`payment_installments`. Payment IDs bat buoc duoc sort tang dan theo
`payment_sequential` truoc khi dua vao entity va evidence.

Vi du raw CSV co thu tu `2, 1, 3`, output canonical phai la `1, 2, 3`. Day la
normalization contract, khong phai thay doi noi dung thanh toan.

## 9. Delivery Agent

Delivery Agent tao hai facts quyet dinh:

```text
delivered_late
  = order_delivered_customer_date > order_estimated_delivery_date

seller_handoff_late
  = order_delivered_carrier_date > shipping_limit_date cua item
```

Neu mot item co carrier handoff sau `shipping_limit_date`, agent ghi lai item va
seller do trong `late_item_ids` va `late_seller_ids`.

Phan biet trach nhiem:

- `delivered_late = true`, `seller_handoff_late = true`: seller gay cham;
- `delivered_late = true`, `seller_handoff_late = false`: logistics gay cham;
- `delivered_late = false`: claim giao cham khong duoc du lieu ung ho.

Timestamp duoc parse tu format Olist va so sanh truc tiep, khong tu suy dien mui
gio hoac checkpoint khong co trong dataset.

## 10. Payment reconciliation

Payment duoc xem la reconciled neu:

```text
expected = round(item_total_brl + freight_total_brl, 2)
difference = abs(payment_total_brl - expected)
reconciled = difference <= 0.10 BRL
```

Sai so `0.10 BRL` den tu policy. Tat ca phep tinh su dung Decimal-compatible
values de tranh sai so float lam thay doi ket qua o bien.

## 11. Policy Agent va priority

Policy Agent danh gia mot rule-support matrix theo dung thu tu sau:

| Priority | Primary issue | Dieu kien | Responsible party | Refund | Action |
| ---: | --- | --- | --- | ---: | --- |
| 1 | `canceled_order_paid` | status canceled va payment > 0 | platform | payment total | `issue_full_refund` |
| 2 | `unavailable_order_paid` | status unavailable va payment > 0 | platform | payment total | `issue_full_refund` |
| 3 | `late_delivery_seller` | giao cham va seller handoff cham | seller vi pham | freight total | `refund_freight` |
| 4 | `late_delivery_logistics` | giao cham va seller handoff dung han | logistics | freight total | `refund_freight` |
| 5 | `valid_split_payment` | co it nhat 2 payment va reconciled | khong co | 0 | `explain_valid_split_payment` |
| 6 | `unsupported_late_claim` | giao dung han va reconciled | khong co | 0 | `reject_late_refund` |

Rule-support matrix co dang:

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

Neu nhieu rule cung `True`, rule co priority cao hon thang. Vi du order giao dung
han va co nhieu payment hop le co the ung ho ca `valid_split_payment` va
`unsupported_late_claim`; pipeline bat buoc chon `valid_split_payment`.

Policy Agent sau do tao deterministic decision gom issue, status, cause code,
responsible parties, refund va action. LLM khong tham gia buoc nay.

## 12. Confidence Calibration Agent

Confidence Agent chay sau Policy Agent. Agent kiem tra:

```text
decision.primary_issue == rule_evaluation.selected_issue
```

Neu khong khop, pipeline dung va khong cap confidence. Neu khop, decision duoc
copy va gan `confidence = 1.0`.

`1.0` o day mang nghia "ket qua duoc xac dinh hoan toan boi rule va verified
facts", khong phai xac suat do LLM du doan. Verifier se tu choi deterministic
output co confidence khac `1.0`.

## 13. Evidence Composer Agent

Evidence Composer chuyen source-row provenance thanh evidence IDs. Thu tu
canonical:

```text
order -> item -> payment -> seller -> policy
```

Quy tac cu the:

1. Luon them `order:<order_id>`.
2. Them toi da ba item evidence.
3. Them toi da ba payment evidence da sort theo sequence.
4. Chi them seller evidence neu cause la `SELLER_HANDOFF_AFTER_LIMIT`.
5. Giu toi da chin source evidence.
6. Them `policy:<cause_code>` o cuoi, tong toi da muoi evidence.

Seller co the xuat hien trong `affected_entities.seller_ids` nhung khong xuat
hien trong `evidence_ids`. Hai truong nay co y nghia khac nhau:

- affected entity: seller co lien quan toi order;
- causal evidence: seller row truc tiep ho tro ket luan seller gay ra loi.

Vi vay seller evidence chi hop le cho `late_delivery_seller`. Them seller evidence
vao canceled, logistics, split-payment hoac unsupported-claim la false positive.

## 14. Output Builder va candidate output

Output Builder khong phan tich nghiep vu. No chi lap rap cac artifact da duoc agent
tao thanh schema:

```text
assessment
affected_entities
root_cause_analysis
evidence_ids
financial_resolution
resolution_actions
```

Candidate output duoc build truoc LLM de deterministic Verifier co the kiem tra
toan bo contract truoc khi gui bat ky du lieu nao sang model.

## 15. Deterministic Verifier

Verifier kiem tra theo nhieu lop:

### 15.1 Schema va limit

- du bay top-level keys;
- issue va status thuoc enum;
- confidence nam trong `[0, 1]`;
- khong vuot entity/evidence/cause/party/action limits;
- evidence ID dung regex.

### 15.2 Cross-field mapping

- issue phai khop cause code;
- issue phai khop case status;
- issue phai khop resolution action;
- responsible party phai khop issue.

### 15.3 Financial contract

- item, freight va payment totals phai khop facts;
- canceled/unavailable refund bang payment total;
- late-delivery refund bang freight total;
- no-action issues refund bang `0.0`;
- split payment phai co nhieu payment row va reconciled.

### 15.4 Rule va confidence

- output issue phai bang highest-priority selected rule;
- verified deterministic decision phai co confidence `1.0`.

### 15.5 Entity va evidence

- affected entities phai bang cac row trong bundle;
- payment IDs phai o canonical sequence order;
- evidence sequence phai bang Evidence Composer output;
- moi evidence ID phai ton tai trong evidence catalog;
- policy evidence phai khop root cause;
- seller evidence chi duoc xuat khi seller gay cham.

Verifier khong chi kiem tra "JSON hop le". No tinh lai expected contract tu facts
va so sanh exact value, bao gom thu tu mang.

## 16. GPT-4o-mini Critic Agent

LLM nhan:

- order, payment va delivery facts;
- rule-support matrix;
- expected evidence IDs;
- candidate output;
- authoritative audit contract.

Request dung:

```text
model: gpt-4o-mini
temperature: 0
seed: 42
response_format: strict JSON Schema
```

Model chi duoc tra:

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

LLM khong duoc tra patch, ID moi, amount moi, issue moi hay action moi. Neu API
loi, timeout, tra sai JSON, hoac khong co key, agent tra `ERROR`/`SKIP` artifact
thay vi lam pipeline mat deterministic facts.

## 17. Reconciliation Agent

Reconciliation Agent co chu dich bao thu:

```python
final_decision = candidate_decision
llm_output_applied = False
review_required = llm_verdict == "REVIEW"
```

Neu LLM bat dong, y kien duoc ghi vao trace de con nguoi xem. Model khong co
quyen thay doi submitted output. Cach nay giu duoc tinh audit cua multi-agent
nhung loai bo kha nang LLM hallucination lam hong ket qua deterministic.

## 18. Final build va final verification

Sau reconciliation, pipeline:

1. Compose lai evidence theo final cause.
2. Build lai final output.
3. Chay Verifier lan hai.
4. Ghi `output/EC_xxx.json` neu tat ca check deu pass.

Hai verifier gate bao ve hai bien:

- pre-LLM gate chung minh candidate ban dau dung;
- final gate chung minh output sau audit/reconciliation van dung.

## 19. Trace va metadata

Moi case tao mot dong JSON trong `logging/trace.jsonl`, bao gom:

- case va order ID;
- danh sach agent da tham gia;
- full rule-support matrix;
- deterministic issue;
- LLM verdict, reason va field checks;
- LLM output co duoc ap dung hay khong;
- final issue, status, refund va execution status.

Trace duoc ghi vao `trace.jsonl.tmp`. Chi khi du 50 case, file tam moi replace
`trace.jsonl`. Neu process bi timeout giua chung, trace hoan chinh truoc do khong
bi ghi de boi mot file nua vo.

`logging/metadata.json` ghi model, provider, framework, runtime, policy version
va thoi gian generate.

## 20. Vi du EC_001

Facts tu CSV:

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

Domain analysis:

```text
delivered_late = true
seller_handoff_late = true
payment_reconciled = true
```

Policy selection:

```text
primary_issue = late_delivery_seller
cause = SELLER_HANDOFF_AFTER_LIMIT
responsible party = seller f7496d659ca9fdaf323c0aae84176632
refund = freight total = 12.04 BRL
action = refund_freight
confidence = 1.0
```

Evidence:

```text
order:e2a03ccf5ea816036608b2d8c3ab8e60
item:e2a03ccf5ea816036608b2d8c3ab8e60:1
payment:e2a03ccf5ea816036608b2d8c3ab8e60:1
seller:f7496d659ca9fdaf323c0aae84176632
policy:SELLER_HANDOFF_AFTER_LIMIT
```

LLM audit co the `ACCEPT` hoac `REVIEW`, nhung deterministic final decision van
la ket qua tren neu hai Verifier gate deu pass.

## 21. Test strategy

`tests/test_pipeline.py` bao gom:

1. Build va strict-verify tat ca 50 case.
2. Regression cho order co ba item de khong mat evidence.
3. Hidden contract test:
   - confidence luon `1.0`;
   - payment sequence luon tang dan;
   - seller evidence chi co trong seller-caused issue.
4. Mutation tests co tinh sua:
   - evidence;
   - refund;
   - affected seller;
   - primary issue;
   - responsible party.
5. Strict JSON Schema test cho LLM audit.

Chay test:

```bash
python -m unittest discover -s tests -v
```

## 22. Dieu pipeline khong lam

- Khong hardcode decision theo `EC_001` den `EC_050`.
- Khong dung customer message de tao su kien khong co trong CSV.
- Khong suy dien refund transaction vi dataset khong co refund ledger.
- Khong suy dien tracking checkpoint theo item.
- Khong cho LLM sinh evidence ID.
- Khong cho LLM thay policy priority.
- Khong cho LLM ghi output truc tiep.

Case IDs chi xuat hien trong tests de regression. Production logic chi phu thuoc
vao order facts, payment facts, delivery facts va `EC_POLICY_V1`.

## 23. Vi sao pipeline co the tai lap

Voi cung input va CSV, deterministic agents luon tao cung:

- totals;
- booleans delivery/payment;
- selected rule;
- responsible party;
- refund/action;
- entity order;
- evidence sequence;
- confidence.

LLM verdict co the khac trong mot so lan chay, nhung `llm_output_applied` luon
`false`, nen output submitted khong thay doi. Day la ranh gioi giua decision path
va audit path trong kien truc hien tai.
