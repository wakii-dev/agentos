# kb-pre-server — Stage 4: senior review done

> Role: senior architect (rules §8.2–§8.5). Branch `feat/khoipd-kb-policy-chatbot`, working tree
> **UNCOMMITTED**. 2026-10-14. **Không commit, không push, không deploy, không sửa `TECHDEBT.md`.**
> Spec of this slice = `docs/_handoff/kb-pre-server.md` + the 5 `*-done.md` (A1, B, C, E, F).

## 0. VERDICT

**SẴN SÀNG (cho commit) — 0 finding P0–P1.** Scope của 5 handoff ✅ 100%; agent D (không có handoff)
**hoàn chỉnh và đã wired vào đường chạy thật** (chứng minh ở §4). Backend **2.678 passed**, FE **108
passed / 17 failed đỏ-sẵn**, `tsc` exit 0. Branch **không thêm một failure mới nào** — đã chứng minh
bằng chạy CÙNG lane trên worktree `HEAD` sạch (§6).

**Hai việc chặn trước khi commit, cần B quyết — KHÔNG phải lỗi code:**

1. Cây làm việc chứa **một lát việc thứ hai** (hosted FPT Cloud LLM) không trace được về
   `kb-pre-server` ⇒ phải **commit riêng**, không `git add .` (§7).
2. `member-doc/` chứa **một file .zip 67 KB chưa gitignore** ⇒ `git add .` sẽ commit binary đó (§7).

Patch tôi đã làm: **1** (P3, `__all__`). Không có finding nào cần đổi thiết kế.

---

## 1. Findings + severity + patch

| # | Sev | File:line | Finding | Hành động |
|---|-----|-----------|---------|-----------|
| F-1 | **P3** | `services/runtime/ai/llm_openai_compat.py:232` | `anthropic_tool_choice_to_openai` là helper **public mới** và được `llm_openai_compat_stream.py:44` import, nhưng không có trong `__all__` ⇒ surface khai báo lệch với surface thực dùng | **ĐÃ PATCH** — thêm vào `__all__`. Verify: `ruff` All checks passed · `__all__` chứa đủ 5 tên · `test_llm_openai_compat_tool_choice.py` **13 passed** · LOC 233/500 |
| F-2 | **P2** (ownership, không phải defect) | 12 path ở §7 | Thay đổi **không trace được** về deliverable nào của kb-pre-server: lát "hosted FPT Cloud LLM" (`llm_openai_compat*.py` + test, `values-local.yaml` NetworkPolicy 443, `.gitignore credential/`) + 6 doc/handoff của MR khác + 1 e2e spec `services/ui`. §13.4 bắt "revert hoặc hỏi B" | **KHÔNG patch, KHÔNG revert** (không phải quyền của reviewer, và lát LLM là việc thật, có test 13 passed). Báo B: commit RIÊNG. Lưu ý thứ tự: `.gitignore` là thứ DUY NHẤT đang giữ `credential/agentops-gemma26b-api.txt` khỏi git ⇒ nên vào cây trước/cùng mọi commit khác |
| F-3 | **P2** | `member-doc/datnm11-agentops-v2-cowork-architecture.zip` | Untracked, **`git check-ignore` → NOT IGNORED**. §9.5 cấm "bỏ qua binary" | Trước commit: `git add` theo danh sách tường minh (§7), hoặc B thêm `member-doc/` vào `.gitignore`. Tôi không sửa `.gitignore` (đã là file untraceable — F-2) |
| F-4 | **P2** (ledger candidate) | `services/api/routes_teams_chat.py:234` | Cùng **lớp defect TD-0347**: `{k: data.get(k) for k in _DONE_CONTRACT_FIELDS}` — producer bỏ key ⇒ `null` vào field FE khai non-null. Agent E đã fix đúng tầng cho surface KB (`done_payload`/`DONE_DEFAULTS`); surface teams-chat còn nguyên | Không fix (ngoài scope, §10 cấm sửa lệch scope). **Orchestrator ghi 1 dòng ledger**: `P2 · api · stage-4 review · teams-chat done frame vẫn chiếu bằng .get(k) trần ⇒ cùng lớp TD-0347; fix = một done_payload cho surface đó, test đọc type FE như test_kb_routes.py làm` |
| F-5 | **P3** (observation, không regression) | `services/api/sse_bus_redis.py:_publish_client` | Gateway `_connect()` ping **eager**; `redis.from_url()` cũ **lazy** ⇒ lần publish đầu mỗi pod (và 1 lần/30 s cooldown khi Redis chết) nay block vòng lặp async ở `cache.get_pubsub_client()` thay vì ở `client.publish()`. Cùng bậc độ lớn (`socket_connect_timeout` 1.0 s cả hai đường) ⇒ **không phải regression**; đường nóng sau đó là dict lookup (`_get_purpose_client` trả cache khi `purpose in _initialized and not _retry_due`) | Không patch. Ghi lại để không ai "phát hiện lại" |
| F-6 | **P3** | `services/ui-v2/src/pages/KbChat.test.tsx` 793/800 · `services/runtime/ai/eval/kb_release_check_steps.py` 500/500 · `services/runtime/ai/kb_answer_store.py` 499/500 · `services/api/routes_kb_chat.py` 383/400 | Trong budget §6.2 nhưng gần như hết headroom (steps.py đúng bằng budget — guardrail là `LOC ≤ budget` nên PASS, đã verify whole-repo không BLOCK file nào của slice) | Không patch. Agent E/C đã ghi; test FE thêm sau PHẢI sang file mới |

