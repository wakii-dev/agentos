# v3-golden2-leave · Stage `review` — SENIOR REVIEW §8 (**DONE**)

> Plan (SoT): `docs/_handoff/v3-golden2-leave.md` · Đọc: plan + 5 handoff (`mcp`, `kb-seed`, `chat`, `cowork`, `integ`) + `git status`
> Repo verified (lệnh đầu tiên): `git remote get-url origin` → `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git` ✅ · nhánh `main` · HEAD vẫn **`35e4362`**
> **KHÔNG commit, KHÔNG push.** Không chạm `frt-aix-bo`, `kind-ho-agentops`, `kind-frt-data`, `docs/architecture/**`. Không dùng `git stash` (phân loại đỏ bằng `git worktree`).

---

## VERDICT: **SẴN SÀNG** — 0 P0–P1 còn mở

| Điều kiện §8.6 | Kết quả |
|---|---|
| Finding P0–P1 còn mở | **0** (tìm 2 P1 → **đã tự vá** + test đỏ-khi-gỡ) |
| Scope 100% ✅ | ✅ G-01…G-26b, không stub (xác nhận lại qua golden + lane FE) |
| Golden 2 sau bản vá | ✅ `bash scripts/golden2-leave.sh` → **50/50 PASS, exit 0** |
| Test | ✅ **582 passed** bề mặt hồi quy · **69 passed** 2 module đã vá · 10 đỏ **chứng minh có sẵn trên HEAD** |
| Cổng | ✅ `lint-guardrails` 0 BLOCK · `legacy_name_gate` exit 0 · `contracts-check` in sync · `secret-scan` **BLOCK=0 CLEAN** · size trong ngưỡng |
| Nợ | ✅ TD-0459 → **Done (có evidence)** · thêm **TD-0465 · TD-0466 · TD-0467** |
| Spec | ✅ §Tasks T-16/T-5/T-8 + §Requirements R-17 + §Reviewer Log `Pass 6 — 2026-10-16 · senior review §8` (append-only) |

**Chờ B.** Một mục cần B quyết trước khi mở rộng: **TD-0465** (tách nhiệm vụ người xin ≠ người duyệt — gắn OQ-6).

---

## 1. FINDINGS

| # | Sev | File:dòng | Mô tả | Action |
|---|---|---|---|---|
| **F-R1** | **P1** | `services/runtime/workflow.py:2440` + `specs/guard.py` | Đổi semantics guard (unevaluable ⇒ `raise`) **không có `workflow.patched` gate**, trong khi chính engine đó gate **mọi** thay đổi cùng loại (`shared-guard-evaluator-v1`, `fail-loud-missing-ref-v1`, `barrier-guard-failclosed-v1`, và `run-degraded-on-declared-skip-v1` của **cùng slice**) ⇒ §8.2(d). Hệ quả thật: run đang bay mà history ghi "skip" sẽ **raise giữa replay** ⇒ chết vì lý do không liên quan nghiệp vụ. | **ĐÃ VÁ** — đóng TD-0459 |
| **F-R2** | **P1** | `services/api/routes_chat_gateway.py:198` (trước vá) | Nhánh `decision="cancel"` gọi `consume_confirmation` **ngoài** `try` mà `ConfirmationError` **không có handler** ⇒ `plan_hash` cũ/đã tiêu/giả mạo khi bấm "Thôi" rơi vào `unexpected_exception_handler` = **500**, hợp đồng §2.1 nói **409/404**. | **ĐÃ VÁ** |
| **F-R3** | P3 | `specs/guard.py:228` (trước vá) | `__all__` thiếu `eval_guard_strict` + hằng patch ⇒ bề mặt công bố lệch thứ caller thật đang import. | **ĐÃ VÁ** |
| **F-R4** | P2 | `services/api/routes_approvals.py` (hợp đồng duyệt) | **Không có tách nhiệm vụ.** Duyệt route theo role; không chỗ nào so người quyết định với `runs.initiator`. `platform.admin` nằm trong **CẢ** `_RUNS_TRIGGER` **và** `_APPROVALS_DECIDE` ⇒ tự mở đơn rồi tự duyệt được. | **TD-0465** (cần B chốt OQ-6 — đổi hợp đồng duyệt, không tự ý vá) |
| **F-R5** | P3 | `routes_chat_gateway.py` `chat()` | `Idempotency-Key` **bắt buộc** khi confirm nhưng **không đọc giá trị** ở đâu; idempotent thật đến từ `plan_hash` + `run_id`. Client retry cùng key nhận 409 thay vì kết quả cũ. | **TD-0466** |
| **F-R6** | P3 | `services/api/_teams_contract.py:308` | Gốc cụ thể của **10/92** đỏ sẵn: truyền `source_store=` cho một double test không nhận tham số đó ⇒ `TypeError`. | **TD-0467** (thu hẹp TD-0456) |

