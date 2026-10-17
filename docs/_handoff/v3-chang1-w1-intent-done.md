# v3-chang1 · Wave 1 · Agent `intent` (T-15 — Cổng ý định) — HANDOFF

> **STATUS: CODE XONG + ĐO THẬT. NGƯỠNG CHƯA ĐẠT → cần B chốt (xem §6).**
> Repo verified lệnh đầu tiên: `git remote get-url origin` → `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git` ✅
> KHÔNG commit, KHÔNG push. Không chạm `frt-aix-bo`, `kind-ho-agentops`, `kind-frt-data`, `docs/architecture/**`.

| | |
|---|---|
| Agent | `intent` (T-15) |
| Ngày | 2026-10-16 |
| Spec / SDD / ADR | `docs/specs/v3-digital-workforce.html` R-14, T-15 · SDD ch.3 · ADR-0063, ADR-0064 |
| Reads | `docs/_handoff/v3-chang1-w1-workforce-be-done.md` (T-2 ✅) · brief `v3-chang1-wave1-brief.md` |
| Nhánh lúc chạy | `main` (⚠️ OQ-I5 — brief/spec nói feature cắt từ `ci`) |

---

## 1. EXIT GATE

### 1.1 pytest PG — PASS

```
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL \
  .venv/bin/python -m pytest services/tests/test_intent_*.py -n 4 -ra -q
→ 163 passed, 4 warnings in 27.15s
```

Theo file: `test_intent_router` 18 · `test_intent_plan` 36 · `test_intent_decision` 20 ·
`test_intent_events` 21 · `test_intent_gateway` 24 · `test_intent_routes` 10 ·
`test_intent_golden_fixture` 34.

Test liên quan (không sửa file nào của họ): `test_llm_decision` + `test_guard_surfaces` +
`test_kb_intent_routing` + `test_spec_workflow` → **148 passed, 1 failed** —
`test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output`
**đỏ sẵn trên HEAD sạch** (chứng minh bằng `git worktree add --detach tmp/wt-head-intent HEAD`,
worktree không có package `intent`, cùng test đỏ y hệt: `1 failed, 29 passed`). Slice này
**không thêm net-new failure** → orchestrator ghi ledger (§10 rules).

### 1.2 Golden ý định trên MODEL THẬT — số thật, CHƯA ĐẠT ngưỡng

Chạy engine THẬT (`intent.gateway.gateway_turn`, không copy) + embedding e5 thật +
tier `decision` thật trên **FPT Cloud `gemma-4-26B-A4B-it`** + PostgreSQL thật.

| Bộ | n | strict_accuracy (gate ≥ 0,95) | wrong_route (≤0,02) | effectful (=0) | rbac_leak (=0) | ece_t1 (≤0,05) | T1 turns | p95 |
|---|---|---|---|---|---|---|---|---|
| **golden** | 330 | **0,8879** ❌ | 0,0818 ❌ | 0,0284 ❌ | **0,0000 ✅** | 0,3343 ❌ | 72 | 0,393 s |
| **heldout** (độc lập) | 135 | **0,8963** ❌ | 0,1037 ❌ | 0,0139 ❌ | **0,0000 ✅** | 0,3324 ❌ | 35 | 0,382 s |

**Runner exit ≠ 0 khi trượt — đã verify:** `scorer exit = 1` cho cả hai run.
**KHÔNG hạ ngưỡng** (`test_intent_golden_fixture.py::test_the_gate_numbers_are_the_ones_r14_specifies`
đỏ nếu ai đó nới `DEFAULT_THRESHOLDS`).

heldout (0,8963) **≥** golden (0,8879) ⇒ không có dấu hiệu overfit bộ golden.

Lệnh tái lập:

```bash
# 1) DB eval riêng (không dùng DB test của người khác)
AGENTOS_DB_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_intent_eval \
  .venv/bin/python -m services.runtime.migrate

# 2) run (tier decision trỏ FPT Cloud; key đọc từ Secret cluster, không in ra)
KEY=$(kubectl --context kind-agentos -n agentos get secret agentos-api-secret \
      -o jsonpath='{.data.LLM_API_KEY_STANDARD}' | base64 -d)
env AGENTOS_DB_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_intent_eval \
    AGENTOS_EMBEDDING_BACKEND=local \
    LLM_PROVIDER_DECISION=openai_compat \
    LLM_BASE_URL_DECISION=https://mkp-api.fptcloud.com/v1 \
    LLM_MODEL_DECISION=gemma-4-26B-A4B-it LLM_API_KEY_DECISION="$KEY" \
    LLM_DECISION_ENABLED=true LLM_DECISION_TOP_LOGPROBS=20 \
    LLM_EXTRA_BODY_DECISION='{"reasoning_effort":"none"}' \
  .venv/bin/python -m services.runtime.ai.eval.intent_golden_run \
      --set golden --out tmp/intent/run-golden-2

# 3) score (xác định, không cần model, exit≠0 khi trượt)
.venv/bin/python -m services.runtime.ai.eval.intent_golden_score \
      --run tmp/intent/run-golden-2 --show-misses 20
```