### Năm câu §8.2.5 (reviewer bắt buộc trả lời)

| Câu | Trả lời |
|---|---|
| (a) Vá triệu chứng / "case đặc biệt" cho một mẫu? | **KHÔNG.** Hai chỗ dễ thành per-case đều đi đúng tầng: TD-0329/0330 fix ở **quy tắc lexical** (`lexical_leg.SUPPORTED` dùng chung cho leg + probe, test `test_the_leg_and_the_probe_share_one_rule` chốt *cùng một object SQL* ở cả 2 statement) chứ không whitelist câu hỏi; TD-0347 fix ở **producer `done_payload`** — cửa chiếu DUY NHẤT của mọi frame `done` KB (verify: `grep` mọi producer frame done → chỉ `routes_kb_chat.py:135` và `:217`, cả hai qua `done_payload`) chứ không `?? []` ở từng chỗ đọc FE. TD-0345 fix ở **PgBouncer** (tầng nuốt tham số), không `SET LOCAL` rải mỗi transaction. |
| (b) File/dòng nào không trace được về spec? | **CÓ — 12 path**, xem F-2 + bảng §7. Toàn bộ nằm NGOÀI 5 handoff; không có drift *bên trong* lát kb-pre-server. |
| (c) Symbol/API/field nào chưa chắc tồn tại? | **Không.** Đã grep xác nhận từng cái: `kb_golden_probes.REAL_DIALOG_PROBE` (tồn tại `:168`, id `p_real_dialog_2026_10_12` = `probe_id` của fixture, `:235` map vào `PROBE_CONVERSATIONS`) · `AGENTOPS_REDIS_PUBSUB_URL` (= `validation_alias` thật của `kb_serving_settings.py:51 redis_pubsub_url`, **không** inert) · `_conn_kwargs()` có `decode_responses: True` (= hành vi client cũ của bus ⇒ listener `json.loads` không đổi) · `isFetchNextPageError`/`hasNextPage`/`fetchNextPage` (TanStack v5 — `tsc --noEmit` exit 0 là bằng chứng) · `track_extra_parameters` (pgbouncer ≥1.20.0, image ghim 1.24.1). |
| (d) Code mới theo khuôn + canonical path? | **Có.** `lexical_leg` tách theo khuôn `ENTITY_EXPANSION_ENABLED` (module constant + kill-switch + test đường OFF byte-identical) · `_kb_chat_contract` giữ nguyên lối "runtime import bên trong function" của `routes_kb_chat` · `message_page` dùng **lại** codec cursor `encode/decode_cursor` có sẵn, không mở codec thứ hai · SSE bus nay lấy **cả hai** client từ `services/runtime/cache.py` ⇒ **xóa** đường dial thứ hai (`resolve_url`, `_PUBLISH_RETRY_COOLDOWN_S` đã grep: không còn trong `services/**`) · FE sửa op/transcript qua typed `lib/kbApi.ts` + `useNavigate`, không raw `fetch`, không `window.location`. |
| (e) Nới test / skip / nuốt lỗi để xanh? | **KHÔNG.** Một assertion CŨ bị sửa (`test_kb_routes.py::test_chat_busy_frame_when_admission_rejects`: `citations is None` → `== []`) — dòng cũ đang **chốt đúng cái bug** TD-0347, và nó được thay bằng test mạnh HƠN (`test_busy_frame_fills_every_field_the_fe_type_declares_non_null` **parse `KbDone` từ `kbTypes.ts`**, assert `set(fe_fields) == DONE_FIELDS` ⇒ hai phía không lệch âm thầm được). `_run_leg` **không** try/except ⇒ lỗi SQL của probe fail-loud, không degrade im lặng. Hai guard SoT được allowlist (`test_sot_guard.py`, `test_config_sot_p5_clean.py`) có **lý do ghi trong comment** + cùng lớp với `sdk/`, `benchmark_harness.py` đã có; `kb_release_check.py` **không có** `os.getenv`/`os.environ.get` (đã grep 14 file py của slice: CLEAN) — nó nhận `os.environ` **truyền vào** một hàm thuần `resolve_password(base_url, cli, env)`. |

---

## 2. Bảng boundary (§8.5 — đọc CẢ HAI phía, field-by-field)

