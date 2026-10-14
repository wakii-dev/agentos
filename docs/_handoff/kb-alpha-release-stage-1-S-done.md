# kb-alpha-release — Stage 1, Agent S (small release items) — DONE

> Nhánh `feat/khoipd-kb-policy-chatbot` · 2026-10-13 · **KHÔNG commit, KHÔNG push** (theo yêu cầu).
> Không restart ollama, không đụng app host, không sửa `/etc/hosts`. Có deploy `api` + `ui-v2` vào kind.

## Tóm tắt 5 việc

| # | Việc | Trạng thái | Bằng chứng |
|---|---|---|---|
| 1 | "cảm ơn" → lời đáp cảm ơn (không phải intro) + tách `kb_persona_copy.py` | ✅ | 10 test đỏ-khi-gỡ; live trong pod |
| 2 | TD-0337 e2e đỏ (a) copy từ chối, (b) timeout cổng FAQ | ✅ | test 4 PASS 21.5s · test 6 PASS 1.7m · full lane 14/15 |
| 3 | Đổi tên path tiếng Việt + mọi tham chiếu | ✅ | 7 `git mv`, 12 file tham chiếu, grep residual = NONE |
| 4 | TD-0335 KPI `multiple_openers` + `salutation` vào report | ✅ | 4 test đỏ-khi-gỡ |
| 5 | Runbook prod §1/§2.2/§2.4 "1 replica" lỗi thời | ✅ | đối chiếu chart + code, giữ history |

**Test:** `pytest -k 'persona or tone or smalltalk or closing or kb_answer or golden_report or golden_dialog'`
→ **764 passed, 4 failed, 1 skipped** (4 fail = `test_marketing_personas.py`, **đỏ sẵn ở HEAD** — xem §Đỏ-sẵn).
Suite trực tiếp liên quan: **695 passed** (`test_kb_{persona,persona_guard,tone,closing_turn,intent_routing,golden_dialog,golden,answer_cascade,frame_policy}`).
FE: `npx tsc --noEmit` **clean**, `npm run check:e2e` **clean**, `npx vitest run` 17 fail/104 pass = **TD-0336 đỏ sẵn** (xem §Đỏ-sẵn).
Guardrails diff-scoped (`lint-guardrails.sh --staged`) **ALL CLEAN** · `secret-scan.sh --staged` **CLEAN (BLOCK=0 WARN=0 INFO=0)** · `ruff` clean.

---

## 1 · "cảm ơn em nhé" → copy cảm ơn (root cause ở tầng COPY, không phải routing)

**Tái hiện (trước khi sửa):** `smalltalk_reply` cho **mọi** câu cảm ơn trả về `SMALLTALK_REPLY` (intro):
`'cảm ơn em nhé' → INTRO`, `'thanks nhé' → INTRO`, `'tks em' → INTRO`, `'ok cảm ơn' → INTRO`.

**Root cause theo tầng (§13.3):** **không phải** lỗi routing. Nhánh closing-turn trong `kb_answer._turn_body`
chạy T0 kNN trên câu thô **trước** rewrite, **vô điều kiện, mọi lượt, không phụ thuộc độ dài thread** — nó
đã phân loại "cảm ơn" thành `INTENT_SMALLTALK` đúng (tier `T0_smalltalk` như B báo). Lỗ hổng nằm ở
`kb_persona.smalltalk_reply`: nó chỉ có **HAI lớp** (vent / intro), **không có lớp thanks** ⇒ cảm ơn rơi vào
default = tự giới thiệu đúng lúc người ta chào tạm biệt. Vì vậy sửa ở tầng copy (generic), **cascade không
đụng một dòng** (`grep SMALLTALK_THANKS_REPLY services/runtime/ai/kb_answer.py` = 0).

**Vì sao CI không bắt được:** `test_kb_intent_routing.py::test_a_plain_greeting_still_gets_the_intro_copy`
parametrize **`"cảm ơn em nha"` nằm trong danh sách "lời chào"** và assert nó nhận INTRO — tức test đang
**khẳng định chính cái defect**. Đã chuyển case đó sang nhóm thanks (sửa expectation sai, không nới assertion).

