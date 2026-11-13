# Stage D · agent `review` — Senior review §8 toàn bộ Wave 1 (chặng 1)

> Repo `/Users/koi/Documents/workspaces/agentos` · origin kết thúc `aix-bo/agentos.git` (đã verify lệnh đầu) · baseline HEAD `35e4362`
> Phạm vi: `git diff HEAD` (**75 file tracked, +9 343/−2 777**) + **~110 file mới** untracked. **BỎ QUA** `docs/architecture/**` + `docs/architecture/_tools` (việc khác).
> Nguồn đã đọc: spec `docs/specs/v3-digital-workforce.html` (T-1·T-2·T-15·T-23·T-26·T-27·T-28·T-29·T-31·T-36·T-39·T-40·T-41) + **12** handoff `docs/_handoff/v3-chang1-w1-*.md` + brief wave 1 + `.kiro/steering/rules.md`.
> KHÔNG commit · KHÔNG push · KHÔNG `git stash` · KHÔNG chạm `frt-aix-bo` / `kind-ho-agentops` / `kind-frt-data`.

## Trạng thái: ✅ XONG

**VERDICT: SẴN SÀNG ở tầng code — 0 P0 · 0 P1 còn mở trong phạm vi sửa được.**
3 P1 phát hiện: **2 đã tự vá** + **1 là quyết định chính sách của B** (TD-0436). 23 dòng nợ vào ledger (**TD-0436…TD-0458**). Scan **BLOCK=0**. Test **967 BE + 114 BFF + 165 FE xanh toàn bộ**.
**CHƯA ĐÓNG ở tầng dữ liệu/chính sách**: 3 khoảng trống đều cần B (tuổi token phiên · ai seed kho nhãn intent · bề mặt "mở phạm vi" cho `publish_wide`) — xem §8.

---

## 1. Findings — bảng P0–P3

