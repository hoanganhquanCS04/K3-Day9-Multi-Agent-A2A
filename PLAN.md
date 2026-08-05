# PLAN — Day 09: Multi-Agent E-commerce Dispute Resolution

> Chốt ngày 2026-08-05. Kiến trúc: **LangGraph**, LLM đề xuất — **code deterministic quyết định cuối**.

---

## 0. Quyết định model — chạy qua API (không cài local)

**Ràng buộc:** đề mục 9.1 — mỗi agent **≤ 10B params**, và `metadata.json` phải khai `parameter_size` trung thực.

**Proxy yescale sẵn trong `.env` KHÔNG dùng được.** Đã probe `GET /v1/models` bằng SDK `openai` — key hoạt động, trả 77 model, nhưng không có model nào ≤10B:

```
gpt-5.x / gpt-4.x / o3 / o4-mini · claude-* · gemini-* · grok-*
deepseek-v3 (671B MoE) · qwen3.7-max · MiniMax-M2.7/M3
```

Toàn bộ closed-weight, không công bố param, chắc chắn >10B.

> Lưu ý: probe bằng `urllib` trả `403 code 1010` — Cloudflare chặn User-Agent, **không phải sai key**. Qua SDK thì bình thường.

**→ Cần một API key ≤10B (T0.1). Khuyến nghị Groq:**

| Provider | Model | Params | Ghi chú |
|---|---|---|---|
| **Groq** (khuyến nghị) | `llama-3.1-8b-instant` | 8B công khai | Free tier, nhanh nhất, OpenAI-compatible → dùng luôn SDK `openai`, chỉ đổi `base_url`. Đăng ký ~2 phút tại console.groq.com |
| OpenRouter | `meta-llama/llama-3.1-8b-instruct:free` | 8B | Free nhưng rate limit tier free thất thường khi chạy dồn |
| Cerebras | `llama3.1-8b` | 8B | Free tier, rất nhanh |

Cả 3 đều OpenAI-compatible → `src/llm/client.py` viết một lần, đổi provider chỉ sửa `src/config.py`.

**Vì chạy API, không phải local:** không tốn thời gian cài/pull, không phụ thuộc phần cứng (máy này chỉ có Intel Iris Xe, không GPU rời — chạy 7B local sẽ mất ~100 phút cho 50 case, quá rủi ro trong 3h thi). Chạy API với concurrency 4–6 thì **50 case xong trong ~3–5 phút**, thừa thời gian chạy lại nhiều lần.

**Rủi ro khác cần xử ngay:**
- Thư mục hiện **chưa phải git repo**, chưa có `.gitignore`, mà `.env` đang chứa API key thật → phải `git init` + ignore `.env` **trước** commit đầu tiên. Key trong `.env` nên rotate nếu repo dùng chung nhóm.
- `individual_5SoCuoiMHV_HoVaTen.md` mục 7 hỏi về **Crossref / vector index / retrieval** — nội dung của lab RAG, không phải lab này. Cần hỏi giảng viên hoặc trả lời quy chiếu sang pipeline dispute (xem T5.4).

---

## 1. Nguyên tắc thiết kế

1. **Code là trọng tài.** Policy engine deterministic quyết `primary_issue`, tiền và ID. LLM agent đọc evidence có cấu trúc rồi đưa đề xuất + lý giải trong domain của mình. Lệch nhau → ghi `discrepancy` vào trace, lấy theo code.
   *Lý do:* 40% điểm (financial 20% + entities 20%) nằm ở so sánh timestamp và cộng tiền 2 chữ số thập phân — model 8B làm việc này không đáng tin.
2. **Không bịa.** Mọi `evidence_id` phải dựng được từ CSV; Verifier kiểm tra tồn tại thật trước khi ghi file. Evidence sai định dạng/không tồn tại = false positive.
3. **Handoff thật.** 3 domain agent chạy song song, fan-in về Policy → Verifier. Mỗi lượt trao đổi là 1 dòng `trace.jsonl`.
4. **Least privilege.** Mỗi agent chỉ được whitelist đúng bảng CSV cần dùng (bảng ở §3) — đây là phần "quyền truy cập" trong `architecture.md`.

---

## 2. Kiến trúc LangGraph