**Fix:** `THANKS_TERMS = ("cam on", "thank", "thanks", "tks", "thks", "thanh kiu")` (folded whole-phrase, nên
"cảm ơn"/"cám ơn"/"ok cảm ơn"/"cảm ơn em nhé" đều khớp 1 marker) + `SMALLTALK_THANKS_REPLY`. Thứ tự ưu tiên
**vent > thanks > intro**: "cảm ơn em, nay mệt quá" vẫn nhận câu chỉ sang người thật.

Copy: `"Dạ, có gì đâu anh chị 💜 Tím giúp được là Tím vui rồi. Lúc nào cần tra quy định hay chế độ gì, anh chị cứ nhắn Tím nha!"`
— `kb_tone.lint` = `[]`, `score` = 1.0, 1 emoji ∈ `ALLOWED_EMOJI`, có `anh chị` + self-ref `Tím`, **không
nêu fact nào** (không chữ số), **không tự giới thiệu lại**, vẫn mời hỏi tiếp (nên nếu một câu vừa chào vừa
cảm ơn bị xếp vào thanks thì cũng không mất thông tin). Đã vào `FIXED_COPY` ⇒ tự động bị lint suite quét.

**Tách file (§6.2):** `kb_persona.py` đang 499/500 LOC. Chuyển khối **fixed terminal copy** (refusals,
ask-backs, 3 lớp smalltalk, out-of-scope, action reply, `FIXED_COPY`) sang **`kb_persona_copy.py`** mới,
theo đúng tiền lệ `kb_persona_guard.py`. Chuỗi được **copy nguyên văn** (script cắt theo dòng, không gõ lại).
→ `kb_persona.py` **392**, `kb_persona_copy.py` **219**. `kb_persona_copy` chỉ import `kb_scope.fold` +
`kb_persona_guard.DEFAULT_CONTACT` ⇒ **không cycle**. Mọi tên public re-export từ `kb_persona`.

**Test đỏ-khi-gỡ (đã chứng minh):** gỡ 2 dòng `if _THANKS_RE... return SMALLTALK_THANKS_REPLY` ⇒
**10 failed** (8 param của `test_a_closing_thanks_gets_the_thanks_copy_not_the_intro` + 2 test cascade), rồi restore.

- `test_kb_persona.py::test_the_copy_split_kept_every_public_name` — identity (`is`) cho mọi tên trong
  `kb_persona_copy.__all__` + `FIXED_COPY` phải là **cùng một dict** (giống `test_faq_clean` làm cho `faq_clean_rules`).
- `test_kb_closing_turn.py::test_a_thanks_on_the_FIRST_turn_also_ends_at_t0_with_the_thanks_copy` — ghim
  "không phụ thuộc độ dài thread": conversation chưa có lượt nào (**không** `_seed_turn`) vẫn `T0_smalltalk` + copy thanks.

**Live trong cluster** (sau `deploy-fast.sh api`):
```
thanks class live: True
reply: Dạ, có gì đâu anh chị 💜 Tím giúp được là Tím vui rồi. Lúc nào cần tra quy định hay chế độ gì, anh chị cứ nhắn Tím nha!
greeting still intro: True
```

### ⚠️ 1 file ngoài danh sách FILES TO WRITE — bắt buộc bởi invariant có sẵn
`services/runtime/ai/kb_answer_prompt.py`: **+2 dòng** `SMALLTALK_THANKS_REPLY = persona.SMALLTALK_THANKS_REPLY`.
Lý do: `test_kb_persona.py::test_prompt_module_reexports_the_persona_string_itself` parametrize theo
`sorted(persona.FIXED_COPY)` và assert `getattr(copy, name) is ...`. **Đã chứng minh test fail nếu không thêm**
(`1 failed [SMALLTALK_THANKS_REPLY]`). Ba lựa chọn — (a) thêm 2 dòng, (b) không đưa chuỗi mới vào `FIXED_COPY`
(mất lint tự động, trái mục đích của `FIXED_COPY`), (c) nới test (bị §13.3 cấm) — chọn (a). File này **không**
nằm trong danh sách NOT.

### Không sửa `intent_seed.py` — có chủ đích
`knowledge/intent_seed.py` (không phải `ai/intent_seed.py`) đã có exemplar thanks (`"cảm ơn bạn"`,
`"thanks nhé"`, `"ok cảm ơn"`) và B báo lượt đó **đã** vào `T0_smalltalk` ⇒ **không có gap routing nào đo được**.
Thêm exemplar lúc này là churn không bằng chứng (§13.1.6), và docstring của chính file cấm copy nguyên văn
câu đang fail vào seed. Để nguyên, 0 dòng thay đổi.