| Hợp đồng | Phía A (producer) | Phía B (consumer) | Khớp? |
|---|---|---|---|
| SSE `done` frame | `routes_kb_chat:135/:217` → `_kb_chat_contract.done_payload` → `DONE_FIELDS` (13) + `DONE_DEFAULTS` | `ui-v2/src/lib/kbTypes.ts::KbDone` (13 field) | **✅ khớp, có test máy kiểm**: `set(_ts_interface_fields("KbDone")) == DONE_FIELDS`; 0 field FE-non-null nhận `null` |
| busy frame (admission) | `admission.busy_event` điền 4 key (`reply/verdict/tier/turn_id`) | cùng `done_payload` chiếu zero-value | **✅** `citations/scope_options/clarify_options == []`, `contact == ""`, `conversation_id/message_id` = `null` **và FE khai nullable** (`conversation_id: string \| null` — đổi type có chủ ý, hook đọc đúng chỗ đó: `!done.conversation_id` ⇒ giữ lượt tạm) |
| `GET /kb/conversations/{id}` | `conversation_detail(...)` → `{id,title,status,scope,created_at,updated_at,messages,older_cursor,has_older}` | `KbConversationDetail` (+2 key mới, 0 key rename/bỏ) | **✅** envelope additive; `messages` luôn oldest-first **trong** trang ở cả 2 phía |
| cursor transcript | `kb_conversation_page.message_page` → `older_cursor` = `encode_cursor(rows[0].created_at, rows[0].id)` **sau** reverse ⇒ hàng CŨ NHẤT của trang; `has_older` tính **trước** truncate (`len(rows) > page`) | `useInfiniteQuery.getNextPageParam = last.older_cursor ?? undefined`; nút gate `hasNextPage` | **✅** keyset `(created_at,id) < (cursor)` **strict** ⇒ không trùng, không hở. `older_cursor` non-null ⇔ `has_older` true ⇒ 2 gate FE/BE không thể lệch |
| `?offset=/?page=/?per_page=` | `forbid_offset_params(request)` trên **CẢ HAI** read, chạy **sau** `Depends(require_permission)` | client bất kỳ | **✅** 400 `OFFSET_PAGINATION_UNSUPPORTED` (trước: 200 + page 1 âm thầm). Auth vẫn deny-by-default ⇒ không lộ thông tin cho caller chưa xác thực |
| forged cursor | `cursor_errors()` (một chỗ dịch `InvalidCursor` → 400) | cả 2 endpoint | **✅** cùng envelope `INVALID_CURSOR`, không fallback page 1 |
| `kb_answer_store` ↔ `kb_conversation_page` | `list_messages`/`list_message_page` = cửa; SQL `kb_message` còn MỘT chỗ (`_MESSAGE_COLUMNS`) | `routes_kb_chat` chỉ import `kb_answer_store` | **✅** `_clamp` ceiling 500 vẫn là contract của `kb_answer_store`; `message_page` chỉ guard `max(1, limit)` |
| `sse_bus_redis` ↔ consumer | `client.publish(channel_for(tenant,topic), json)` trên client **gateway** (`decode_responses=True`) | `_listen_loop` → `psubscribe("sse:v1:*")` → `_handle_remote(json.loads)` | **✅** channel R-17 không đổi; `decode_responses` **giống** client cũ của bus ⇒ `json.loads` nhận `str` như trước, không đổi kiểu |
| `session_options()` ↔ PgBouncer ConfigMap | `db_pool.session_options()` emit 2 GUC trong libpq `options` | `track_extra_parameters = idle_in_transaction_session_timeout,statement_timeout` | **✅** test `test_pgbouncer_session_timeouts.py` assert **đẳng thức hai chiều** (thiếu ⇒ timeout vô hiệu âm thầm; dư ⇒ pooler SET thứ app không điều khiển) |
| `hybrid` ↔ `kb_answer` (lexical support) | `_fuse` gán `fts_rank = support_rank(top_k) = top_k+1` cho hàng probe | `kb_answer.py:316 supported = [h for h in hits if h.get("fts_rank") is not None]` | **✅** consumer chỉ test `is not None`; đã grep **toàn repo**: không consumer nào so `fts_rank` bằng số ⇒ `top_k+1` an toàn. `search_tool.OUTPUT_SCHEMA` đã tả đúng giá trị mới (`type: [integer,null]`, không constraint max) |
| `tool_choice` anthropic ↔ openai_compat | `gateway.py:164` / `operations/extract.py:156` build `{"type":"tool","name":X}` | `anthropic_tool_choice_to_openai` trên **CẢ** blocking (`llm_openai_compat.py:194`) **lẫn** stream (`_stream.py:82`) | **✅** cả 2 đường được dịch; shape lạ → `ValueError` fail-loud (không lên wire). *Lưu ý: lát này thuộc F-2, không phải kb-pre-server* |
| overlay helm ↔ app | `values-<env>.yaml` `env.*` → `configmap.yaml` range → Deployment `envFrom` | `kb_serving_settings.redis_pubsub_url` (alias `AGENTOPS_REDIS_PUBSUB_URL`), `sse_bus_mode` | **✅ verify bằng `helm template`** (không chỉ đọc file) — xem §5 |

---

## 3. Bảng scope theo từng deliverable của 5 handoff