```
                    ┌─────────────────┐
   input/EC_xxx ───►│  Coordinator    │  parse case, resolve order_id
                    └────────┬────────┘
              ┌──────────────┼──────────────┐        (fan-out, song song)
              ▼              ▼              ▼
     ┌────────────────┐ ┌──────────┐ ┌──────────────┐
     │ Order & Seller │ │ Payment  │ │  Delivery    │
     │     Agent      │ │  Agent   │ │   Agent      │
     └────────┬───────┘ └────┬─────┘ └──────┬───────┘
              └──────────────┼──────────────┘        (fan-in)
                             ▼
                    ┌─────────────────┐
                    │  Policy Agent   │  EC_POLICY_V1 ladder (deterministic)
                    └────────┬────────┘
                             ▼
                    ┌─────────────────┐   fail
                    │ Verifier Agent  │────────┐  schema · ID tồn tại · caps
                    └────────┬────────┘        │  · math · rounding
                             │ pass            │
                             │   ┌─────────────┘
                             │   ▼ repair (tối đa 1 vòng)
                             ▼
                      output/EC_xxx.json  +  logging/trace.jsonl
```

**Mỗi domain agent = tool deterministic (pandas) → fact có cấu trúc → LLM đọc fact, trả finding JSON của domain mình.**

### Ma trận quyền truy cập

| Agent | orders | order_items | sellers | order_payments | products | Ghi ra |
|---|:--:|:--:|:--:|:--:|:--:|---|
| Coordinator | id only | — | — | — | — | case context |
| Order & Seller | ✓ | ✓ | ✓ | — | ✓ | `order_finding` |
| Payment | — | price, freight | — | ✓ | — | `payment_finding` |
| Delivery | ✓ | shipping_limit_date | — | — | — | `delivery_finding` |
| Policy | — | — | — | — | — | `verdict` (chỉ đọc 3 finding) |
| Verifier | read-only (kiểm tra tồn tại ID) | | | | | `validation_report` |

> `geolocation` (62MB) **không load** — không rule nào cần. Tiết kiệm ~20s/lần khởi động.

---

## 3. Policy ladder — EC_POLICY_V1 (áp dụng đúng thứ tự, dừng ở rule khớp đầu tiên)

| # | primary_issue | Điều kiện | Party | Refund | Action | root_cause |
|:-:|---|---|---|---|---|---|
| 1 | `canceled_order_paid` | `status=canceled` ∧ `payment_total>0` | platform / `OLIST_PLATFORM` | payment_total | `issue_full_refund` | `ORDER_CANCELED_AFTER_PAYMENT` |
| 2 | `unavailable_order_paid` | `status=unavailable` ∧ `payment_total>0` | platform / `OLIST_PLATFORM` | payment_total | `issue_full_refund` | `ORDER_UNAVAILABLE_AFTER_PAYMENT` |
| 3 | `late_delivery_seller` | `delivered_customer > estimated` ∧ `delivered_carrier > shipping_limit` | seller / seller_id vi phạm | freight_total | `refund_freight` | `SELLER_HANDOFF_AFTER_LIMIT` |
| 4 | `late_delivery_logistics` | `delivered_customer > estimated` ∧ `delivered_carrier ≤ shipping_limit` | logistics_provider / `LOGISTICS_PROVIDER` | freight_total | `refund_freight` | `CARRIER_DELIVERED_AFTER_ESTIMATE` |
| 5 | `valid_split_payment` | `≥2 payment row` ∧ `|payment_total − (item+freight)| ≤ 0.10` | — | 0 | `explain_valid_split_payment` | `MULTIPLE_PAYMENTS_RECONCILED` |
| 6 | `unsupported_late_claim` | `delivered_customer ≤ estimated` ∧ payment khớp | — | 0 | `reject_late_refund` | `DELIVERY_WITHIN_ESTIMATE` |

`case_status` = `action_required` nếu `recommended_refund_brl > 0`, ngược lại `no_action`.

**Quy ước & edge case bắt buộc xử lý:**
- Nhiều item: seller muộn nếu `order_delivered_carrier_date > shipping_limit_date` của item **thuộc seller đó**. Bộ 50 case chính thức không có tình huống mơ hồ giữa nhiều seller.
- Order **không có item row** → `item_ids`, `seller_ids` = `[]`; `item_total_brl` = `freight_total_brl` = `0.0`.
- Timestamp so sánh **theo giá trị trong CSV**, parse naive, **không đổi múi giờ**.
- Mọi phép tiền `round(x, 2)`.
- Timestamp rỗng/`NaT` (canceled thường thiếu `delivered_*`) → coi là "không có sự kiện", không suy diễn.
- `payment_total = 0` với order canceled → **không** khớp rule 1, rơi tiếp xuống ladder.