---

## 2 · TD-0337 — e2e ui-v2 (files: `e2e/kb.spec.ts`, `e2e/helpers/kb.ts`)

### (a) Copy từ chối — chẩn đoán trong ledger CHƯA đúng hẳn
TD-0337 ghi: copy ở HEAD là `"Tím không trả lời khi không có căn cứ, sợ sai."` nên expectation lệch.
Thực tế: **`"Tím không trả lời đoán"` VẪN là copy hiện hành** — nhưng là của **`REFUSAL_NO_EVIDENCE`**
(cổng căn cứ, tier `T_gate`). Câu test hỏi là `"Thủ đô nước Pháp là thành phố nào?"`, và `"thủ đô nước Pháp
là gì"` là **exemplar `out_of_scope` trong `knowledge/intent_seed.py`** ⇒ router dừng **sớm hơn** ở
`T0_out_of_scope`, trả **`OUT_OF_SCOPE_REPLY`**. Tức test bám **sai hằng số**, không phải copy đổi.

Sửa: thêm `REFUSAL_TEXT` (hằng số dùng chung trong helper, comment trỏ `kb_persona_copy.py`) với **hai mảnh
đặc trưng tách biệt** `outOfScope` / `noEvidence` + `refusesToAnswer`, rồi assert đúng hằng số của tier thật.
**Không** dùng regex bắt-mọi-thứ: nếu BE đổi tier hoặc đổi nghĩa câu từ chối, test vẫn đỏ.

Đồng thời **bỏ** `toContainText(TIM_TEXT.contactPrefix)`: `refuse(tier=TIER_OUT_OF_SCOPE, ...)` trong
`kb_answer.py:275` **không truyền `contact`**, và `contact_line("") == ""` (đã có test pin). Câu ngoài kho
không có văn bản nguồn nào để lấy đầu mối ⇒ **một bubble đầu mối ở đây mới là sai**. Đã ghi lý do vào comment.
(Nhánh `T_gate` ở dòng 318 cũng không truyền contact, nên assertion đó sai với cả hai đường.)

**Verify:** `test 4 · câu ngoài kho văn bản → từ chối, không trích dẫn` → **PASS 21.5s** (ui-v2 thật, model thật).

### (b) Timeout cổng FAQ — là NGÂN SÁCH CHỜ, không phải lỗi pipeline
Đo thật trên 12 lần ingest E2E trong lịch sử DB (`min(kb_faq.created_at) - kb_document.created_at`):

| Ngày | Gate delay |
|---|---|
| 2026-10-13 | **258s**, **305s** |
| 2026-10-12 | 2s, 15s, **284s** |
| 2026-10-11 | 1s, 2s, 2s, 14s, 17s, 24s, 28s |

Phân bố **lưỡng cực**: 1–28s khi model nóng vs **258–305s** khi máy swap (2 model ~40 GB). **Cả 12 văn bản
đều xuất bản đúng 1 FAQ** ⇒ cổng `faq_gen`/`faq_publish` **CHẠY ĐÚNG**, chỉ chậm. Mốc 180s rơi đúng khe
giữa hai cực ⇒ flaky theo tải máy. Đây là **độ trễ model**, đúng loại mà yêu cầu nói phải *báo cáo*, không
được "sửa" bằng cách gỡ assertion — **không assertion nào bị gỡ hay nới**.

Sửa: `INGEST_TIMEOUT` 180_000 → **420_000** (worst case 305s + đệm), comment ghi nguyên bảng số đo.
Thêm `test.setTimeout(15 * 60_000)` **riêng test 6** vì `timeout: 240_000` của project sẽ giết test **trước**
khi cổng kịp xong (240s < 305s) — không đổi mặc định của cả lane.

**Verify:** `test 6 · upload → FAQ tự sinh → sửa → nhật ký cổng` → **PASS 1.7m**.

### Full lane + flake còn lại (báo cáo, KHÔNG che)
`npm run e2e:kb` → **14 passed, 1 failed (2.4m)**. Test đỏ = test 2, nhận
`GUARD_BUSY_REPLY` (`"Em đang bận xíu, anh chị thử lại sau một chút nha 🥲"`).