| # | Sev | file:line | Phát hiện (bằng chứng) | Action |
|---|---|---|---|---|
| **R-1** | **P1** | `services/bff/src/proxy.ts:61` | **`/bff/api/metrics` đi vòng chính sách 403 của ingress.** Ingress cố ý 403 `/api/metrics` (scrape nội cụm, không auth) — đo lại: **403**. Qua proxy BFF với một phiên web thường: **200, size=72 768, 136 series `agentos_*`**, trong đó 4 series mang nhãn tenant (`agentos_issues_per_100_runs{tenant="fptshop"}` …) ⇒ người đăng nhập của tenant nào cũng đọc được số vận hành của tenant khác (§8.6 *no-leak*). | ✅ **ĐÃ VÁ** — thêm `/metrics` vào `DENIED_CORE_PATHS` (khớp **chính xác** ⇒ `/metrics/value/*` có RBAC thật **vẫn** proxy). +2 test, **đỏ-khi-gỡ đã chứng minh** (gỡ 1 phần tử Set → 1 failed). |
| **R-2** | **P1** | `services/ui-v2/src/lib/v2ResourceUrl.ts:22` | **Mọi link tải artifact 401 sau T-36.** `authToken()` nay trả `null` (đúng ADR-0068) ⇒ URL dựng ra `/api/v2/...` **không còn** `?t=`. Live trên route thật `/v2/setup/skills/…/test-run/file`: core-direct = **401 `missing bearer token`**; cùng path qua BFF cùng cookie = **422** (đã qua auth, vào validation handler). Hai nút hỏng: `FullValidatePanel.tsx:88`, `RecordingReview.tsx:48`. Regression net-new của wave. | ✅ **ĐÃ VÁ** — tải đi qua base dữ liệu của `lib/http` (`/bff/api/...`), bỏ tham số token luôn-`null`; 3 call-site + test cập nhật; WS **giữ** đường core + ticket (proxy tước header `upgrade`). +1 test đỏ-khi-gỡ. |
| **R-3** | **P1** | `services/runtime/intent/gateway.py:168` (cũ) | **Nhánh guard-block audit text THÔ vào cột `text_redacted`.** Mọi nhánh khác ghi `redacted`; riêng nhánh bị guard từ chối ghi `text[:2000]` — đúng những lượt dễ chứa PII nhất, trái §4.5 ("guard_event đã REDACT") / §4.6 và trái **chính docstring** của module. Kèm bug sentinel: `if not redacted` coi **lượt rỗng** là guard-block. | ✅ **ĐÃ VÁ** — S0 **luôn** redact (redactor là deterministic, không gọi model), cờ `blocked` trả tường minh. +2 test, **cả hai đỏ-khi-gỡ đã chứng minh**. |
| **R-4** | **P1** | `services/bff/src/config.ts:71` + `services/api/auth.py::login` | **Phiên web chết sau 5 phút nhưng BFF vẫn báo còn sống.** Đo: access token Keycloak `exp−iat = **300 s**`; phiên BFF **8 h / idle 1 h**; core ROPC trả đúng `{access_token, user}` — **không** `refresh_token`; BFF **không có** logic refresh (`session.refreshToken` chỉ được lưu, chỉ ở đường OIDC). Live trên phiên 28 phút: `/bff/auth/session` → **200 `{"authenticated":true,…}`** còn `/bff/api/auth/me` → **401 "Signature has expired"**. Silent-wrong ở biên (§0 bất biến 4). *(Giải thích vì sao 43 lệnh E2E của stage trước xanh: tất cả chạy trong 5 phút sau login.)* | ⬜ **CHỜ B** — tuổi token là quyết định chính sách, reviewer KHÔNG tự áp (§8.6). 3 đường ở **TD-0436**. |
| R-5 | P2 | `migrations/intent_gateway.py:58` | **RLS bật mà không hiệu lực.** Live: `intent_event`/`intent_example` `relrowsecurity=True` **`relforcerowsecurity=False`**, `owner=agentos`, `current_user=agentos` ⇒ owner bypass; và **không chỗ nào** trong tầng intent set `app.tenant` (chỉ `runtime/knowledge/rls.py` có). Không rò hôm nay (cách ly đến từ SQL tham số hoá) nhưng `ho_access.CROSS_TENANT_READ_ENABLED` lại treo điều kiện "sau khi RLS enforce thật". | **TD-0437** (role/DevOps, ngoài review) |
| R-6 | P2 | `_workflows_lifecycle_state.py:462` | **Cổng `workflow.publish_wide` không đường nào chạm tới** — đã tự verify lại e2e F2: không route nào ghi `workflows.visibility`; chỗ duy nhất là INSERT clone `_workflows_lifecycle_routes.py:381`. Đối lập: đường **skills** có thật và gate **trên đúng giá trị sắp persist**. | **TD-0438** + CHỜ B |
| R-7 | P2 | `ai/activate_flow.py:507`, `ai/builtin_usecase_teams.py:203` | **Đường thứ hai ghi `workflow_versions`** bên cạnh publisher tự khai "DUY NHẤT": hardcode `version="1.0.0"` **và thiếu `tenant_id`** (publisher canonical có ghi). Vi phạm §13 "không mở đường thứ hai". | **TD-0441** (owner `ai/**`) |
| R-8 | P2 | `guard/__init__.py:40` | Surface `intent` **chưa** trong `CONVERSATIONAL_SURFACES`. Guard **đang** chạy (live `agentos_guard_decision_total{direction="input"}` = 3/3 lượt) — thiếu là **test hợp đồng**, nên một refactor sau có thể bỏ guard mà không gate nào đỏ. | **TD-0440** |
| R-9 | P2 | `eval/kb_golden_run.py:49` | `DEFAULT_BASE = "https://agentops.test/api"` — **tên v2**. Chạy runner không `--base-url` trên máy có hosts v2 ⇒ bắn traffic eval (model thật) vào **cụm v2 của người khác**. | **TD-0446** |
| R-10 | P3 | `_lifecycle_permissions.py:…`, `_skills_access.py`, `_workforce_permissions.py` | **Nhánh fallback nay là dead code**: đã verify live 7/7 khoá mẫu đều có trong `permissions.PERMISSIONS` ⇒ `_registry_has()==False` không bao giờ chạy, nhưng vẫn là một **đường authorization thứ hai** nằm trong code. | **TD-0453** |
| R-11 | P3 | `_workforce_permissions.py:register_error_codes` | Splice error code **lúc import** + in `INFO … error code(s)` mỗi lần boot ⇒ khớp `grep -i error` khi soi log pod (đã gây báo động giả ở 2 handoff). | **TD-0443** |