### 1.1 F-R1 — vá thế nào mà không phình `workflow.py`

Lý do integ bỏ gate là thật: `workflow.py` **đúng ceiling ratchet 2547 LOC** (§6.2 cấm phình). Giải bằng **đúng khuôn mà slice này tự lập ra cho F-2** (`specs/run_terminal.py`): quyết định thuần ra module riêng, engine gọi một lệnh.

- `specs/guard.py` (+38 LOC, 266 ≤ 500): `GUARD_STRICT_PATCH` · `SHARED_GUARD_PATCH` · `select_guard(patched, *, shared, legacy, raise_with)` — nhận `workflow.patched` **tiêm vào** nên module vẫn **không import Temporal**.
- `workflow.py` **line-neutral**: import 2→2 dòng · khối chọn evaluator 3→3 dòng · `_eval_guard` 4→4 dòng (trở lại verdict **lenient** = đúng đường replay).
- Thứ tự hỏi gate: **gate mới trước** ⇒ history không có nó thì rơi về verdict mà chính history đã ghi.

```
wc -l services/runtime/workflow.py  →  2547   (= đúng ceiling, KHÔNG nới baseline)
```

| History của run | `select_guard` trả | Verdict khi guard không đánh giá được |
|---|---|---|
| có `guard-unevaluable-fails-loud-v1` (run mới) | strict closure | **raise** `GUARD_UNEVALUABLE` (non_retryable) |
| chỉ có `shared-guard-evaluator-v1` (đang bay) | `_eval_guard` | `False` — **y như trước**, replay không lệch |
| không gate nào (rất cũ) | `_legacy_eval_guard` | verdict legacy |

### 1.2 Hai bản vá đều có test ĐỎ-KHI-GỠ (đã chứng minh, không phải lời hứa)

```
# gỡ gate trong select_guard:
FAILED services/tests/test_guard_evaluator_parity.py::
       test_the_fail_loud_verdict_is_patch_gated_so_a_replay_cannot_diverge      → 1 failed

# đưa consume của nhánh cancel ra ngoài try (hành vi trước vá):
services.api.error_handlers | Canonical API error code=INTERNAL_ERROR status=500 route=/chat
FAILED services/tests/test_chat_gateway_routes.py::
       test_a_cancel_with_a_stale_plan_hash_is_a_409_not_a_500                   → 1 failed
```

Test thêm: `test_a_cancel_does_not_require_the_run_trigger_permission` — từ chối việc không phải khởi chạy việc, mà gate cũ chạy **trước** khi đọc quyết định nên người không có `runs.trigger` bị **403** lúc bấm "Thôi" và xác nhận treo tới hết TTL.

---

## 2. ĐÃ VERIFY SẠCH (chạy/đọc trực tiếp — §12, không suy từ handoff)