**Nguyên nhân có bằng chứng, không phải lỗi code:** đó là R-11 **fail-closed** khi guard-tier model
lỗi/timeout. `guard_event` trong 40 phút: `('block','politics','model', 19)`, `('block','sexual','model', 2)`,
**`('block','none','error', 1)`** ← đúng một dòng `source='error'` = lượt đó. Harness xử **đúng thiết kế**
(fail-closed), câu chỉ không được trả lời vì model guard quá chậm. Chạy lại riêng test 2 → **PASS 4.0s**.
Khớp y nguyên mô tả sẵn trong TD-0337 ("test 2 flaky do backpressure, lượt chạy lại pass").

**Không** đặt `retries: 1` (sẽ che flake thật, và `playwright.config.ts` ngoài scope `e2e/**`) → ghi **TD-0340**
để B quyết chính sách.

### Lưu ý hạ tầng khi chạy lane này
`playwright.config.ts` mặc định `PLAYWRIGHT_BASE_URL=http://localhost:8088`. Ingress host của ui-v2 là
**`agentops-v2.test`** nhưng **không có trong `/etc/hosts`** (chỉ `agentops.test keycloak.test s3.agentops.test`)
⇒ chạy thẳng vào host đó = `ERR_CONNECTION_REFUSED`/DNS fail, và `https://agentops.test/login` là **UI v1**
(ingress `/` → `agentops-ui`). Mình **không sửa `/etc/hosts`** (đụng cấu hình máy). Đã dùng
`kubectl port-forward svc/agentops-ui-v2 8088:80` — đúng cách handoff `enterprise-scale-25k-stage-2-int` đã
dùng, và **không bypass đường API**: nginx trong pod ui-v2 tự `proxy_pass /api/ → agentops-api:8000`, tức
cùng pod mà ingress `agentops-v2.test` trỏ tới. Muốn chạy qua ingress thật thì cần thêm 1 dòng
`/etc/hosts` cho `agentops-v2.test`.

---

## 3 · Đổi tên path không-tiếng-Anh (§13 "Định danh trên URL/URI")

**Đã đổi (7 file, `git mv`, đã staged):**

| Cũ | Mới | Vì sao |
|---|---|---|
| `docs/guide/huong-dan-su-dung.html` | `docs/guide/user-guide.html` | B chỉ định. `docs/guides/` **đã tồn tại** ⇒ **giữ nguyên thư mục `docs/guide/`**, chỉ đổi tên file (đúng chỉ dẫn) |
| `docs/brd-templates/samples/BRD-sample-1-doi-soat-vi-dien-tu.{docx,md}` | `…/BRD-sample-1-e-wallet-reconciliation.{docx,md}` | B chỉ định |
| `docs/brd-templates/samples/BRD-sample-2-giam-sat-gia.{docx,md}` | `…/BRD-sample-2-price-monitoring.{docx,md}` | **sweep phát hiện thêm** ("giám sát giá"), không thuộc dir miễn |
| `docs/plans/kb-policy-chatbot-chot-phuong-an.html` | `docs/plans/kb-policy-chatbot-decision.html` | **sweep** ("chốt phương án") |
| `docs/specs/nhan-su-agent-org.html` | `docs/specs/agent-org-chart.html` | **sweep** ("nhân sự"); chọn `agent-org-chart` cho khớp code có sẵn (`routes_org_chart.py`, endpoint `/org-chart`, `AgentOrg.tsx`, `27-agent-org.spec.ts`) |

**Tham chiếu đã cập nhật (12 file)** — `CLAUDE.md`, `docs/plans/dashboard-run-creator-column.html`,
`docs/specs/excel-multi-sheet-selection.html`, `docs/brd-templates/BRD-template.md`,
`docs/specs/portal_v2/v2-eval-plan.html`, `docs/specs/kb-policy-chatbot.html`,
`docs/agentops-platform-architecture.html`, `docs/specs/agent-org-chart.html`,
`services/ui/e2e/comprehensive/27-agent-org.spec.ts`, `services/ui/src/pages-next/AgentOrg.tsx`,
`services/tests/test_org_chart.py`, `services/api/routes_org_chart.py` (4 file cuối là **doc-link trong
comment/docstring** — bỏ qua thì thành link chết).
Gồm cả `BRD-template.md` dòng 17: ví dụ tên file `BRD-doi-soat-vi-dien-tu.md` → `BRD-e-wallet-reconciliation.md`
(là hit của grep `doi-soat-vi-dien-tu`, và để template không dạy chính cái vi phạm).