**Xây ID (cap: 5 entity / 10 evidence / 3 cause / 3 party / 5 action):**

```
affected_entities.item_ids     →  "<order_id>:<order_item_id>"
affected_entities.payment_ids  →  "<order_id>:<payment_sequential>"
evidence_ids                   →  order:<order_id>
                                  item:<order_id>:<order_item_id>
                                  payment:<order_id>:<payment_sequential>
                                  seller:<seller_id>
                                  policy:<root_cause_code>
```

Chiến lược evidence (luôn ≤10, luôn có thật): `order` (1) + `policy` (1) + item (≤3) + payment (≤3) + seller (≤2).

**`confidence`** — deterministic, không để LLM bịa số:
- `0.95` — rule khớp sạch, đủ field, LLM agent đồng thuận
- `0.85` — rule khớp sạch nhưng ≥1 agent LLM đề xuất khác → log discrepancy
- `0.70` — thiếu timestamp/item row, phải fallback

---

## 4. Task breakdown

Ký hiệu: **[B]** blocking · **[P]** làm song song được · ⏱ ước lượng.

### Phase 0 — Setup · ⏱ 15′

| ID | Task | Output |
|---|---|---|
| T0.1 **[B cho Phase 3]** | Lấy API key ≤10B (§0) → thêm `LLM_API_KEY` + `LLM_BASE_URL` vào `.env` → smoke test 1 call. **Không block Phase 1–2.** | key hoạt động |
| T0.2 | `git init`, `.gitignore` (`.env`, `data/`, `__pycache__/`, `.venv/`, `*.zip`) | repo sạch |
| T0.3 **[P]** | `requirements.txt` + venv: `langgraph langchain-core openai pandas python-dotenv` | env chạy được |
| T0.4 **[P]** | `src/config.py` — `MODEL_NAME = "llama-3.1-8b-instant"` + `MODEL_PARAM_SIZE = "8B"` **hard-code trong code** (đề mục 9.4: model name không để `.env`); chỉ key/base_url đọc từ `.env` | config |

### Phase 1 — Data & tool layer (không cần LLM) · ⏱ 35′

| ID | Task | Output |
|---|---|---|
| T1.1 | `src/data/loader.py` — load 8 CSV (**bỏ geolocation**), index `order_id → rows`, cache singleton | loader |
| T1.2 | `src/tools/order_tools.py` · `payment_tools.py` · `delivery_tools.py` — 5 tool thuần + enforce ma trận quyền §2 | tools |
| T1.3 | Smoke test 3 order_id (1 late, 1 canceled, 1 split) in ra fact thô | log đối chiếu tay |

### Phase 2 — Policy engine deterministic (⭐ giá trị điểm cao nhất) · ⏱ 45′

| ID | Task | Output |
|---|---|---|
| T2.1 | `src/policy/rules.py` — ladder §3 + map root_cause/action/party | engine |
| T2.2 | `src/policy/finance.py` — item/freight/payment total, rounding, refund | engine |
| T2.3 | `src/policy/entities.py` + `evidence.py` — dựng ID, áp cap, sort ổn định | engine |
| T2.4 | `scripts/dry_run.py` — chạy 50 case **không LLM** → bảng phân bố `primary_issue` | **baseline 50 output hợp lệ** |

> Sau T2.4 đã có bộ output nộp được. Mọi thứ sau là nâng điểm + đáp ứng yêu cầu multi-agent.

### Phase 3 — LangGraph multi-agent · ⏱ 60′

| ID | Task | Output |
|---|---|---|
| T3.1 | `src/graph/state.py` — `CaseState` TypedDict (case, facts, 3 finding, verdict, validation, trace) | state |
| T3.2 | `src/llm/client.py` — SDK `openai` trỏ `base_url` provider; `response_format={"type":"json_object"}`, `temperature=0`, `max_tokens≈300`, retry 3 lần + exponential backoff (bắt `429`/`5xx`), đếm token từ `usage` | adapter |
| T3.3 **[P]** | 3 domain node + prompt (mỗi prompt chỉ thấy fact domain mình, trả finding JSON có schema) | nodes |
| T3.4 | `policy_node` (gọi engine Phase 2, so với đề xuất LLM → discrepancy) + `verifier_node` | nodes |
| T3.5 | `src/graph/build.py` — fan-out/fan-in, conditional edge repair (tối đa 1 vòng) | graph chạy 1 case |