| Agent | Deliverable | Trạng thái | Bằng chứng tôi tự chạy |
|---|---|---|---|
| **A1** | `heldout.json` +38 input row, append-only | **✅** | JSON load OK · `input` **148** (block 74 / allow 74), `output` **31** · shape `len==3`/`len==4` all True · `git diff` **0 dòng xóa** ⇒ row cũ byte-identical · **0 trùng trong `input`**, **0 trùng chéo input↔output** (3 trùng tôi đo được nằm **trong `output`** — pre-existing, **cố ý**: cùng câu hỏi, một answer tốt / một answer xấu) · 0 row có shape PII (`@`, VN-phone, digit-run ≥9) |
| **A1** | `test_guard_golden_runner.py` count 110→148 | **✅** | `6 test file mới + 4 file sửa` lane: `test_guard_golden_runner.py` nằm trong **173 passed** |
| **A1** | R-7 trên bộ mở rộng | **❌ cố ý hoãn** | Cần endpoint thật ⇒ Stage 3 (`A2 bakeoff`). Handoff nói rõ. KHÔNG tính là gap của stage 1 |
| **B** | 5 overlay: gỡ banner, pin có-lý-do, hpa 2/10 pre-stage, SSE mode, REDIS_URL | **✅** | `helm template` 5/5 → `replicas: 1`, **HPA=0 object**; flip `--set hpa.enabled=true` → `minReplicas: 2 / maxReplicas: 10`; banner cũ **gone** khỏi 5 overlay (còn ở 4 region file = F-1 của agent B, đúng ngoài scope); ConfigMap render thật `AGENTOPS_SSE_BUS_MODE: "auto"` + `REDIS_URL`/`AGENTOPS_REDIS_PUBSUB_URL` = endpoint overlay tự khai (`rediss://` cho aws/gcp) |
| **B** | Deviation 1–3 (không flip HPA, mode `auto` không `memory`, thêm REDIS_URL) | **✅ đồng ý cả 3** | Deviation 2 là chỗ dễ sai nhất và agent B đúng: `sse_bus_redis.start()` với `mode=="memory"` **return False, không chạy listener** ⇒ `memory` trên api sẽ mất mọi event worker→api **ngay ở 1 replica** (worker PUBLISH, api LISTEN). `redis` thì CrashLoop vì không có Redis. `auto` là giá trị duy nhất đúng |
| **C** | `kb_release_check.py` + `_steps.py` + fixture + test + runbook 9.5/10.5 | **✅** | `test_kb_release_check.py` **44 passed** (trong 107) · LOC 242/500, 500/500, 578/800 — whole-repo guardrail **không** BLOCK file nào của C · `REAL_DIALOG_PROBE` tồn tại + `probe_id` khớp · 5 bước có `choices` ⇒ `--skip` gõ sai exit 2 |
| **C** | Mật khẩu không lọt log/argv/evidence | **✅ đã audit cả 3 đường** | `build_summary` **whitelist field tường minh**, không có `password` · `render_markdown` chỉ đọc từ dict đó · `_run_lane` truyền `--password` vào `runner.main([...])` **in-process** (list Python, không spawn process ⇒ `ps` không thấy) · `kb_golden_run.run.json` = `summary.update({golden_file, base_url, limit, sample_seed, concurrency, usd_per_turn, cost_source})` + `execute()` return `{completed, turns_charged, estimated_cost_usd, stopped_on_budget, elapsed_s}` ⇒ **không có password** · `step_auth` chỉ in `exc.response.text[:160]` của Keycloak (không echo body gửi lên) |
| **C** | `tier_in` 2 giá trị | **❌ cố ý hoãn** | Stage 3 `C-run` siết về 1 (sửa 1 dòng data). Fixture đã có drift-guard `question` ⇒ probe đổi lượt 9 thì FAIL, không âm thầm đo lượt khác |
| **D** (không handoff) | `lexical_leg.py` mới + `hybrid.py` + `search_tool.py` + test | **✅ — xem §4** | `test_kb_lexical_support.py` **nằm trong 107 passed**, gồm 2 ca PG thật đỏ-khi-gỡ |
| **E** | TD-0343 transcript mới-nhất + "Xem tin cũ hơn" | **✅** | `test_kb_transcript_paging.py` **12 test** (trong 107) + `KbChat.test.tsx` trong **108 passed** FE; `tsc` exit 0; `eslint --quiet` 7 file exit 0 |
| **E** | TD-0346 `?offset=` fail-loud (cả 2 read) | **✅** | `test_kb_conversation_paging.py` +3 (trong 173 passed) |
| **E** | TD-0346 rename `conversations`→`items` | **❌ cố ý hoãn** | Breaking ⇒ cần ADR. Đã có test chốt key hiện tại (`set(body) == {conversations,next_cursor,has_more}`) nên không drift âm thầm. Đúng xử lý |
| **E** | TD-0347 frame busy khớp kiểu FE | **✅** | Xem bảng boundary dòng 1–2 |
| **F** | TD-0344 SSE bus → một factory | **✅** | `test_sse_bus_factory.py` 8 + `test_cache.py::TestAsyncPubSubBuilder` 6 (trong 107/173) · `resolve_url`/`_PUBLISH_RETRY_COOLDOWN_S` **đã grep: không còn trong `services/**`** · `stop()` không đóng singleton gateway (đúng) |
| **F** | TD-0345 PgBouncer track GUC | **✅** | `test_pgbouncer_session_timeouts.py` **6 passed** (trong 107); giá trị timeout **không đổi**, `db_pool.py`/`db_scaling.py` không bị chạm (`git status` xác nhận) |
| **F** | TD-0348 pin `redis==8.1.0` | **✅** | `services/requirements.txt` pin chặt + comment nêu lý do blocking-read 8.x; `.venv` có 8.1.0 ⇒ test chạy trên client thật |

**Kết luận về agent D:** **KHÔNG dở dang.** Chi tiết §4.

---

## 4. Agent D (retrieval TD-0329/TD-0330) — xác minh riêng vì không có handoff

**Wired vào đường chạy THẬT, không phải code chết.** Tôi trace cả chuỗi bằng `grep`/đọc file:

```
kb_answer.py  →  stages.retrieve()                        (kb_answer_stages.py)
              →  search_tool.knowledge_search()           ← R-11: một tool cho chatbot + MCP
              →  KnowledgeRetriever.search()              (retrieve.py:134,141)
              →  hybrid.hybrid_search() → _run_search()
                   ├─ leg vector   (_VECTOR_SQL)
                   ├─ leg lexical  (_FTS_SQL = lexical_leg.leg_sql(...))
                   ├─ PROBE        (_SUPPORT_SQL = lexical_leg.probe_sql(...))   ← MỚI
                   └─ _fuse(..., support_rank=top_k+1)
              →  kb_answer.py:316  supported = [h for h in hits if h["fts_rank"] is not None]
```

Plan có ghi agent D sẽ sửa `ai/kb_answer_stages.py (retrieve)`; **file đó KHÔNG cần sửa** và không bị
sửa — probe nằm trong `hybrid._run_search` nên chảy qua `stages.retrieve` tự động, và consumer
(`kb_answer.py:316`) vốn đã đọc `fts_rank is not None`. Đây là **đúng tầng** (§0 invariant 3: fix ở
generic tier của component Context/Validation), không phải thiếu việc.

**Thiết kế đúng chỗ dễ sai nhất — mỗi invariant có test chốt:**

| Invariant | Cơ chế | Test |
|---|---|---|
| Probe KHÔNG mở rộng pool ứng viên | `ids_to_probe` chỉ trả id **vector leg đã nominate** và lexical leg **chưa** rank; `_fuse` bỏ qua row có `hit is None` | `test_it_only_asks_about_candidates_a_leg_nominated`, `test_a_support_row_cannot_add_a_candidate` |
| Probe KHÔNG xé rào ACL | `probe_sql(select_cols, filters)` **build TỪ** `_FILTERS` dùng chung (không viết lại cạnh nó) | `test_the_probe_statement_keeps_every_acl_filter` (assert 6 predicate), + 2 ca PG thật: chunk không có audience row và chunk của tenant khác ⇒ `rows == []` |
| Probe KHÔNG đổi thứ tự hit thật của leg | mọi row probe nhận **CÙNG** rank `top_k+1`; `if hit["fts_rank"] is not None: continue` | `test_a_genuine_leg_rank_is_never_overwritten`, `test_every_support_row_gets_the_same_rank_and_addend`, và ca PG `test_the_probe_does_not_reorder_the_legs_own_hits` (so `(fts_rank, fts_score)` + thứ tự ON vs OFF) |
| Probe yếu hơn hit thật | `1/(60+top_k) > 1/(60+top_k+1)` | `test_a_probed_row_is_strictly_weaker_than_the_legs_last_real_hit` (top_k ∈ 1/5/20/100) |
| Đường OFF = retrieval trước khi có probe | `PROBE_ENABLED = False` ⇒ `ids_to_probe` trả `[]`; `support_rank=None` ⇒ nhánh chết | `test_the_kill_switch_restores_the_pre_probe_path`, `test_no_support_rows_is_the_old_fusion` (chốt số RRF), `test_support_rank_none_disables_the_branch` |
| MỘT chủ cho quy tắc lexical | `lexical_leg.SUPPORTED` là **cùng một fragment** trong `_FTS_SQL` và `_SUPPORT_SQL` | `test_the_leg_and_the_probe_share_one_rule` |
| Đỏ-khi-gỡ (§13.3.4) | | `test_without_the_probe_the_same_passage_is_thrown_away` (TD-0330) và `test_the_answer_survives_the_lexical_support_filter` (TD-0329) — **chạy trên Postgres thật** (`pg_conn`), pin query vector về embedding của chính chunk đích |
| Fail-loud | `_run_leg` **không** try/except ⇒ lỗi SQL probe raise, không degrade im lặng | (đọc code) |
| Observability §6.7 | `measure_retrieval(path="hybrid_lexical_support")` + docstring `metrics.py` đã liệt kê path mới | (đọc code) |

**Hai thay đổi, hai gốc khác nhau — và agent D phân biệt đúng:**
- **TD-0329** = *quy tắc sai mẫu số*: `"đâu"` thiếu trong lớp từ-hỏi (`mấy/bao/nhiêu/nào/gì/sao` đã có)
  ⇒ bar bị thổi lên. Sửa = thêm vào **lớp**, và test `test_every_interrogative_in_the_class_is_dropped`
  kiểm **cả lớp** chứ không chỉ `"đâu"` ⇒ không phải vá một mẫu.
- **TD-0330** = *lẫn lộn FILTER với POOL-CUT*: `LIMIT top_k` biến thành "phán quyết có lexical support".
  Sửa = tách probe. Đúng là root-cause theo tầng (§13.3.3).

**Rủi ro còn lại (không phải finding, cần Stage 3 đo):** probe thêm **1 câu SQL mỗi lần search**
(bounded bởi `len(ids) ≤ top_k`, không `LIMIT` nhưng `c.id = ANY(...)`). Chưa có số latency thật ⇒
Stage 3 `D-measure` nên dán `hybrid_lexical_support` p95 cạnh `hybrid_fts`.

---

## 5. Test + verify — output thật

### Backend, lane đề bài (sau patch F-1)