**Residual:** `git ls-files | xargs grep -l 'huong-dan-su-dung|doi-soat-vi-dien-tu|giam-sat-gia|chot-phuong-an|nhan-su-agent-org'` → **NONE**. Mọi path mới đều resolve (đã kiểm `-f`).

**CỐ Ý KHÔNG đổi:**

| Giữ nguyên | Lý do |
|---|---|
| `docs/requirements/af/long-chau/F-NhungMTH5-AI_Ready_DoiSoatThue.docx` | `docs/requirements/` = input khách hàng, **miễn theo yêu cầu** |
| `services/ui/src/i18n/vi.json` | `vi` là **mã ISO 639-1**, không phải transliteration (cặp `en.json`/`vi.json` đúng chuẩn) |
| `services/tests/fixtures/an_khoa_agent_spec.json` | **danh từ riêng của persona** trong DATA fixture (`"name": "An Khoa"`, `agent_id: an_khoa_001`), không phải URL/route/path key. §3.2 cho phép tên use-case ở test/fixture; đổi tên file sẽ kéo theo đổi node id `an_khoa` trong `test_acceptance_trial.py` + `test_executor_ai_generated.py` = churn ngoài scope |
| `docs/brd-templates.zip` | **không được git track** (`git ls-files` rỗng) ⇒ ngoài phạm vi; tên cũ vẫn nằm trong archive. Nếu zip này còn phát hành thì cần regenerate (ngoài scope) |
| Nhãn hiển thị tiếng Việt (vd "Tài liệu chốt phương án", `<title>`, `"Điều 5 › Khoản 2"`) | §13: **nhãn hiển thị vẫn tiếng Việt**, chỉ định danh máy-đọc mới phải tiếng Anh |

**FE/API route segments đã kiểm — toàn tiếng Anh, không phải đổi:** `/kb-chat`, `/kb-admin`,
`/content-safety`, `/documents`, `/overview`, `/runs`, `/sessions`, `/teams`, `/workflows`, `/login`.