**Đã kiểm và KHÔNG phải finding** (nêu để không ai phải kiểm lại): denylist `/auth/login` **không** lách được (thử 4 biến thể qua ingress: `../`, `%2e%2e`, `//auth//login/`, `Auth/Login` → đều **404 `core_path_not_proxied`**; nginx chuẩn hoá trước BFF); `uq_workers_display_name_ci` là **UNIQUE toàn cục** trong DDL **chặng 0** nên check trùng tên global trong `create_worker` là **khớp schema**, không phải bug của wave; `tenant_id = ''` visible cho mọi tenant **là convention có thật** của repo (grep 18 chỗ: `store.py`, `departments_store.py`, `routes_audit_inbox.py`, `_kb_db.py`…); cổng duyệt **skills** không lách được bằng "create wide → publish personal" (gate chạy trên `target_visibility` = chính giá trị `UPDATE` sắp ghi).

---

## 2. Scope ✅/❌ theo T (đã ghi vào spec §Tasks, Pass 5)

| T | Status | Gọn |
|---|---|---|
| T-1 | ✅ BE · ❌ FE | cây 3 tầng thật (live 4 khối/19 node/12 nhân viên số); **trang org chart FE chưa có** |
| T-2 | ✅ | `/workers` + `/workforce/org-chart`, contract test 2 phía, 15 khoá, không rò `tenant_id`, `workers.publish` áp cả create+patch |
| T-15 | ❌ từng phần | S0–S7 + golden 310 câu + runner exit≠0; **`intent_example` rỗng ⇒ 100% fallback**; strict **0,8879 < 0,95**; R-3 đã vá |
| T-23 | ❌ từng phần | policy-as-data + tường hai chuỗi trong code + audit; **RLS không hiệu lực** ⇒ cross-read vẫn OFF; gộp `frt`→`ho` HOÃN |
| T-26 | ❌ từng phần | live `unpinned=0 pinned=3`, bản cũ tôn trọng nguyên văn, seed không ghi đè; **`runs.workflow_version_id` nullable** + thiếu cột `status` + 2 writer ngoài publisher |
| T-27 | ✅ BE · ❌ picker FE | CRUD/versions/publish/deprecate/clone/dependents + gate duyệt đúng; **picker wizard FE chưa có**; lỗi chưa qua error-contract |
| T-28 | ❌ từng phần | 13 route `UNGATED: []`, diff nhận cả 2 dạng ref, ownership 403 live; **`publish_wide` chết trên đường chạy** |
| T-29 | ✅ BE · ❌ FE/golden | 201 đúng 18 khoá, `human_task_id` non-null, timeline giọng `anh chị`, `/open-in-wizard` có; **deep-link FE + case→golden chưa** |
| T-31 | ✅ | `tested` thật, copy-on-write, rollback ⇒ `upgrade_proposals`, loại kỹ năng persist + nạp lúc boot |
| T-36 | ❌ từng phần | token rời hẳn trình duyệt + CSRF 3 lớp fail-closed + 114 test; **R-1/R-2 đã vá**; **R-4 CHỜ B**; **endpoint ghép theo màn hình chưa có**; SSE qua BFF chưa E2E |
| T-39 | ❌ | Granian + flamegraph + chạy lại baseline; **10,5 rps < 15**; OOM khi `workers>1`; msgspec/orjson/polars **cố ý** không wire |
| T-40 | ✅ · ❌ 1 phần | 6 series live, `issues_per_100_runs=66,667` khớp traffic E2E, mẫu số 0 ⇒ *unavailable*; **dòng "Done = số đo" chưa thêm** |
| T-41 | ❌ từng phần | job idempotent chạy trên **schema v2 THẬT** + reconcile + runbook; **chưa chạy ETL thật** ⇒ KB v3 rỗng; cutover/tắt v2 chưa |

---

## 3. Tech-freshness (§8.4) — 7/7 dep mới **đều là bản mới nhất**