| Tiêu chí B yêu cầu | Bằng chứng |
|---|---|
| **Boundary `POST /chat` ↔ Cowork FE** (field-by-field) | Đọc **cả hai phía**: `routes_chat_gateway.ChatBody/ChatMessage` ⇄ `apps/cowork/src/api.ts::ChatRequest/ChatMessage` (4 kind, tên field khớp từng chữ); `chat_card_schema.py` ⇄ `cards.ts` 9 thẻ. `next_steps.turn_id` **optional cả 2 phía** (schema sinh: `props=['card','options','turn_id']`, `required=['card','options']`, `additionalProperties:false`; FE khai `turn_id?: string \| null` và bám `"turn_id" in card` generic). Thẻ lạ ⇒ `renderCard` trả `null`, vẫn render text. |
| **TOCTOU `plan_hash`** | **Một** câu `UPDATE … WHERE status='pending' AND expires_at > NOW() AND tenant_id=%s AND input_fields @> %s::jsonb RETURNING` ⇒ "còn hợp lệ?" và "lấy đi" không tách được; `_classify` chỉ chọn **thông báo lỗi** (read-only, sau khi đã từ chối); `rebuild_plan` **tính lại** hash từ `(kind,target,params)` nên sửa tay trong DB không chạy được việc khác. Live: hash sai ⇒ 409 + `runs` 34→34; replay ⇒ 409. |
| **RBAC `runs.trigger` qua chat** | `_prepare_confirm`: `peek` (không tiêu) → kiểm `runs.trigger` → **rồi mới** tiêu ⇒ 403 **không** làm mất xác nhận. Sau vá: cancel settle trước gate (từ chối ≠ khởi chạy). |
| **Guard in/out + giữ chữ tới verifier** | Giữ chữ là **bất biến cấu trúc**: `UiMessageStream` **không có API nào** phát delta thô (`text()` chỉ nhận chuỗi hoàn chỉnh); `run_turn` chỉ trả `text` khi verifier `answered` **và** `guard_answer` qua. Thẻ `held` nhận **copy nền tảng tất định** — đã đọc `kb_answer_frames.verify_failed_frame` → dùng `copy.REFUSAL_VERIFY_FAILED` ("discard the composed text"), **không** phải văn bản model chưa kiểm. Câu hỏi clarify là chuỗi cứng trong `intent/gateway.py:220,257`, không phải output model ⇒ không cần `check_output`. Fail-closed: exception từ lớp guard ⇒ block (end-user surface). |
| **Token Cowork trong keychain** | `grep localStorage\|sessionStorage apps/cowork/src` = **0** (2 hit duy nhất là test Playwright **đọc** để assert rỗng). `keychain.rs`: chỉ `refresh-token` vào `keyring::Entry`, access token `Session.access` **in-memory host**; `Secret` Debug in `<redacted N chars>`. |
| **CSP / `withGlobalTauri=false`** | `tauri.conf.json`: `withGlobalTauri: false` · `connect-src ipc: http://ipc.localhost` (WebView **không có** đường ra mạng) · `script-src 'self'` · `object-src 'none'` · `frame-ancestors 'none'` · capability **per-window** (cửa sổ `main` không giữ `allow-approvals-decide-native`). |
| **PKCE** | S256 thật (`BASE64URL(SHA256(verifier))` không đệm, có test vector độc lập), listener **một lần** trên `127.0.0.1:0` (không bao giờ `0.0.0.0`), `state` kiểm **trước** khi đọc `code` (`parse_callback`), config **từ chối** `http` ngoài loopback, không default bịa ⇒ issuer in-cluster cho `oidc_not_configured` fail-loud. |
| **Mock MCP không mở ra ngoài cluster** | Đo trên cụm sống: `kubectl get svc -n agentos` → `mcp-mock-inside`/`mcp-mock-ssc` = **ClusterIP, nodePort `<none>`**; `kubectl get ingress -A` → **không** có ingress nào cho mock. `runAsNonRoot` + `readOnlyRootFilesystem` + `drop: [ALL]` + `seccompProfile: RuntimeDefault` + `replicas:1` (có lý do: counter in-memory). |
| **SSRF qua `http_gateway`** | `mcp_client_hub._post_tool_call`: `HttpFetchPolicy(redirect="reject", allowed_hosts={host}, trusted_hosts={host})` + `follow_redirects=False` + cap 4 MB. Đã **đọc lại tầng dưới** để kiểm claim của docstring: `api_fetch._ip_is_blocked` chặn loopback/link-local(metadata `169.254.169.254`)/reserved/multicast/unspecified **kể cả khi `allow_private=True`**, kèm `ipv4_mapped`; DNS-pin (resolve 1 lần → nối tới IP, set `Host` + `sni_hostname`). Step khai **`server_key`, không phải URL** ⇒ `base_url` chỉ có thể là giá trị operator đã ghi vào `mcp_servers`. |
| **Approval đúng role** | `approvals.decide` = `("finance.approver","platform.admin")`. Token **sống** của người xin: `finance.lead` → `['finance.operator','finance.tax_lead']`, **không** có `finance.approver` ⇒ người xin **không** tự duyệt được trong Golden 2. Thiếu sót cấu trúc (không có check initiator≠approver) ⇒ **TD-0465**. |
| **Token người xin không rò** | `mcp_user_token`: vault **theo run**, TTL 24h, bind worker; `dispatch.start_run` **không** ghi token vào `inputs` (chỉ `chain`/`worker_id`) ⇒ không vào run row, không vào audit payload. |
| **Idempotency ghi** | `mcp_call`: UPSERT ledger **TRƯỚC** khi gọi; `succeeded` ⇒ reuse, **0** outbound. Live: SSC đúng **1** `ticket_create` + đúng **1** `Idempotency-Key`; bấm duyệt 2 lần vẫn 200 + SSC vẫn 1. |
| **no per-case (§3.2)** | `grep` tên use case trong production của lát = **0** (chỉ `*/packs/*.json` + fixture). 2 hằng `action:leave_request` **có sẵn trước slice** ⇒ TD-0464. |