**👉 Nhận xét cho B (không tự quyết):** `docs/guide/` giờ có **`user-guide.html`** (2783 dòng, "Sổ tay Hướng
dẫn Sử dụng") **cạnh `agentops-user-guide.html`** (542 dòng) — hai tên gần như trùng nghĩa, mà `CLAUDE.md`
lại chú là `(VN)` + `(EN)` dù **cả hai `<title>` đều tiếng Việt`. Mình làm **đúng tên B chỉ định** và không
tự đổi sang tên khác; B xem có nên gộp hoặc đặt tên theo vai trò (vd `user-handbook.html` vs `user-guide.html`).

---

## 4 · TD-0335 — KPI dialog trong `kb_golden_report`

- `DIALOG_KPIS` += **`conversations_with_multiple_openers`** (có trong `THRESHOLDS` ⇒ card **tô màu theo
  ngưỡng**; trước đây gate fail chỉ hiện dạng text, không có số để đọc) và **`salutation`** (lớp artefact,
  **không** gated riêng — nó cuộn vào `artefact_labels`).
- `_DIALOG_COLS` += **`multiple_openers`** + **`salutation`**. Lưu ý quan trọng: cột per-conversation phải
  dùng khoá **`multiple_openers`** (0/1 của `score_conversation`), **không** phải
  `conversations_with_multiple_openers` (chỉ tồn tại ở aggregate) — nếu dùng khoá aggregate thì mọi ô sẽ
  **rỗng**, tức "đã hiện metric" là tuyên bố sai. Có test ghim cả hai chiều.
- `--compare` **tự có** vì `render_compare` duyệt `DIALOG_KPIS`.

**Test đỏ-khi-gỡ (đã chứng minh):** gỡ 4 entry ⇒ **4 failed** (`test_every_gated_dialog_metric_has_a_kpi_card`
ép `set(THRESHOLDS) ⊆ DIALOG_KPIS` nên **thêm ngưỡng là tự động phải có card**;
`test_dialog_columns_use_the_per_conversation_keys`; 2 test render/compare), rồi restore.

### ⚠️ 1 file mới ngoài danh sách — do budget §6.2
`kb_golden_report.py` **đã ở đúng 500/500** (budget route-khác = 500, **không** có trong
`scripts/.code-health-size-baseline.tsv`) ⇒ thêm bất kỳ dòng nào là **BLOCK**. Nén comment/tuple chỉ gỡ được
~2 dòng. Theo đúng tiền lệ repo (`kb_persona_guard`, `faq_clean_rules`, `agentOpAdapterShapes` — "tách chỉ vì
guardrail LOC"), đã tách khối **zero-logic** `_CSS` (47 dòng stylesheet) sang
**`services/runtime/ai/eval/kb_golden_report_css.py`**, import lại thành `CSS`.
→ `kb_golden_report.py` **462/500**, file CSS **65**.
**Đã verify chuỗi byte-identical với HEAD** (`CSS byte-identical to HEAD: True`) — lần đầu mình làm rơi ký tự
`\n` mở đầu, đã phát hiện bằng so sha và sửa, nên `<style>` render y như trước.

---

## 5 · Runbook prod — "API phải 1 replica" đã lỗi thời

**Đối chiếu thực tế trước khi sửa (không tin runbook):**

| Khẳng định | Kiểm tại | Kết quả |
|---|---|---|
| SSE Redis-backed | `services/api/sse_bus.py` + `sse_bus_redis.py` | ✅ mirror mọi event lên `sse:v1:<tenant>:<stream_id>`; `mode=redis` **fail loud** khi Redis chết, `auto`/`memory` **degrade im lặng** về bus in-process |
| HPA sở hữu số replica | `templates/deployment.yaml` | ✅ `replicas` bọc trong `{{- if not .Values.hpa.enabled }}` ⇒ `hpa.enabled=true` thì Deployment **không** render `replicas` |
| Ngưỡng HPA | `agentops-api/values.yaml` | ✅ `hpa.enabled: true`, min **2**, max **10**, CPU 70/mem 80, Pods-metric **opt-in** (`customMetric.enabled: false`) |
| Pin ADR-0005 đã gỡ | `values.yaml` comment đầu file | ✅ "The old replicaCount=1 pin (ADR-0005 single-replica invariant) is LIFTED" |
| Mode đang set | `values.yaml` / `values-local.yaml` | `auto` (chart) / `redis` (local) |
| Thực tế cluster | `kubectl get pods -n ho-agentops` | **2 pod api** đang chạy |

**Đã sửa:** §2.4 viết lại (tiêu đề "SSE is Redis-backed, HPA owns the count") · §2.2 khối `export API_REPLICAS`
(1 → 2, kèm điều kiện) · bảng component (API "MUST run replicaCount=1" → "scales horizontally") · dòng
connection-budget (phải tính lại cho `maxReplicas: 10`) · dòng deploy-note · gap #3 **re-scoped**.
Header: giữ **Version 2.1** + ghi "amendment 2026-10-13", `Last reviewed` → 2026-10-13.

**Giữ history:** dòng trong **v2.1 RECONCILIATION NOTICE** *không* bị xoá — thêm dấu
*"(History: true on 2026-06-07. **SUPERSEDED 2026-10-13** … see §2.4)"*.

**Trỏ điều kiện:** yêu cầu nói "kb-selfhost-deploy-runbook.md **§6**", nhưng file đó dùng heading `Phase N`
và điều kiện multi-replica thật nằm ở **`### STEP 5.4 — Replicas / HPA (pin "1 replica" đã GỠ)`** (Phase 5)
+ 2 dòng troubleshooting. Runbook mới trỏ **STEP 5.4** (đúng vị trí), liệt kê đủ 3 điều kiện:
`AGENTOPS_SSE_BUS_MODE=redis` (fail-loud; `auto` degrade im lặng ⇒ phải 1 replica) + **Redis HA live** +
**TD-0320 deployed & TD-0315 committed**; thiếu 1 ⇒ `hpa.enabled=false` + `replicaCount=1`; theo dõi
`agentops_sse_bus_fallback_total` khi soak.

### 🔴 Phát hiện ngoài scope sửa — ghi TD-0338
**5 overlay per-env vẫn ghim `replicaCount: 1` + HPA off**, kèm banner *"HARD CONSTRAINT: API replicaCount
MUST be 1"* và *"Autoscaling DISABLED"* (`infra/helm/values-{on-prem,fpt-cloud,fpt-ai-factory,hyperscaler-aws,hyperscaler-gcp}.yaml`).
Tức v2.1 nói "overlay sai vì đặt 2/3" → overlay **đã** bị patch về 1 → **giờ lý do đã bị gỡ mà overlay thì
chưa**, nên deploy bất kỳ overlay nào hôm nay là API bị giữ ở **1 pod**. Các file này **không** thuộc
FILES TO WRITE của stage ⇒ **không sửa**, chỉ ghi vào runbook §2.4 (OPEN GAP) + **TD-0338**.

---

## Đỏ-sẵn (đã chứng minh baseline, KHÔNG phải do stage này)

| Suite | Kết quả | Chứng minh |
|---|---|---|
| `test_marketing_personas.py` | 4 failed | **`git worktree add --detach tmp/wt-head HEAD`** (3d79d6f7) → **cùng 4 failed/16 passed**. Nguyên nhân: spec `publish.post` (`an_dang_bai`) dùng `operations/0/params/format: 'json'`, ngoài enum `['xlsx','csv','pdf','text','md','txt','docx','attachment']`. File test **không** tham chiếu `kb_*` (grep 0). → **TD-0339**. Worktree đã remove. |
| `vitest` (ui-v2) | 17 failed/104 passed | `vite.config.ts` `include: ["src/**/*.{test,spec}.{ts,tsx}"]` ⇒ **vitest không nạp `e2e/`** (`vitest list \| grep -c e2e` = 0). Stash đúng 2 file e2e của mình → **y nguyên 17 failed/104 passed**. Nguyên nhân = `localStorage` undefined trong jsdom = **TD-0336 (đã ghi là đỏ sẵn ở HEAD)**, cộng việc đang-làm của stage khác trong `ui-v2/src/`. |
| `lint-guardrails.sh` (whole-repo) | 2 BLOCK | `spec_workflow.py` (1103 > ceiling 1098) + `intake_from_columns.py` (514 > 500). **Cả hai `UNCHANGED vs HEAD`**. Hook chạy **diff-scoped** nên không chặn commit của stage này; đã có trong ledger. |

**Kết luận: nhánh KHÔNG thêm net-new failure nào.**

## Ledger
- **TD-0335 → Done** (evidence đầy đủ) · **TD-0337 → Done (a)+(b)** (kèm **sửa lại chẩn đoán** về hằng số copy).
- **Mới:** **TD-0338** (overlay helm ghim 1 replica, P2) · **TD-0339** (marketing spec `format: 'json'`, P2) ·
  **TD-0340** (chính sách retries/flake guard-busy, P3).

## Trạng thái git (CHƯA commit, CHƯA push — đúng yêu cầu)
7 rename + 13 file của mình **đã `git add`** (rename cần staged để git nhận là rename).
**Các file tham chiếu mình sửa thì CỐ Ý để unstaged** vì chúng có thể chứa cả thay đổi đang-làm của stage
khác (`CLAUDE.md`, `docs/specs/kb-policy-chatbot.html`, `docs/agentops-platform-architecture.html`,
`docs/specs/portal_v2/v2-eval-plan.html`, `docs/specs/excel-multi-sheet-selection.html`,
`docs/plans/dashboard-run-creator-column.html`, `docs/brd-templates/BRD-template.md`,
`services/ui/e2e/comprehensive/27-agent-org.spec.ts`, `services/ui/src/pages-next/AgentOrg.tsx`,
`services/tests/test_org_chart.py`, `services/api/routes_org_chart.py`).
**Orchestrator: phải commit các file tham chiếu CÙNG commit với rename**, nếu không sẽ còn link chết.

## Việc orchestrator nên biết
1. Đã `deploy-fast.sh api ui-v2` (107s, pod Running, `/api/healthz` 200). **Không** đụng ollama/host app.
2. Mở 2 port-forward trong session: `5433→postgres` (test PG) và `8088→svc/agentops-ui-v2` (lane e2e).
3. Golden/eval **chưa chạy** ở stage này (thuộc Stage 2) — copy thanks là **deterministic**, không gọi model,
   nhưng nó **đổi chữ của lớp lượt "cảm ơn"** nên khi so golden với run trước hãy **loại lớp lượt đó** (đúng
   luật §7.2 "loại các lớp lượt mà một bản vá đổi SAU baseline") để delta phản ánh model chứ không phản ánh bản vá này.