| Dep | Ghim trong repo | Mới nhất (lệnh thật) | Verdict |
|---|---|---|---|
| `openid-client` | 6.8.8 | `npm view` = **6.8.8** | ✅ + Context7 `/panva/openid-client/v6.8.8`: BFF dùng **đúng** API v6 hiện hành (`discovery`→`randomPKCECodeVerifier`→`calculatePKCECodeChallenge`→`buildAuthorizationUrl`→`authorizationCodeGrant({pkceCodeVerifier,expectedState})`, `state` chỉ khi `!supportsPKCE()`, `execute:[allowInsecureRequests]`) — **0 API deprecated** |
| `@fastify/cookie` | 11.1.3 | **11.1.3** | ✅ `signed` + `unsignCookie` có trong typings đã cài |
| `ioredis` | 6.0.0 | **6.0.0** | ✅ 3 option đang dùng (`lazyConnect`, `maxRetriesPerRequest`, `enableOfflineQueue`) đều còn trong `RedisOptions.d.ts` v6 |
| `granian` | 2.8.4 | `pip index versions` = **2.8.4** | ✅ |
| `msgspec` | 0.22.0 | **0.22.0** | ✅ (cố ý **chưa wire** — đo trước đã, §T-39) |
| `orjson` | 3.13.0 | **3.13.0** | ✅ (chưa wire, như trên) |
| `py-spy` | 0.4.2 | **0.4.2** | ✅ chạy được **trong pod** |

---

## 4. Boundary shape (§8.5) — đọc **cả hai phía**

| Hợp đồng | Kết quả |
|---|---|
| `PageMeta` ↔ 6 schema `*Page` | ✅ **nợ P1 của handoff đã ĐÓNG** — `additionalProperties:false` đã bỏ kèm comment IR-W3 ⇒ không ghi ledger |
| OpenAPI `Worker`/`Skill`/`Issue` ↔ response live | ✅ 15/15 · 15/15 · 18/18 khoá; **không** rò `tenant_id` |
| OpenAPI `/workflows*` ↔ route | ⚠️ còn `type: object, additionalProperties: true` ⇒ boundary **không có gate** (**TD-0458**); `/versions` nhân đôi `definition_json`+`definition` và lộ `tenant_id` (**TD-0450**); `versions` dùng khoá `id` còn `publish` dùng `version_id` (có chủ đích, `diff` nhận cả 2 ⇒ FE không kẹt) |
| BFF `/auth/*` ↔ `ui-v2/lib/api.ts` | ✅ `scope:"session"` → `/bff/auth/{login,logout}`, `/auth/session`; response **chỉ** `{user}` / `{authenticated,user}` — **không token** |
| BFF proxy `/api/*` ↔ core | ✅ sau vá: denylist `/auth/login` + `/metrics`; strip `cookie`/`authorization`/hop-by-hop vào, strip `set-cookie`/`content-encoding` ra; **redirect `manual`** (không thành proxy mở) |
| `v2DownloadUrl` ↔ core file route | ❌→✅ **R-2**: đã trace **một giá trị** E2E (401 core-direct → 422 qua BFF = đã qua auth) |
| migration ↔ query | ✅ chứng minh bằng **967 test chạy trên PG thật** (DDL thật, không mock); 3 migration mới **đều `IF NOT EXISTS`**, đã đăng ký trong `migrations/__init__.py` |
| guard registry ↔ surface intent | ❌ thiếu entry (**TD-0440**) — guard vẫn chạy, mất **gate** |

---

## 5. Test thật (số dán nguyên)

```
BE  (PG :5434, -n 2, bọc perl alarm)   447 passed (399s)  +  520 passed (541s)  = 967 passed
BE  (sau 3 bản vá, suite liên quan)    204 passed (52s)  ·  47 passed (42s)
BFF (npm run check = tsc+eslint+vitest) 8 files, 114 passed   (trước vá: 112)
FE  (check:fe = lint+tsc+tsc-e2e)       exit 0
FE  (vitest, node@20)                   21 files, 165 passed  (trước vá: 164)
Gate repo: scripts/lint-guardrails.sh (whole-repo) → exit 0, "PASSED WITH WARNINGS: 64" (0 BLOCK)
```
**Đỏ-khi-gỡ đã chứng minh từng bản vá** (gỡ fix → test đỏ → phục hồi): R-1 `1 failed/21`, R-3 `1 failed` (PII) + `1 failed` (sentinel).
**Đỏ sẵn trên baseline**: 92 test đỏ trên HEAD `35e4362`, 3 slice độc lập đã chứng minh bằng `git worktree --detach` (KHÔNG `git stash`) → **TD-0456**; wave 1 **không thêm net-new failure**.