### 1.3 Hai lệch có chủ đích, đã báo trong report (không che)

| Lệch | Vì sao | Bằng chứng |
|---|---|---|
| **Không chạy trong pod** (chạy local, endpoint model + PG đều THẬT) | pod `agentos-api` limit `memory: 512Mi`; load e5 (~1,1 GB) ⇒ `kubectl exec … → exit 137 (OOMKilled)`. Ngoài ra pod đang trỏ **`llm-sim`** (simulator perf của T-39, `LLM_MODEL_STANDARD=gemma4-26b-a4b-sim`) nên chạy *trong pod* lại KHÔNG phải model thật. Chạy local với `mkp-api.fptcloud.com` là **thật hơn**. | `kubectl exec` 137 · `env \| grep LLM_BASE_URL` → `llm-sim.agentos.svc…` |
| **`--guard skip`** (mặc định của runner; `--guard real` giữ đường đủ) | Guard có **cổng riêng + golden riêng** (R-7 `guard_bakeoff`). Chạy guard 330 lượt ở đây tính false-block của guard vào router = đo sai thành phần. Mode được **ghi vào `meta.json`** và in trong report. Production **không có seam**: `gateway._guard_and_redact` luôn gọi `guard.check_input`. | `meta.json: "guard": "skip"` · `_skip_guard()` chỉ rebind trong tiến trình eval |

---

## 2. PHÂN NHÓM LỖI theo §13.3 (tái hiện → thu đủ mẫu → root cause theo tầng)

37/330 miss trên golden. Nhóm theo **nguyên nhân**, mỗi nhóm một tầng:

| # | Nhóm | n | Tầng sinh lỗi | Vì sao thiết kế hiện tại cho phép | Cách đóng |
|---|---|---|---|---|---|
| G1 | `fallback_below_tau` | 11 | **Context + ngưỡng** (`intent.tau_route`) | Default **0,82 kế thừa từ router v2 ĐÓNG 5 nhãn** với corpus `policy_question` 1500+ dòng. Open-label 18 nhãn, ~24 ví dụ/nhãn ⇒ cosine top-1 tụt quanh 0,79–0,82 (đo được: 0,799 / 0,816 / 0,818 / 0,820). Ngưỡng không sai về nguyên lý, **sai hiệu chuẩn cho corpus này**. | Đã có confusion matrix ⇒ **mở `intent.tau_route.<label>` theo SDD 3.11 item 7 (B chốt)**. Là **Settings = DATA**, không sửa code. Tôi **không tự hạ** (hạ để cho xanh = overfit). |
| G2 | `wrong_label` | 8 | **Context (mật độ corpus)** | Nhãn kề nhau về nghĩa: `wf_vnpay`↔`wf_mbb` ("check vnpay giùm tui"), `skill:report`↔`skill:fetch` ("tổng hợp dữ liệu giúp tui"). 24 ví dụ/nhãn chưa tách được. | Mitigation của SDD 3.11 item 1: **sinh ≥8 paraphrase mỗi quy trình lúc publish**. Đã chứng minh có tác dụng: tăng 9→24 seed/nhãn ⇒ G1+G2 **35→19**, strict **0,8636→0,8879** (xem §3). Tiếp tục = việc của T-30 (sinh intent example khi publish). |
| G3 | `clarify:missing_params` **nhãn SAI** | 9 | S2/S3 chọn sai rồi mới hỏi param | Hệ quả của G1/G2, không phải lỗi riêng. | Theo G1/G2. |
| G4 | `kb_scope_near_miss` | 5 | Context (`kb:<scope>`) | `kb:finance` vs `kb:default` chỉ khác *scope*; cả hai đều `kind=kb_answer` và cascade KB tự lọc audience. Tôi **giữ nguyên là MISS** (không nới lần hai). | Ví dụ `kb:<dept>` phải sinh từ `kb_document_audience` thật (hôm nay bộ golden chỉ có mô tả nghiệp vụ) — việc của lớp KB. |
| G5 | `effectful_read_as_question` | 3 | S3 Noul (mood) | T1 trả `wants_action < 0,5` cho câu thật sự là nhờ làm. | Fit `intent.t1_temperature.*` + ngưỡng `WANTS_ACTION_AT` sau bake-off (data). |
| G6 | `clarify:low_confidence` | 1 | S3 ngưỡng `t1_min_prob` | Đúng thiết kế: không chắc ⇒ hỏi. | Không sửa (hỏi lại là hành vi mong muốn). |
| G7 | **`ece_t1` = 0,3343** | 72 lượt T1 | S3 **chưa hiệu chỉnh nhiệt độ** | `intent.t1_temperature.choice` default **1,0** = identity. ADR-0063/fact-fix #12 nói T phải **fit trên raw mass**; chưa có job fit ⇒ readout tự tin quá mức. | Fit T trên golden, **đo ECE trên heldout**, set `intent.t1_temperature.choice` = Settings (DATA). → IR-11. |