---

## 3. TECH-FRESHNESS (§8.4 — verify ĐỘC LẬP, không tin con số trong spec)

Hỏi thẳng registry (`crates.io/api/v1`, `pypi.org/pypi`, `npm view`) ngày 2026-10-16:

| Dep mới | Đang ghim | `max_stable` thật | |
|---|---|---|---|
| `keyring` | 4.2.0 | **4.2.0** | ✅ |
| `reqwest` | 0.13.5 | **0.13.5** | ✅ |
| `tiny_http` | 0.12.0 | **0.12.0** | ✅ |
| `rand` | 0.10.3 | **0.10.3** | ✅ |
| `base64` | 0.23.1 | **0.23.1** | ✅ |
| `sha2` | 0.11.1 | **0.11.1** | ✅ |
| `mcp` (chỉ container mock) | `>=2.3,<3` | **2.3.0** | ✅ |
| `vitest` | 5.0.5 | **5.0.5** | ✅ |
| `@playwright/test` | 1.64.1 | **1.64.1** | ✅ |

Tất cả ghim **chính xác** (không dải `^`), 0 API deprecated trong code mới. `mcp` **không** vào `services/requirements.txt` là đúng (F-1 của agent `mcp`: kéo `starlette 1.8.0` ⇒ vỡ `fastapi 0.115.2`) — tiền lệ `tools/llm_sim/requirements.txt`.

---

## 4. SỐ THẬT SAU BẢN VÁ

```bash
# 1. deploy (code-only ⇒ đường nhanh, không --helm)
./scripts/deploy-fast.sh api worker                      # ✓ all done in 439s, 8/8 pod Running

# 2. cổng chất lượng — qua ingress, model thật
bash scripts/golden2-leave.sh                            # exit 0 · 50/50 PASS

# 3. test (PG :5434, -n 2)
pytest test_guard_evaluator_parity.py test_chat_gateway_routes.py        # 69 passed
pytest <21 file bề mặt hồi quy>                          # 582 passed · 10 failed (ĐỎ SẴN, §5)

# 4. FE lane (đi qua POST /chat đã sửa)
cd apps/cowork && npx vite build && npx playwright test   # 6 passed (5.5s)

# 5. cổng khác
bash scripts/lint-guardrails.sh                          # PASSED WITH WARNINGS (64 warning, 0 BLOCK)
.venv/bin/python scripts/legacy_name_gate.py             # exit 0
make contracts-check                                     # OK — contracts and generated clients are in sync
bash scripts/secret-scan.sh <~40 đường dẫn của lát>      # BLOCK=0 WARN=0 INFO=2 → CLEAN
wc -l workflow.py specs/guard.py routes_chat_gateway.py  # 2547 (=ceiling) · 266 ≤500 · 379 ≤400
```