## 6. Scan bảo mật

`scripts/secret-scan.sh` trên **218** file đổi/mới (trừ `docs/architecture`): **BLOCK=0 · WARN=1 · INFO=32**.
- WARN duy nhất: `services/bff/test/helpers.ts:89` — literal `'CORE_ACCESS_TOKEN_SHOULD_NEVER_REACH_BROWSER'`, là **sentinel tự-mô-tả của test**, không phải secret. ✅ accept.
- INFO=32: creds dev local trong handoff (`agentos:agentos@127.0.0.1:5434`) + fixture PII **synthetic** trong test (gồm 2 fixture tôi mới thêm) — whitelist Phụ lục A.
- Scan **semantic** (gán literal cho biến tên credential, chuỗi email+phone+tên thật, connection-string, comment "remove before commit"): **0** phát hiện thật (duy nhất `etl_v2/translate.py:37 NULL_TOKEN="\x1eNULL\x1e"` = sentinel).

## 7. Dấu chân của agent này (drift check §13.4)

Sửa **6 file** (tất cả trace được về R-1/R-2/R-3) + **3 file tài liệu**:
```
services/bff/src/proxy.ts                                  R-1 (denylist + docstring)
services/bff/test/proxy.test.ts                            R-1 (+2 test)
services/ui-v2/src/lib/v2ResourceUrl.ts                    R-2
services/ui-v2/src/lib/v2ResourceUrl.test.ts               R-2 (+1 test)
services/ui-v2/src/components/wizard/steps/FullValidatePanel.tsx   R-2 (call-site)
services/ui-v2/src/components/wizard/RecordingReview.tsx   R-2 (call-site + comment)
services/runtime/intent/gateway.py                         R-3
services/tests/test_intent_gateway.py                      R-3 (+2 test)
docs/techdebt/TECHDEBT.md · docs/specs/v3-digital-workforce.html · docs/_handoff/v3-chang1-w1-review-done.md
```
Không thêm cờ/tham số/endpoint/trang nào ngoài spec. Không refactor tiện tay. **KHÔNG commit, KHÔNG push.** Không chạm `frt-aix-bo`/`kind-ho-agentops`/`kind-frt-data`. Không in token/secret (token → `<redacted>`; cookie chỉ in tên+độ dài).
Ledger: **TD-0436…TD-0458** (23 dòng, gộp đề nghị của 12 handoff + 6 phát hiện của pass này). Trùng **không** tạo dòng mới: PG `:5434` flaky ⇒ đã là **TD-0435**; `host-ollama` namespace ⇒ **TD-0421**.

---

## 8. 🔴 CHỜ B — danh sách tổng hợp từ MỌI handoff wave 1 (12 mục)