```
AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@127.0.0.1:5433/agentops \
  .venv/bin/python -m pytest services/tests -q -ra -p no:randomly \
  -k "kb or knowledge or lexical or llm or guard or admission or sse or cache or pgbouncer"

FAILED services/tests/test_llm_concurrency.py::test_stream_rejects_when_pool_full_before_first_event
FAILED services/tests/test_worker_memory_activation.py::TestResolve::test_passes_dsn_from_store_to_connect
2 failed, 2678 passed, 2 skipped in 420.17s (0:07:00)
```

### Cùng lane, trên worktree `HEAD` SẠCH (bằng chứng không-regression, §10)

```
git worktree add --detach /tmp/wt-review-s4 HEAD
cd /tmp/wt-review-s4 && … pytest services/tests -q -ra -p no:randomly -k "<cùng -k>"

FAILED services/tests/test_llm_concurrency.py::test_stream_rejects_when_pool_full_before_first_event
FAILED services/tests/test_worker_memory_activation.py::TestResolve::test_passes_dsn_from_store_to_connect
2 failed, 2560 passed, 2 skipped in 482.61s (0:08:02)
```

⇒ **ĐÚNG 2 test đó đỏ sẵn ở HEAD**; branch **+118 test passed, 0 net-new failure**.
`test_llm_concurrency` còn pass **3/3 lần chạy riêng** trên branch và 1/1 trên baseline ⇒ là
**timing flake dưới tải lane**, không phải TD. `test_worker_memory_activation` = **TD-0256** (đỏ cả khi
chạy riêng trên baseline: `1 failed, 1 passed`).

### Các file test của slice, chạy riêng

```
pytest test_kb_lexical_support test_kb_release_check test_kb_transcript_paging \
       test_sse_bus_factory test_pgbouncer_session_timeouts test_llm_openai_compat_tool_choice
→ 107 passed in 23.58s                                   (6 file MỚI)

pytest test_cache test_kb_routes test_kb_conversation_paging \
       test_sot_guard test_config_sot_p5_clean test_guard_golden_runner
→ 173 passed in 30.53s                                   (6 file SỬA)
```

### Frontend `services/ui-v2`

```
npx vitest run --reporter=dot
 Test Files  5 failed | 13 passed (18)
      Tests  17 failed | 108 passed (125)

npx tsc --noEmit
→ exit 0 (OK)

npx eslint --quiet (7 file FE đã đổi) → exit 0
```

17 đỏ = **đỏ sẵn**, tôi tự chứng minh lại trên worktree `HEAD` sạch (symlink `node_modules`):

```
cd /tmp/wt-review-s4/services/ui-v2 && npx vitest run --reporter=dot \
  src/lib/sse.test.ts src/lib/uploadRunFile.test.ts src/pages/WorkflowRun.upload.test.tsx \
  src/components/wizard/Step5Activated.flow.test.tsx src/pages/TeamCreate.routing.test.tsx
 Test Files  5 failed (5)
      Tests  17 failed | 5 passed (22)
```

Đúng 5 file / 17 ca; không file nào trong số đó bị branch sửa (`git status` xác nhận). Nguyên nhân là
môi trường jsdom (`localStorage`, `AbortSignal`/undici), không phải logic.

### Code health §6 + bảo mật §9

```
bash scripts/lint-guardrails.sh          (whole-repo)
BLOCKED: services/runtime/ai/spec_workflow.py (1103 LOC > legacy ceiling 1098; budget 500)
BLOCKED: services/runtime/ai/intake_from_columns.py (514 LOC > 500 budget; no legacy baseline)
FAILED: 2 error(s), 64 warning(s)
```
⇒ **2 BLOCK này ở file KHÔNG ai sửa trong session** (không có trong `git status`) — khớp báo cáo của
agent C/E/F, **không** file nào của slice bị BLOCK.

```
bash scripts/secret-scan.sh <34 file đã đổi/mới>
BLOCK=0  WARN=0  INFO=12
CLEAN
```
12 INFO = DSN placeholder trong test/handoff (dạng `postgresql` + `u:p` làm user:pass giả, và cặp
dev-cred `agentops`/`agentops` trên `127.0.0.1`) — whitelisted path, không phải secret thật.

```
grep -nE 'os\.environ\.get|os\.getenv' <14 file py của slice>   → CLEAN (0 hit)
grep -nE 'except Exception.*:$' (không guardrail-ignore)        → CLEAN (0 hit)
.venv/bin/python -m ruff check <20 file py>                     → All checks passed!
```

**LOC budget §6.2 — mọi file trong budget** (baseline TSV không có entry nào cho các file này ⇒ phải
`≤ budget` ngay, và đều đạt):

```
_kb_chat_contract.py 158/500 · routes_kb_chat.py 383/400 · admission.py 457/500
sse_bus_redis.py 376/500 · kb_answer_store.py 499/500 · kb_conversation_page.py 198/500
cache.py 432/500 · hybrid.py 443/500 · lexical_leg.py 240/500
kb_release_check.py 242/500 · kb_release_check_steps.py 500/500 · llm_openai_compat.py 233/500
test_kb_lexical_support 377/800 · test_kb_release_check 578/800 · test_kb_transcript_paging 225/800
test_sse_bus_factory 268/800 · test_pgbouncer_session_timeouts 133/800 · test_cache 587/800
test_kb_routes 683/800 · test_llm_openai_compat_tool_choice 95/800
KbChat.tsx 208/300 · useKbChat.ts 295/500 · useTranscriptScroll.ts 49/500
kbApi.ts 170/500 · kbTypes.ts 279/500 · KbChat.test.tsx 793/800
```