Golden 2 trích nguyên văn (lần chốt **22:42:48**): `[b8] tampered plan_hash → HTTP 409` + `runs table unchanged (34 → 34)` · `[b9] mock Inside received exactly 1 call` · `[b13] pressing approve twice → HTTP 200` · `[b14] exactly 1 Idempotency-Key reached SSC` · `[b15] run finished: status=succeeded` + `SSC-123` · `[b17] pod logs: 0 PII match(es)` · `[b11] balance = 0 ⇒ run status = degraded` + `ZERO write calls to SSC` + `pending approvals = 0` + `mock fixture restored (active modes = 0)`.

> **Ghi chú hạ tầng (TD-0463, đã tái hiện):** lần chạy đầu sau deploy đỏ ở bước login — pod api log `psycopg.OperationalError: failed to resolve host 'postgres-postgresql…': Temporary failure in name resolution`. Đây là CNI của kind rớt DNS, **không** phải lỗi sản phẩm. Khắc phục thật (không mock): `rollout restart ds/kindnet` + `deploy/coredns` → healthz `{"status":"ok"}` ngay lần thử đầu, rồi golden xanh. **Không nới một assert nào.**

---

## 5. ĐỎ CÓ SẴN — chứng minh trên BASELINE (§10, KHÔNG `git stash`)

```bash
git worktree add --detach tmp/wt-head-review HEAD     # 35e4362
pytest services/tests/test_intake_fetch_columns.py services/tests/test_intake_builder.py -n 2
⇒ 10 failed, 86 passed            # Y HỆT 10 cái đỏ trên nhánh làm việc
git worktree remove --force tmp/wt-head-review        # đã dọn (git worktree list sạch)
```

⇒ Lát Golden 2 **và** bản vá review **không thêm net-new failure**. Tìm được **gốc cụ thể** (hơn là để trong rổ "92 đỏ" của TD-0456): `_teams_contract.py:308` truyền `source_store=` cho một double test không nhận tham số đó ⇒ `TypeError: _wire_contract.<locals>.<lambda>() got an unexpected keyword argument 'source_store'`. Ghi **TD-0467**.

---

## 6. FILE REVIEW ĐÃ SỬA (drift check §13.4 — sạch)

```
services/runtime/specs/guard.py            (+38)  GUARD_STRICT_PATCH · SHARED_GUARD_PATCH · select_guard · __all__
services/runtime/workflow.py               (±0)   import 2→2 · khối chọn evaluator 3→3 · _eval_guard 4→4  ⇒ VẪN 2547
services/api/routes_chat_gateway.py        (+3)   một lần tiêu + một bảng map cho cả 2 quyết định; cancel settle trước gate
services/tests/test_guard_evaluator_parity.py     +2 test (gate replay) · 1 test repoint sang đường thật (CHẶT hơn, không nới)
services/tests/test_chat_gateway_routes.py        +2 test (409 trên cancel · cancel không đòi runs.trigger)
docs/techdebt/TECHDEBT.md                         TD-0459 → Done(evidence) · +TD-0465 · +TD-0466 · +TD-0467
docs/specs/v3-digital-workforce.html              §Tasks T-16/T-5/T-8 · §Requirements R-17 · §Reviewer Log Pass 6 (append)
```

`git status` xác nhận **không** file nào ngoài danh sách này bị review chạm. Mọi dòng trace về một tiêu chí §8.2–§8.6.

---

## 7. LỆCH / CHƯA PHỦ — nói rõ, không che