| # | Câu hỏi | Vì sao không tự quyết | Nguồn |
|---|---|---|---|
| **B-1** | **Tuổi phiên web.** (a) core ROPC trả `refresh_token` + BFF refresh (đúng ADR-0068); (b) nâng `accessTokenLifespan` realm `agentos`; (c) tối thiểu: coi phiên hết hạn khi token hết hạn (fail-loud, **không** sửa UX 5 phút). | Chính sách bảo mật token, đổi hành vi người dùng | **review R-4 / TD-0436** |
| **B-2** | **Ai seed `intent_example`, wave nào?** (tay / `intent_golden_generate.py` / ETL v2). Không seed ⇒ T-15 không định tuyến gì và mọi mốc intent không đo được. Xử **cùng** nhánh redactor ăn câu chào. | Ownership + thứ tự wave | e2e F1/F4 · **TD-0439** |
| **B-3** | **Bề mặt "mở phạm vi" cho quy trình** (wizard? `PATCH /workflows/{id}` nhận `visibility`?) — tới khi có, cổng duyệt L3+ chết trên đường chạy. | Thiết kế UX + phạm vi wave | e2e F2 · **TD-0438** |
| **B-4** | **RBAC `open_to_all`**: brief muốn auditor **403** ở `POST /workflows`, nhưng `_lifecycle_permissions` khai **tường minh** `open_to_all=True` cho `workflow.create` ("Tạo quy trình (**bản nháp**)") + `issue.report`. Giữ hay siết theo vai? | Ma trận quyền = chính sách | e2e F7 |
| **B-5** | **Mốc R-37 15 rps/pod**: (a) nâng CPU 2,5–3 core (+memory nếu `workers>1`), (b) hạ mốc + HPA theo pod, (c) bỏ embedding khỏi đường nóng. Và `OMP_NUM_THREADS=1` có thành default chart? | Ngân sách hạ tầng | perf OQ-P1/P2 · **TD-0447** |
| **B-6** | **`OrgChartWorker.worker_id`**: (a) nới `type: string`, hay (b) ETL cấp lại id `wk_*` cho persona carried v2? Hiện đặt tạm (a). | Hợp đồng công khai | integ-core OQ-1 |
| **B-7** | **Gộp tenant `frt` → `ho`** (5 file / 3 owner). Kèm hazard: `finetuning/dataset_builder.py:33` loại `'frt'` như "hub không giao dịch" ⇒ đổi slug mà không sửa chỗ này thì **HO âm thầm vào dataset fine-tuning**. | Nhiều owner + hazard dữ liệu | integ-core OQ-2 · **TD-0455** |
| **B-8** | **Archetype v2 `governance` không có trong 17 `skill_types` v3**: (a) seed thêm type, hay (b) duyệt mapping (phải vào **cả** `value_maps` **lẫn** `naming-map.json::enum_values`). ETL **fail-loud** dừng, không tự chọn. | Chuẩn dữ liệu | etl OQ#1 · integ-core OQ-3 |
| **B-9** | **`workers`/`skills` migrate vào tenant nào?** v2 `agents` **không có** cột tenant (đã verify). ETL đang `DEFAULT_TENANT='ho'`. Gán theo bộ phận cần nguồn v2 không có. | Quy thuộc dữ liệu | etl OQ#2 · integ-core OQ-4 |
| **B-10** | **Intent**: mở `intent.tau_route.<label>` theo nhãn (confusion matrix đã có)? `kb:<scope>` sai scope tính **miss** hay near-miss (nếu near-miss thì strict = **0,9030** ≥ ngưỡng)? Heldout có cần **agent khác** sinh lại? Có cần map tool→permission tường minh? | Ngưỡng chất lượng + định nghĩa đúng/sai | intent OQ-I1/I3/I4/I6 · OQ-5 |
| **B-11** | **`DEFAULT_GATE_TTL_SECONDS = 7 ngày`** (pin) là quyết định tự chọn — SDD chỉ nói "gate còn hạn", không nêu số. | Chính sách | pin · **TD-0455** |
| **B-12** | **Phê mọi Autonomous Decision của 9 slice** (AD-1…AD-12 skills, AD-* lifecycle/bff/intent/e2e) + **AD-E1** (e2e giữ dữ liệu probe trong cụm: 4 workflow · 1 skill · 3 run · 2 issue · 3 intent_event — `agentos_issues_per_100_runs` đang **tham chiếu chính các hàng đó**). Reviewer **không** phê thay. | §11 BMAD: B sở hữu WHAT/WHY | 9 handoff · integ-core OQ-7 |

## 9. CHƯA làm (nói rõ, không claim)

1. **Playwright UI E2E chưa chạy.** Wave 1 không có owner FE. Hai bản vá FE của pass này được chốt bằng **vitest + `tsc` + đo live qua ingress**, **không** bằng browser. Nếu B muốn phủ UI thì đây là khoảng trống so với §1 bước 7.
2. **Golden/eval KB chưa chạy** (không thuộc wave) — và runner còn trỏ tên v2 (**TD-0446**).
3. **Cụm đang trỏ `llm-sim`** ⇒ mọi E2E/golden *trong cụm* không phải model thật (**TD-0457**) — kết luận về chất lượng AI chưa đo được ở đây.
4. **Chưa deploy lại cụm sau 3 bản vá của pass này** (brief không yêu cầu; R-1/R-3 là code service ⇒ cần `deploy-fast.sh bff api worker` trước khi E2E lại; nhớ bẫy **TD-0454**: xác minh bằng **tuổi pod**).
5. **92 test đỏ sẵn trên baseline chưa phân loại theo owner** (**TD-0456**) — pass này chỉ chứng minh "không thêm net-new".
6. **`edge-gateway`** ngoài phạm vi.