### Frontend §3.7

| Rule | Kết quả |
|---|---|
| Semantic token, không raw palette | **CLEAN** — `grep -nE '(bg\|text\|border\|ring\|from\|to\|via)-(red\|green\|blue\|gray\|…)-[0-9]{2,3}'` trên 5 file FE đã đổi → 0 hit |
| Không raw `fetch()` / `window.location` | **CLEAN** — 0 hit; data qua `lib/kbApi.ts` + TanStack Query, nav qua `useNavigate` |
| a11y | Vùng cuộn có `aria-live="polite"`, `aria-busy={streaming}`, `aria-label="Nội dung hội thoại"`; 2 nút có `aria-label` ("Xem tin cũ hơn" / "Thử tải lại tin cũ hơn"), `disabled` khi đang nạp, `Spinner label=…`; dùng `Button` dùng chung ⇒ có `focus-visible` |
| i18n en==vi | **N/A** — `ui-v2` chưa có cây i18n (`src/i18n*`/`src/locales*` không tồn tại), nhãn tiếng Việt inline theo đúng pattern hiện có của `ui-v2` |
| `.tsx` > 300 LOC | Không file nào (KbChat.tsx 208/300) |
| Lỗi trang-cũ không xoá phần đã đọc | `detail.isError && !detail.isFetchNextPageError` cho lỗi toàn khung; lỗi `fetchNextPage` hiện cạnh nút + "Thử lại" |

### §13 — định danh trên URL/path

Mọi path/slug/tên file mới là **English ASCII**: `lexical_leg.py`, `_kb_chat_contract.py`,
`kb_release_check{,_steps}.py`, `useTranscriptScroll.ts`, `fixtures/kb_release_check/dialog.json`,
`kb-pre-server-*-done.md`; query param `before` / route `/kb-chat/:id` — **không** có path tiếng Việt
không dấu. Nhãn hiển thị vẫn tiếng Việt. ✅

---

## 6. Hai test đỏ — phân loại (§10)

| Test | Phân loại | Bằng chứng |
|---|---|---|
| `test_worker_memory_activation::TestResolve::test_passes_dsn_from_store_to_connect` | **Đỏ sẵn — TD-0256** | Worktree `HEAD` sạch, chạy riêng: `1 failed, 1 passed`. Cũng đỏ trong lane baseline |
| `test_llm_concurrency::test_stream_rejects_when_pool_full_before_first_event` | **Flake theo tải, KHÔNG phải TD** | Pass **3/3** chạy riêng trên branch; pass 1/1 chạy riêng trên baseline; **FAIL trên lane baseline** (= HEAD sạch) ⇒ do tải lane, không do branch |

⇒ Verdict §10: **branch không thêm net-new failure**. Tôi không sửa cả hai (ngoài scope).
**Ledger candidate cho orchestrator** (tôi không được sửa `TECHDEBT.md`): 1 dòng `P3 · test` —
`test_llm_concurrency::test_stream_rejects_when_pool_full_before_first_event` flake khi chạy trong lane
lớn (pass 3/3 riêng, fail trong lane cả trên `ci` HEAD sạch) ⇒ xem lại timing/semaphore của test.

---

## 7. Drift — thay đổi KHÔNG trace được về kb-pre-server (F-2, F-3)

§13.4 yêu cầu mọi file trong `git diff` trace được về một T-x/R-x. 12 path dưới đây **không**.
Tôi **không revert** (không phải quyền reviewer; và lát LLM là việc thật có test xanh) — **B quyết**.

| Path | Thuộc về | Ghi chú |
|---|---|---|
| `services/runtime/ai/llm_openai_compat.py` | lát "hosted FPT Cloud LLM" | `_wire_schema` (strip 4 keyword xgrammar không compile) + `anthropic_tool_choice_to_openai` |
| `services/runtime/ai/llm_openai_compat_stream.py` | ″ | dịch `tool_choice` trên đường stream |
| `services/tests/test_llm_openai_compat_tool_choice.py` | ″ | **13 passed**; có ca "caller untouched" + "property tên như keyword vẫn sống" |
| `infra/helm/agentops-api/values-local.yaml` | ″ | NetworkPolicy egress 443 ra public, **except** 4 dải private + loopback — đúng shape rule worker chart |
| `.gitignore` (+3) | ″ | `credential/` — **đang là thứ DUY NHẤT** giữ `credential/agentops-gemma26b-api.txt` khỏi git. Đã verify `git check-ignore` khớp `.gitignore:176` và `git status credential/` **rỗng** |
| `member-doc/` (1 file `.zip` 67 KB) | ? | **CHƯA gitignore** (F-3) |
| `services/ui/e2e/usecases/resolve-flow.run.spec.ts` | việc intake/wizard khác | 83 LOC, e2e `services/ui` |
| `docs/_handoff/mr394-…-autonomous-execution.md`, `mr400-403-review-done.md`, `mr405-mr406-review-followup.md` | MR khác | doc |
| `docs/devops-deployment/admin-recording-rbac-testrun-handoff.md` | việc khác | doc |
| `docs/specs/mr394-ci-architecture-stabilization.html` | MR394 | spec |

**Đề nghị khi commit (không `git add .`, không `git add -A`):**