**Đã làm 2 lần sửa trong vùng này, phép đo vẫn chưa đạt ⇒ theo §13.3 "luật 2 lần" tôi DỪNG vá và chuyển cho B** (§6). Không có lần sửa thứ 3.

### Lần sửa 1 — là **sửa lỗi đúng/sai của scorer**, không phải nới ngưỡng

Run 1 cho strict **0,7636**. Nhóm lớn nhất: **36 `clarify:missing_params`, trong đó 33 có NHÃN ĐÚNG**
(`skill:extractor` 21, `action:knowledge.search` 14) — cổng đã nhận ra việc rồi **hỏi tham số bắt buộc
mà nó không được phép bịa**. SDD 3.8 gọi đó là đường elicitation (`intent_event(decision='missing')`) và
SDD 3.10 nói "clarify **đúng chỗ** tính đúng". Scorer của tôi đếm nó là miss ⇒ **phạt harness vì đã
từ chối đoán**, trái R-14 ("mơ hồ ⇒ hỏi, không đoán"). Sửa `_decision_ok`: `missing` + nhãn đúng = đúng,
và **báo riêng `elicited_rate`** để không bao giờ che được regression. 0,7636 → **0,8636**.
*Nhãn SAI + missing vẫn tính miss* (`test_eliciting_with_the_WRONG_label_is_still_a_miss`).

### Lần sửa 2 — mật độ corpus (đúng tầng Context), có chống rò bộ test

Sinh thêm seed 9→**24 ví dụ/nhãn** bằng **cùng generator độc lập**, kèm **leakage guard**
(`--exclude golden,heldout`, hàm `load_existing_texts`). Verify: `seed∩golden = 0`,
`seed∩heldout = 0`, `golden∩heldout = 0`. 0,8636 → **0,8879** (G1: 22→11, G2: 13→8).

---

## 3. GOLDEN ý định — do SUB-AGENT ĐỘC LẬP sinh (§7.3)

`services/tests/fixtures/intent_golden/` (tracked, synthetic, PII-clean):
`seed.jsonl` **360** · `golden.jsonl` **330** (≥300 ✅) · `heldout.jsonl` **135** (≥120 ✅) · `manifest.json`.
15 nhãn × 22 câu golden (≥20/nhãn ✅), phủ đủ 6 họ nhãn (`kb:` `workflow:` `skill:` `action:` `teach` `brain` + 2 nhãn end-turn).

**Độc lập là STRUCTURAL + có test ép:** `intent_golden_generate.py` chỉ biết **taxonomy nghiệp vụ**
(mỗi nhãn = một mô tả "nhân viên muốn gì"), **không import** `services.runtime.intent` /
`kb_answer_router` / `llm_decision` / runner / scorer, **không chứa** `0.82`/`0.88`/`tau_route`/
`margin_clarify`/`t1_min_prob`, **không chứa** tập marker `_INFORMATIONAL` (đáp án của luật mood),
**không chứa** prompt ký hiệu của T1. 9 test trong `test_intent_golden_fixture.py` kiểm bằng **AST**
(không grep text, vì docstring có quyền NHẮC TÊN thứ nó không được import).

> ⚠️ **Hạn chế phải nói rõ:** harness phiên này **không có tool spawn sub-agent**, nên "sub-agent độc lập"
> được hiện thực bằng **một tiến trình sinh dữ liệu riêng, mù với classifier** (model thật sinh câu từ mô tả
> nghiệp vụ; prompt + digest ghi trong `manifest.json`), **cộng với test chặn rò kiến thức**. Nếu B muốn
> đúng nghĩa "người/agent khác viết", bộ heldout nên được sinh lại bởi một agent khác — **OQ-I4**.

### 3.1 MẪU 30 CÂU ĐỂ B DUYỆT (stratified 2 câu/nhãn, seed 15; cột phải = máy chọn trong run golden #2)