### Phase 4 — Trace & tự kiểm · ⏱ 30′

| ID | Task | Output |
|---|---|---|
| T4.1 | `src/trace.py` — mỗi A2A message 1 dòng JSONL: `ts, case_id, from_agent, to_agent, msg_type, payload, latency_ms, tokens`. **Truncate file mỗi lần chạy** (đề: không append) | `logging/trace.jsonl` |
| T4.2 | Verifier đầy đủ: schema · ID tồn tại thật trong CSV · caps · `confidence∈[0,1]` · `round(2)` · `case_id` khớp tên file | chặn hard gate |
| T4.3 | `scripts/audit.py` — quét 50 output, in bảng lỗi; **exit 1 nếu có lỗi** | audit report |

### Phase 5 — Chạy thật & deliverable · ⏱ 45′

| ID | Task | Output |
|---|---|---|
| T5.1 | `run_all.py` — 50 case, **concurrency 4–6** (API), resume được (bỏ qua case đã có output hợp lệ), in tiến độ. Ước tính **3–5 phút/lượt** → chạy lại thoải mái | `output/EC_001..050.json` |
| T5.2 | `logging/metadata.json` — `model: llama-3.1-8b-instant`, `parameter_size: 8B`, `provider`, `framework: langgraph`, `runtime` (python 3.14.6, OS, wall-clock, tổng token) | metadata |
| T5.3 | `architecture.md` — sơ đồ mermaid §2 + vai trò + **ma trận quyền** + luồng handoff + cơ chế verify | file bắt buộc |
| T5.4 | `individual_*.md` — điền bằng số liệu thật sau T5.1 (⚠ mục 7 lệch đề — xem §0) | file bắt buộc |
| T5.5 | `git add` toàn bộ source (**không** `.env`), commit, push; zip **chỉ** `output/` → kiểm đúng 50 file, không file lạ | bài nộp |

**Tổng ⏱ ≈ 3h20′.** Khớp khung thi 9h30–12h30: Phase 0–1 xong 10h20 · Phase 2 xong **11h05 (đã có bài nộp an toàn)** · Phase 3 xong 12h05 · Phase 4 xong 12h35 · Phase 5 chạy + deliverable 12h30 (run thật chỉ 3–5 phút nên để cuối vẫn kịp).

---

## 5. Rủi ro & giảm thiểu

| Rủi ro | Ảnh hưởng | Giảm thiểu |
|---|---|---|
| Không có model ≤10B hợp lệ | Vi phạm luật → mất điểm/0 | T0.1 chốt sớm; adapter cho phép đổi 1 dòng |
| LLM 8B trả JSON hỏng | Case fail | JSON mode + retry 3 + fallback thẳng sang verdict deterministic |
| Evidence ID bịa | False positive, mất 15% | Verifier check tồn tại trong CSV trước khi ghi |
| Sai rounding / off-by-0.01 | Mất 20% financial | `round(x,2)` tập trung 1 chỗ ở `finance.py`, audit lại toàn bộ |
| Commit nhầm `.env` | Lộ key | `.gitignore` **trước** commit đầu (T0.2) |
| Zip lẫn file lạ | Hard gate | T5.5 zip từ `output/` sạch, verify đúng 50 file |
| Hết thời gian ở Phase 3 | Không có bài | Baseline T2.4 luôn giữ được bộ output hợp lệ |

---

## 6. Cây thư mục đích

```
Day09-2A202601875-HoangAnhQuan/
├── .env                  (gitignored)
├── .gitignore
├── requirements.txt
├── run_all.py
├── architecture.md              ← T5.3
├── individual_*.md              ← T5.4
├── PLAN.md
├── src/
│   ├── config.py                ← model name hard-code
│   ├── data/loader.py
│   ├── tools/{order,payment,delivery}_tools.py
│   ├── policy/{rules,finance,entities,evidence}.py
│   ├── llm/client.py
│   ├── graph/{state,nodes,build}.py
│   └── trace.py
├── scripts/{dry_run,audit}.py
├── data/                 (gitignored, 9 CSV)
├── input/                (50 JSON)
├── output/               (50 JSON  ← nộp zip đúng thư mục này)
└── logging/{trace.jsonl, metadata.json}
```