```bash
# 1) lát kb-pre-server (34 path) — add tường minh
git add .gitignore      # NẾU B chấp nhận: nên vào trước/cùng mọi commit để khoá credential/
git add docs/devops-deployment/kb-selfhost-deploy-runbook.md docs/techdebt/TECHDEBT.md \
        infra/helm/values-{on-prem,fpt-cloud,fpt-ai-factory,hyperscaler-aws,hyperscaler-gcp}.yaml \
        infra/k8s/local/pgbouncer.yaml services/requirements.txt \
        services/api/{admission.py,routes_kb_chat.py,sse_bus_redis.py,_kb_chat_contract.py} \
        services/runtime/ai/{kb_answer_store.py,kb_conversation_page.py} \
        services/runtime/ai/eval/kb_release_check{,_steps}.py \
        services/runtime/cache.py \
        services/runtime/knowledge/{hybrid.py,lexical_leg.py,metrics.py,search_tool.py} \
        services/tests/fixtures/guard_golden/heldout.json \
        services/tests/fixtures/kb_release_check/ \
        services/tests/test_{cache,config_sot_p5_clean,guard_golden_runner,kb_conversation_paging,kb_lexical_support,kb_release_check,kb_routes,kb_transcript_paging,pgbouncer_session_timeouts,sot_guard,sse_bus_factory}.py \
        services/ui-v2/src/components/kb/{useKbChat.ts,useTranscriptScroll.ts} \
        services/ui-v2/src/lib/{kbApi.ts,kbApi.test.ts,kbTypes.ts} \
        services/ui-v2/src/pages/{KbChat.tsx,KbChat.test.tsx} \
        docs/_handoff/kb-pre-server*.md
# 2) KHÔNG add: services/runtime/ai/llm_openai_compat*.py, test_llm_openai_compat_tool_choice.py,
#    infra/helm/agentops-api/values-local.yaml  → commit RIÊNG (lát hosted LLM)
# 3) KHÔNG add: member-doc/, services/ui/e2e/usecases/resolve-flow.run.spec.ts, 5 doc/spec của MR khác
```

> ⚠️ `git add .gitignore` không thể bỏ: nếu commit lát kb-pre-server mà `.gitignore` chưa có
> `credential/`, một `git add -A` về sau sẽ kéo file API key vào index. Tôi đã verify hôm nay nó
> **đang** được loại trừ đúng; đừng để trạng thái đó chỉ tồn tại trong cây làm việc.

---

## 8. Việc còn lại (không chặn commit)

1. **Deploy rồi E2E** — `./scripts/deploy-fast.sh api worker ui-v2`, rồi:
   `curl -sk "https://agentops.test/api/kb/conversations/<id>?limit=2"` (xem `older_cursor`/`has_older`)
   · `…&before=<cursor>` (nối đúng, không trùng) · `…&before=zzz` → 400 `INVALID_CURSOR`
   · `…?offset=50` → 400 `OFFSET_PAGINATION_UNSUPPORTED` · `npm run e2e:kb` cho nút "Xem tin cũ hơn".
2. **Stage 3 tuần tự trên ollama**: `A2` guard bake-off R-7 trên heldout **148** · `C-run`
   `kb_release_check` + siết `tier_in` về 1 giá trị · `D-measure` dán p95
   `hybrid_lexical_support` cạnh `hybrid_fts` + đo lại 7 cách hỏi của TD-0330 · `E-e2e` như trên.
3. **TD-0344 chỉ kết luận được sau deploy** với ≥2 replica api + xem
   `agentops_redis_errors_total{purpose="pubsub"}` / `agentops_sse_bus_fallback_total` ở `/api/metrics`.
   **TD-0345 chỉ kích hoạt khi primary route qua pooler** (TD-0318) — lúc đó
   `SHOW statement_timeout` qua `pgbouncer:6432`.
4. **Ledger (orchestrator ghi, tôi không được sửa `TECHDEBT.md`)**: F-4 (teams-chat `.get(k)` trần,
   P2 · api) · §6 (flake `test_llm_concurrency` trong lane, P3 · test) · agent B F-1…F-5 · agent C
   `spec_workflow.py`/`intake_from_columns.py` quá budget (P2, đỏ sẵn trên `ci`) · agent F TD-0350
   (pgbouncer < 1.26).
5. **Dọn**: `git worktree remove /tmp/wt-review-s4` (tôi tạo để chứng minh đỏ-sẵn; symlink
   `node_modules` nằm trong worktree nên mất cùng nó) · `/tmp/{baseline,final}-lane.log`.

---

## 9. Patch tôi đã làm trong pass này

| File | Thay đổi | Verify |
|---|---|---|
| `services/runtime/ai/llm_openai_compat.py` | `__all__` += `"anthropic_tool_choice_to_openai"` (F-1) | `ruff` All checks passed · `__all__` = `['invoke_openai_compat', 'anthropic_tool_choice_to_openai', 'anthropic_tools_to_openai', 'build_messages', 'DEFAULT_TIMEOUT']` · `test_llm_openai_compat_tool_choice.py` **13 passed** · 233/500 LOC · lane đầy đủ sau patch **2.678 passed** |

Không sửa gì khác. Không commit, không push, không deploy, không chạm `docs/techdebt/TECHDEBT.md`,
không chạm `docs/_handoff/**` ngoài FILE NÀY.