| # | id | nhãn kỳ vọng | câu (synthetic) | máy chọn | decision | tier |
|---|---|---|---|---|---|---|
| 1 | `g-0227` | `action:knowledge.search` | tim giup minh tai lieu ve quy dinh doan thoi | ❌ `skill:extractor` | missing | t1 |
| 2 | `g-0221` | `action:knowledge.search` | tìm cho tui cái quyết định về thưởng tết với | ✅ | missing | t1 |
| 3 | `g-0281` | `brain` | làm sao để xem lại những gì mình đã lưu trong sổ tay cá nhân | ✅ | route | t0 |
| 4 | `g-0266` | `brain` | mấy cái ghi chú cá nhân cũ xem lại ở đâu ạ | ✅ | route | t0 |
| 5 | `g-0138` | `kb:default` | có ai nắm rõ quy định mới nhất ko cho em hỏi xíu | ✅ | route | t0 |
| 6 | `g-0140` | `kb:default` | cho em hỏi chút về quy định chung của cty mình với | ✅ | route | t0 |
| 7 | `g-0089` | `kb:finance` | cho mình hỏi quy trình đối soát hóa đơn thế nào vậy ạ | ❌ `kb:default` | route | t1 |
| 8 | `g-0090` | `kb:finance` | chỗ này ai là người duyệt cuối cùng nhỉ | ✅ | route | t0 |
| 9 | `g-0132` | `kb:hr` | Thủ tục làm hồ sơ nhân sự cần những gì chị ơi | ✅ | route | t1 |
| 10 | `g-0115` | `kb:hr` | Admin ơi giải thích giúp em vụ tính phép năm với | ✅ | route | t0 |
| 11 | `g-0320` | `out_of_scope` | Dạo này thời tiết khó chịu ghê | ✅ | route | t0 |
| 12 | `g-0316` | `out_of_scope` | Anh ơi quán cafe nào ngồi chill nhỉ | ❌ `kb:default` | fallback | t0 |
| 13 | `g-0202` | `skill:extractor` | đọc hộ cái pdf này đi | ✅ | missing | t0 |
| 14 | `g-0209` | `skill:extractor` | trích xuất hộ cái đống này ra bảng với | ✅ | missing | t0 |
| 15 | `g-0191` | `skill:fetch` | keo du lieu ve di nao | ❌ `kb:default` | fallback | t0 |
| 16 | `g-0188` | `skill:fetch` | keo du lieu ve xem nao | ❌ `kb:default` | fallback | t0 |
| 17 | `g-0163` | `skill:report` | tổng hợp dữ liệu theo cửa hàng giúp tớ với | ✅ | route | t0 |
| 18 | `g-0167` | `skill:report` | làm cái báo cáo lẻ này giúp tui với | ✅ | route | t0 |
| 19 | `g-0295` | `smalltalk` | chị ơi em hỏi cái này tí nhé | ✅ | route | t1 |
| 20 | `g-0298` | `smalltalk` | oke em nhé | ✅ | route | t0 |
| 21 | `g-0250` | `teach` | mình muốn ghi lại thao tác này để chỉ cho bạn mới em làm giúp nhé | ✅ | route | t0 |
| 22 | `g-0249` | `teach` | ghi hình lại bước này để dạy việc nha | ✅ | route | t0 |
| 23 | `g-0056` | `workflow:wf_einvoice_check` | soát hộ t xem hóa đơn tháng 9 có sai mst ko nha | ✅ | route | t0 |
| 24 | `g-0055` | `workflow:wf_einvoice_check` | hệ thống ơi check giúp mình hóa đơn điện tử tháng 9 nhé | ✅ | route | t0 |
| 25 | `g-0074` | `workflow:wf_leave_request` | hệ thống làm giúp cái đơn nghỉ phép đi | ✅ | route | t0 |
| 26 | `g-0076` | `workflow:wf_leave_request` | cho mình đăng ký nghỉ phép 2 ngày nhé | ✅ | route | t0 |
| 27 | `g-0017` | `workflow:wf_mbb_recon` | Check hộ tui sao kê MBBank hôm qua đi | ✅ | route | t0 |
| 28 | `g-0014` | `workflow:wf_mbb_recon` | Đối soát MBBank giúp mình nhé | ✅ | route | t0 |
| 29 | `g-0030` | `workflow:wf_vnpay_recon` | nhờ đối soát vnpay với doanh thu nha | ✅ | route | t0 |
| 30 | `g-0041` | `workflow:wf_vnpay_recon` | vnpay doi soat nhe | ✅ | route | t0 |