1. **Review là TỰ SOI theo §8.6, không phải reviewer độc lập.** Môi trường này **không có tool spawn sub-agent** (danh sách tool đã kiểm: không có `task`/`agent`). §8.2 muốn một sub-agent reviewer riêng; đây là lệch **giống hệt** lệch stage `integ` đã ghi. Bù lại: mọi khẳng định trạng thái đều có output lệnh/đọc code kèm theo, và 2 bản vá đều **chứng minh đỏ-khi-gỡ** chứ không chỉ "xanh sau khi vá".
2. **Full suite backend không chạy tới 100%** (quá chậm cho một pass) ⇒ thay bằng bề mặt hồi quy có biên **592** test (582 pass + 10 đỏ sẵn đã phân loại worktree).
3. **`vitest` / `cargo test` / `tauri build` không chạy lại** — bản vá **không chạm** `apps/cowork`; chỉ chạy lại Playwright vì nó đi qua `POST /chat` đã sửa. Số của stage `integ` (45 vitest · 47+11 cargo · artifact macOS) vẫn là bằng chứng hợp lệ cho phần đó.
4. **TD-0460 vẫn mở**: executor dev (`specs/interpreter`) vẫn `eval_guard(default=False)` nên lệch verdict với engine Temporal cho run mới. Bản vá này chỉ gate phía Temporal; sửa phía dev cần một exception riêng của nó (không import Temporal) — ngoài scope review.
5. **Chưa đổi gì về hợp đồng duyệt** dù thấy F-R4: thêm check `initiator ≠ approver` đổi hành vi user-facing và gắn OQ-6 ⇒ theo §8.6 "cần quyết định thiết kế thì nêu, đừng tự áp".

---

## 8. CHO B — quyết 1 việc + cách tự kiểm lại

### 8.1 Cần B quyết (không chặn test tay)

| # | Việc | Phương án đang chạy | Hỏi B |
|---|---|---|---|
| **TD-0465** | Tách nhiệm vụ người xin ≠ người duyệt | Duyệt theo **role** (AD-7). `finance.lead` không có vai duyệt ⇒ Golden 2 sạch; nhưng `platform.admin` giữ cả 2 khoá nên tự duyệt được | Chốt **OQ-6**: giữ theo role (chấp nhận admin tự duyệt, có audit) **hay** thêm check `decided_by != runs.initiator` (fail-closed, cần cờ ngoại lệ cho vận hành)? |

### 8.2 B tự chạy lại (nguyên văn)

```bash
cd /Users/koi/Documents/workspaces/agentos

# cổng chất lượng — in PASS/FAIL từng bước, exit ≠ 0 nếu trượt
bash scripts/golden2-leave.sh

# 2 module đã vá
export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test
export AGENTOS_DB_URL="$AGENTOPS_TEST_PG_URL"
.venv/bin/python -m pytest services/tests/test_guard_evaluator_parity.py \
  services/tests/test_chat_gateway_routes.py -ra -q -n 2        # kỳ vọng 69 passed

# gate replay thật sự có tác dụng (bỏ `if patched(...)` trong specs/guard.py::select_guard ⇒ test này phải ĐỎ)
.venv/bin/python -m pytest services/tests/test_guard_evaluator_parity.py -q -k patch_gated

# lane FE qua ingress
cd apps/cowork && npx vite build && npx playwright test          # kỳ vọng 6 passed
```

Kịch bản **click từng bước** trong Cowork (tài khoản `finance.lead`/`demo` xin phép, `finance.approver`/`demo` duyệt, cách bật/tắt nhánh số dư 0) giữ nguyên ở **`docs/_handoff/v3-golden2-leave-integ-done.md` §8** — review không đổi gì trong đó, và đã kiểm lại hôm nay: `POST /api/auth/login` qua ingress trả token, healthz `{"status":"ok"}`.

> Nếu mọi ca làm bỗng `degraded`: fixture mock còn ở `__negative__` ⇒ `POST /__reset` (§8.6 handoff integ). Nếu log pod có `Temporary failure in name resolution` ⇒ `kubectl --context kind-agentos -n kube-system rollout restart ds/kindnet` (TD-0463).

**KHÔNG commit, KHÔNG push — HEAD vẫn `35e4362`. Chờ B xác nhận.**