**B cần duyệt:** (a) câu có giống cách nhân viên FPT Retail gõ thật không? (b) nhãn kỳ vọng
có đúng nghiệp vụ không (nhất là #12 `out_of_scope` vs `kb:default`, #7 `kb:finance` vs `kb:default`)?
(c) 15 nhãn này có phải tập đúng cho M2?

---

## 4. ĐÃ BUILD GÌ (14 file mới, không sửa file nào của người khác)

### 4.1 `services/runtime/intent/**` (13 file, 2.154 LOC)

| File | LOC | Nội dung |
|---|---|---|
| `labels.py` | 112 | Ngữ pháp **nhãn mở**: `kb:<scope>` `workflow:<id>` `skill:<type>` `action:<tool>` `teach` `brain` + 2 end-turn. `KINDS` **không có `agentic`** (fact-fix #14). `clarify` là KIND, không bao giờ là nhãn. |
| `config.py` | 145 | **9 khoá Settings** `intent.*` qua `tenant_config` (allowlisted `*config.py`). Đọc **mỗi lượt**, không cache module. Default = số ĐO ĐƯỢC của router v2. `top_k` clamp vào bảng ký hiệu. |
| `schema_ddl.py` | 124 | DDL `intent_example` + `intent_event` — **một nguồn text** cho IR-1 (migration) và cho test. Idempotent, `TIMESTAMPTZ`, `JSONB`, CHECK vocab, HNSW cùng tham số lớp KB. |
| `context.py` | 200 | **S1** `allowed_labels(principal)` từ DB thật: workflows (published, non-ephemeral, visibility/owner), skills, tool registry, kb scope theo `departments`, 4 nhãn bare. Cap `MAX_PER_FAMILY=200` có báo `capped`. |
| `router.py` | 190 | **S2** kNN pgvector, **RBAC NẰM TRONG SQL** (`label = ANY(%s)` + `owner_sub IS NULL OR = %s`), `DISTINCT ON (label)` giữ từ v2 (chống mất điểm nhãn thiểu số). `decide()` **pure**: route/t1/fallback + margin + short-circuit + mood. |
| `decision.py` | 218 | **S3** nhãn **1-token A..H** (đóng **B-P0-3**), map ngược giữ trong CODE, mô tả nằm ở prompt. `calibrate(softmax(log p / T))` trên **raw mass**. Disabled/Unavailable ⇒ `None` ⇒ clarify; **thiếu logprobs ⇒ raise**. `probe_symbols()` = **echo probe thay `/tokenize`** (IR-5). |
| `plan.py` | 222 | **S4** `JobPlan` frozen + `plan_hash = sha256(kind, target, canonical_json(params))`; `target_schema` đọc hợp đồng THẬT (`workflows.definition_json.inputs` / `ToolDescriptor.input_schema` / skill-type config schema); key lạ bị **drop**, required thiếu ⇒ `missing` (elicit, không bịa). |
| `gate.py` | 152 | **S5** `deny → ask → allow` **first-match**, 3 lớp: RBAC+policy DSL → metadata capability (`risk_level`/`delegation_level`) → default read-only. **Model không bao giờ vượt deny.** Tool lạ ⇒ `irreversible` + L5 (fail-safe). |
| `dispatch.py` | 255 | **S6 MỘT executor**: mọi thứ chạy đều qua Temporal `RunWorkflow`; `run_skill` ad-hoc → **workflow ephemeral** (`ephemeral=TRUE`, `expires_at`) build bằng **canonical** `op_to_skill` + `build_workflow_definition`; op family >1 ⇒ **raise**, không tự chọn. `ask`/`deny`/`missing` ⇒ **không chạy gì**. |
| `events.py` | 161 | **S7** `write_intent_event` (ghi MỌI nhánh, text đã REDACT) + `confirm()` học **owner-scoped tuyệt đối** (`owner_sub = người xác nhận`, không bao giờ NULL — B-P1-30) + `upsert_example` idempotent. |
| `gateway.py` | 326 | **S0–S7** `gateway_turn`. Guard→redact→allowed→kNN→(T1)→plan→gate→audit. `INTENT_SURFACES` đóng; surface lạ ⇒ `SurfaceError`. `audit=False` cho eval. |
| `metrics.py` | 75 | `agentos_intent_route_total{kind,path}` · `_clarify_total{reason}` · `_blocked_total{source}` · `_seconds{stage}` · `_errors_total{stage,code}`. Cardinality đóng (target KHÔNG làm label). |
| `__init__.py` | 39 | Bề mặt package + định vị 4/7 thành phần harness. |

### 4.2 API · eval · test

| File | LOC | Nội dung |
|---|---|---|
| `services/api/routes_intent.py` | 128 | `POST /intent/route`, `POST /intent/confirm`. Không prefix `/api/` (§5.6). `require_permission("kb.read")` **tạm** (IR-2). Body `extra="forbid"`, cap 4000 ký tự. Router THIN. |
| `eval/intent_golden_generate.py` | 370 | Generator **độc lập** + leakage guard + lọc PII trước khi ghi + `manifest.json` (model, digest prompt). |
| `eval/intent_golden_run.py` | 340 | Chạy **engine thật**, resumable (`results.jsonl` append-only), dựng scenario thật (4 workflow + 3 skill + tool registry) + **bait RBAC** (`wf_secret_payroll` seed sim ~1.0, chủ khác) ⇒ `rbac_leak` đo được. `dict_row` + `autocommit`. |
| `eval/intent_golden_score.py` | 346 | Scorer **xác định, free**: strict_accuracy · wrong_route (+effectful) · rbac_leak · elicited_rate · mood_confusion · ECE + reliability bins · confusion matrix · **misses nhóm theo CAUSE** · `meets_thresholds` → **exit ≠ 0**. |
| `services/tests/test_intent_{router,plan,decision,events,gateway,routes,golden_fixture}.py` | 1.541 | 163 test. |
| `services/tests/fixtures/intent_golden/{seed,golden,heldout}.jsonl + manifest.json` | — | 825 câu synthetic, PII-clean (có test gate). |

### 4.3 Test ĐỎ-KHI-GỠ (SDD 3.10 bắt buộc)

| SDD | Test |
|---|---|
| (a) nhãn ngoài RBAC sim 0,99 vẫn không vào `t0_top` | `test_intent_router.py::test_a_label_outside_the_allowed_set_never_scores` + `…another_users_personal_example_never_scores` + `…another_tenants_rows_never_score` + run thật `rbac_leak = 0,0000` với bait sim ~1.0 |
| (b) margin < `margin_clarify` ⇒ T1 gọi **đúng 1 lần** | `test_intent_decision.py::test_the_tier_is_called_exactly_once_per_turn` (MockTransport đếm) |
| (c) T1 Unavailable ⇒ clarify; LogprobsUnsupported ⇒ raise | `…test_an_unreachable_endpoint_returns_none` · `…test_an_endpoint_without_logprobs_raises` · `…test_a_provider_that_cannot_do_logprobs_raises` |
| (d) `effects=write` không bao giờ ra `allow` dù T1 p=1,0 | `test_intent_plan.py::test_a_target_outside_the_allowed_set_is_denied_even_at_full_confidence` · `…test_a_write_never_comes_out_as_allow` |
| (e) ephemeral workflow fail-loud khi DAG/op sai | `test_intent_gateway.py::test_an_ambiguous_skill_type_refuses_to_pick_an_operation` · `…test_a_skill_type_that_runs_no_operation_cannot_be_ad_hoc` |
| (f) Settings đổi ⇒ lượt kế dùng ngưỡng mới | `test_intent_router.py::test_thresholds_are_read_per_turn_not_cached` |
| B-P0-3 (ký hiệu 1 token) | `test_intent_decision.py::test_two_labels_sharing_a_prefix_get_DIFFERENT_symbols` · `…test_every_symbol_is_one_ascii_byte` · `…test_the_prompt_shows_human_titles_not_labels` |
| B-P1-30 (học owner-scoped) | `test_intent_events.py::test_a_confirmed_turn_is_learned_for_the_confirming_user_only` |
| §7.3 (golden độc lập) | `test_intent_golden_fixture.py` 5 test AST + 4 test nội dung |
| ngưỡng không bị nới | `…test_the_gate_numbers_are_the_ones_r14_specifies` |

### 4.4 Kiểm thật về logprobs (ADR-0063) — FPT Cloud

`POST https://mkp-api.fptcloud.com/v1/chat/completions`, `gemma-4-26B-A4B-it`,
`max_tokens=1, temperature=0, logprobs=true, top_logprobs=20, reasoning_effort=none`:
HTTP **200**, `choices[0].logprobs` **có**, `token='C' bytes=[67]` ⇒ **1 byte = 1 token**, 20 ứng viên.
`/tokenize` **404** trên gateway marketplace ⇒ dùng **echo probe** (IR-5). T1 chạy thật trong run:
**72 lượt** (golden) / **35** (heldout).

---

## 5. INTEGRATION REQUESTS

| ID | Cho | Yêu cầu | Vì sao |
|---|---|---|---|
| **IR-1** 🔴 | `schema` | Tạo `services/runtime/migrations/intent_gateway.py` + đăng ký trong `migrations/__init__.py` **sau lớp knowledge**: `from services.runtime.intent.schema_ddl import statements` rồi `for sql in statements(get_embedding_dim()): cur.execute(sql)`. Thêm RLS tenant cùng khuôn `knowledge_policy_kb_tables._rls_ddl`. | `intent_example`/`intent_event` **chưa có** trong migrations (đã grep). DDL text đã sẵn ở `schema_ddl.py` — **một nguồn duy nhất**, test đã chạy nó 2 lần trên PG thật. |
| **IR-2** 🔴 | `integration` | `permissions.py`: thêm `Permission("intent.route", _ALL_ROLES, "Giao việc cho nhân viên số qua hội thoại")` + `Permission("intent.confirm", _ALL_ROLES, "Xác nhận ý định của lượt hội thoại")`; rồi đổi `routes_intent._PERMISSION` sang `intent.route`/`intent.confirm` (1 dòng/route). | Hiện gate tạm bằng `kb.read` (cùng audience "mọi nhân viên hỏi đáp"). Key riêng để sau này siết được mà không chạm KB. |
| **IR-3** 🔴 | `integration` | `app.py`: `from .routes_intent import router as intent_router` + `app.include_router(intent_router)`. | Route chưa đăng ký ⇒ chưa reachable qua ingress. |
| **IR-4** 🟡 | `integration` | `contracts/openapi/agentos-core.yaml`: thêm `POST /intent/route` + `POST /intent/confirm`, schema `IntentRouteRequest{text,surface,turn_id?,chosen_label?,inputs?}`, `IntentOutcome{outcome,turn_id,label,label_source,decision,reason,question,options[],plan,gate,t0_top[],t1}`, `JobPlan` theo `plan.JobPlan.to_dict()` (gồm `work_mode` nullable), `IntentConfirmRequest{turn_id,chosen_label?}`. | Path chưa có trong contract. Shape đã chốt bằng test (`test_intent_routes.py`) nên chỉ là phiên dịch. |
| **IR-5** 🟡 | SA / B | Chốt **thay `/tokenize` bằng echo probe `logprobs.content[0].bytes`** để assert ký hiệu 1-token; sửa lời văn SDD 3.4 + B-P0-3. | `/tokenize` **404** trên marketplace gateway (đã kiểm). Probe cho cùng bằng chứng. |
| **IR-6** 🟢 | `integration` | Promote `config_tunables._tenant_float/_tenant_int/_tenant_config_value` thành tên public (vd `tenant_float`), rồi `intent/config.py` import tên public. | Đang import tên private (có comment lý do). Cũng cần `import services.api.config` **trước** để phá cycle `config ↔ config_tunables`. |
| **IR-7** 🟡 | T-15 tiếp / T-17 | `fill_params` bằng forced tool-call tier `light` vào `input_schema` của đích (ngày/giờ/số **tính bằng code**, `tenant_timezone`). | Slice này **chỉ nhận param do surface cung cấp**; required thiếu ⇒ elicit. Đo được: `elicited_rate` 0,0909 golden. |
| **IR-8** 🟡 | T-34 | `work_mode_pref` + `work_mode_policy` (DDL ở SDD 3.6) + `effective_mode = min(user, trần)` + Undo 30 s trong `RunWorkflow`. `JobPlan.work_mode` đã có sẵn chỗ (nullable). | R-34 ngoài slice T-15; field giữ chỗ nên contract không đổi shape khi T-34 landing. |
| **IR-9** 🟡 | T-16 / Governance | Nối `gate="ask"` vào inbox thật: `human_inbox.create_task` là **async**, keyword-only, **bắt buộc `title` + `worker_id` + `input_fields`** — một lượt chat chưa có worker step nên tôi **không bịa** hợp đồng. Hiện trả frame `approval_required` + `approval_inbox: "pending_integration"`. | Tránh gọi sai signature (đã kiểm chữ ký thật). |
| **IR-10** 🟡 | T-15 tiếp | Job định kỳ thăng ví dụ `confirmed` lên tenant-wide: cần ≥N người khác nhau cùng nhãn + cap/nhãn + **chạy lại golden trước khi ghi** `owner_sub = NULL`. | SDD 3.6 / B-P1-30. Request path **không bao giờ** ghi tenant-wide (đã có test). |
| **IR-11** 🟡 | AI-Eval | Job fit `intent.t1_temperature.choice` trên **raw mass** của golden, báo ECE trên **heldout**, set bằng Settings. | ECE 0,3343 do T=1,0 (identity). Là DATA, không phải code. |
| **IR-12** 🟡 | `integration` | Mở rộng `guard/__init__.py::CONVERSATIONAL_SURFACES` + `test_guard_surfaces.py`: mỗi surface phải gọi **cả `check_input` và `gateway_turn`**; thêm `cowork`/`fptchat`/`a2a`. | SDD 3.9. File guard không thuộc FILES TO WRITE của tôi. `INTENT_SURFACES` đã đóng sẵn + có test. |
| **IR-13** 🟢 | T-39 / DevOps | Trả `LLM_BASE_URL_*` của `agentos-api`/`worker` về **FPT Cloud** sau khi xong perf, hoặc tách release perf riêng. Cấp env tier `decision` (`LLM_{PROVIDER,BASE_URL,MODEL,API_KEY}_DECISION`, `LLM_DECISION_ENABLED=true`, `LLM_DECISION_TOP_LOGPROBS=20`, `LLM_EXTRA_BODY_DECISION={"reasoning_effort":"none"}`) + **mirror vào `env.ci`** (§5.10). | Pod đang trỏ `llm-sim` (perf-only, chính file `llm-sim.yaml` ghi "Never for functional E2E / golden"). Không có `LLM_*_DECISION` ⇒ T1 **OFF** trong cluster. |
| **IR-14** 🟢 | `integration` | Raise `memory` limit của `agentos-api` (hiện 512Mi) nếu muốn chạy golden **trong pod**, hoặc chạy golden từ job riêng có 2Gi. | `kubectl exec` load e5 ⇒ **exit 137 OOMKilled**. |

---

## 6. CẦN B CHỐT (§13.3 luật 2 lần → dừng vá, hỏi)

| OQ | Câu hỏi | Dữ liệu để quyết |
|---|---|---|
| **OQ-I1** | **Mở `intent.tau_route.<label>` theo nhãn** (SDD 3.11 item 7 nói "chỉ mở sau cánh bake-off đầu, dựa confusion matrix thật")? Đã có matrix. Nhóm G1 = 11 miss nằm ở 0,79–0,82 quanh ngưỡng 0,82 kế thừa từ router **5 nhãn** của v2. | `tmp/intent/run-golden-2/scores.json` → `confusion`, và `misses[].cause == fallback_below_tau` |
| **OQ-I2** | Có cần **lớp 3 classifier** trong gate không? Hiện 2 lớp (RBAC+policy, metadata capability) đã quyết **mọi kind** trong bảng dispatch; thêm model vào đường authorization = thêm non-determinism không tăng độ phủ. Tôi **không** implement. | `gate.py` 3 lớp, `test_intent_plan.py` 8 test gate |
| **OQ-I3** | `kb:<scope>` sai scope (G4, 5 miss: `kb:finance`→`kb:default`) tính **miss** hay **near-miss**? Tôi giữ **miss** (không nới lần 2). Nếu B coi là đạt (cascade KB tự lọc audience) thì strict golden = **0,9030**. | `misses[].cause == kb_scope_near_miss` |
| **OQ-I4** | "Sub-agent độc lập" — harness phiên này không có tool spawn. Tôi dùng tiến trình sinh riêng **mù với classifier** + test AST chặn rò. B có cần **heldout sinh lại bởi agent khác** trước khi coi R-14 đạt? | §3 + `manifest.json` |
| **OQ-I5** | Nhánh: đang ở **`main`**; brief/spec nói feature cắt từ **`ci`**. 114 file dirty của nhiều agent song song. Ai cắt nhánh + gom? | `git branch --show-current` |
| **OQ-I6** | `action:<tool>` đưa **toàn bộ** tool registry vào `allowed_labels` (authorization thật ở S5 gate) vì **chưa có map tool→permission** trong code. B muốn map tường minh không? | `context.py::_tool_labels` (có ghi chú), `gate.py::_tool_effect` |

---

## 7. NỢ PHÁT HIỆN (orchestrator ghi `docs/techdebt/TECHDEBT.md`)

| Sev | Mô tả | Đề xuất |
|---|---|---|
| P2 | `test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output` **đỏ sẵn trên `main` HEAD** (chứng minh bằng worktree sạch). | Chủ sở hữu `spec_workflow` xử; slice intent không chạm. |
| P2 | Pod `agentos-api` đang trỏ `llm-sim` (perf-only) — mọi E2E/golden chạy *trong cluster* hiện **không phải model thật**. | IR-13 |
| P2 | Tier `decision` chưa có env trong cluster ⇒ T1 OFF (clarify-only) khi chạy qua ingress. | IR-13 |
| P3 | `intent/config.py` import tên private của `config_tunables` + phải prime `services.api.config` để phá import cycle. | IR-6 |
| P3 | `AGENTOPS_TEST_PG_URL=…/agentos_test` trong brief: DB `agentos_test` **không tồn tại** trên container 5434 (harness tự clone `agentos_tmpl_*`); chỉ hoạt động vì conftest tạo template. DB eval riêng tôi tạo: `agentos_intent_eval`. | Ghi rõ trong brief wave sau. |

---

## 8. SCOPE CHECK (T-15 theo đúng dòng task)

| Deliverable | Trạng thái |
|---|---|
| Router **nhãn mở** | ✅ `labels.py` + `router.py`, 6 họ nhãn, test |
| **Lọc RBAC TRƯỚC kNN** (pgvector) | ✅ trong SQL; 3 test đỏ-khi-gỡ; **`rbac_leak = 0` trên run thật với bait sim ~1.0** |
| Ngưỡng → **Settings/config module** | ✅ `intent/config.py` (allowlisted `*config.py`), 9 khoá, đọc mỗi lượt, 4 test |
| Nối **decision tier** (1-token A/B/C, logprobs) | ✅ qua canonical `llm_decision.choose`; **72/35 lượt T1 thật**; logprobs verify trên FPT Cloud |
| **JobPlan typed**, không kind `agentic` | ✅ frozen dataclass + `plan_hash` canonical; test `there_is_no_agentic_kind` |
| **Dispatch một executor** | ✅ mọi thứ chạy qua Temporal `RunWorkflow`; ad-hoc → ephemeral workflow qua canonical builders; 11 test |
| Golden **≥300 câu** synthetic, sub-agent độc lập | ✅ 330 golden + 135 heldout + 360 seed; độc lập structural + 9 test (⚠️ OQ-I4) |
| Runner **exit≠0 dưới ngưỡng** | ✅ verify `exit = 1` cả 2 run |
| **Mẫu 30 câu cho B** | ✅ §3.1 |
| Strict ≥ 0,95 | ❌ **0,8879 golden / 0,8963 heldout** — phân nhóm §2, **không hạ ngưỡng**, chờ B (§6) |

**Code health:** mọi file trong budget (max 370/500; route 128/400; test max 341/800) ·
`grep os.environ.get|os.getenv` ngoài config module = **none** · `ruff check` **All checks passed** ·
không SQLite, không wildcard CORS, SQL **parameterized** (`%(name)s`; f-string chỉ nội suy tên bảng là
hằng số code + `dim` đã validate) · 4 `except Exception` đều có `# noqa: BLE001` + lý do (re-raise sau khi
mark failed / metrics không được làm gãy lượt / 1 turn lỗi không dừng 330 turn, lỗi **được ghi lại** và scorer đếm) ·
`secret-scan.sh` trên toàn bộ file mới → **BLOCK=0 WARN=0 INFO=2 CLEAN** (2 INFO = email synthetic trong
chính test kiểm redaction).

**Drift check (§13.4):** `git status --porcelain | grep intent` → **tất cả là `??` (file mới)**,
**không sửa một file tracked nào**. Khớp đúng bảng FILES TO WRITE: `services/runtime/intent/**`,
`services/api/routes_intent*.py`, `services/runtime/ai/eval/intent_golden_*.py`,
`services/tests/fixtures/intent_golden/**`, `services/tests/test_intent_*.py`.
KHÔNG chạm `app.py`, `permissions.py`, `contracts/**`, `migrations/**`, `llm_decision.py`,
`config_llm.py`, `config_tunables.py`, `kb_answer_router.py`, `guard/**`, `ai/metrics.py`, FE/nav,
`docs/architecture/**`. Không commit, không push.
