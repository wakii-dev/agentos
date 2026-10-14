# kb-alpha-release — Senior review (§8) + vòng tự vá

> Nhánh `feat/khoipd-kb-policy-chatbot` · 2026-10-13 · reviewer: senior architect (model cao nhất đang có)
> Phạm vi: commit `adf08e46` (enterprise-scale hardening, chưa từng review) + `3d79d6f7` (docs, đọc lướt) + toàn bộ cây chưa commit (`git diff 3d79d6f7` + file untracked; trừ các workstream khác theo đề bài).
> **KHÔNG commit, KHÔNG push, KHÔNG deploy** (golden đang chạy; `/tmp/alpha_s.log` đã ra `ALLDONE` lúc viết báo cáo này, mình vẫn không deploy vì đề bài không yêu cầu). Không đụng ollama/app trên máy, không đổi dữ liệu policy guard hay hằng số cổng.

## VERDICT: **SẴN SÀNG cho alpha ở mức code, có điều kiện deploy**

Sau khi vá: 0 P0–P1 còn mở, test xanh, scan CLEAN. Còn 2 việc phải làm trước khi gọi là xong:
1. `./scripts/deploy-fast.sh api worker`. Ba bản vá của review này (và retry guard TD-0326 của stage G) mới nằm trong repo, chưa vào pod.
2. Sau deploy, chạy lại `npm run e2e:kb` và một phép thử ngắt kết nối qua ingress: mở `/kb/chat`, cắt curl giữa luồng, rồi xem `agentops_admission_inflight` có về 0 không. Bản vá P0 hiện mới được chứng minh bằng test mô phỏng đúng cơ chế huỷ của Starlette, chưa chạy E2E trên pod.

Kết quả golden của stage 2 (`/tmp/alpha_s.log`, `/tmp/alpha_mt.log`) mình **chưa đọc và chưa chấm**. Báo cáo này không kết luận gì về số đo đó.

---

## 1. Findings

| Sev | file:line | Vấn đề | Action / fix |
|---|---|---|---|
| **P0** | `services/api/routes_kb_chat.py:171`, `:268-271` | **Rò slot admission + vô hiệu hoá TD-0320 khi client ngắt kết nối thật.** Starlette 0.38.6 (local và pod giống nhau) chạy body SSE trong một anyio task group. Khi có `http.disconnect` nó gọi `cancel_scope.cancel()`. anyio huỷ lặp lại ở **mọi** `await` trong scope, nên `await asyncio.shield(...)` trong `finally` ném `CancelledError` ngay lập tức. Hệ quả: (a) không chờ bước đang chạy trên thread, (b) bỏ qua `events.close`, (c) `cm.__exit__` trả kết nối parking về pool trong khi bước đó vẫn đang dùng nó, đúng crash TD-0320, (d) **bỏ qua `slot.release()`**. Mỗi lần ngắt giữa luồng mất vĩnh viễn 1 slot; mất đủ 64 slot thì pod trả "Em đang bận xíu" cho mọi lượt cho tới khi restart. Đã tái hiện bằng probe anyio: code sau `await asyncio.shield` không chạy. Test cũ dùng `task.cancel()` (huỷ một lần) nên không bắt được. | **Đã vá**: `with anyio.CancelScope(shield=True)` trong cả hai `finally`, và `try/finally` để `slot.release()` luôn chạy. Thêm 2 test mô phỏng đúng cơ chế của Starlette (`test_anyio_disconnect_still_waits_for_the_step_then_closes`, `test_anyio_disconnect_releases_the_admission_slot_after_the_conn`). Gỡ bản vá thì **2 failed**, phục hồi thì **3 passed**. Probe cũng xác nhận anyio shield chặn được cả huỷ native. File vẫn trong budget (400/400). |
| **P1** | `services/runtime/ai/kb_answer_store.py:257` (gọi từ `kb_answer_stages.py:328`, `kb_answer_store.py:363`) | **Lịch sử đưa cho model/rewrite là đầu hội thoại, không phải đuôi.** `list_messages` sắp `ASC` + `LIMIT`, nên thread dài hơn độ rộng đọc trả về N tin **cũ nhất**. Mọi consumer lại giả định dòng cuối là câu đang hỏi (`model_history` và `_local_unit_switch` cắt `[:-1]`). Từ lượt 26 (`FRAME_LOOKBACK`=50), và từ lượt 13 với `history_for_model` (6×4=24), model và rewrite thấy các lượt ĐẦU làm "ngữ cảnh gần" và **mất hẳn câu đang hỏi**. Đây là lỗi silent-wrong. Sibling agent đã ghi TD-0334 nhưng xếp P3. | **Đã vá ở tầng store**: thêm `list_messages(..., newest=True)`, đọc DESC rồi đảo nên vẫn oldest-first. Áp cho `history_rows` và `history_for_model`. Đường render transcript giữ nguyên (đổi hành vi hiển thị cần B quyết, ghi TD-0343). Thêm test PG `test_a_thread_longer_than_the_lookback_reads_its_newest_rows`: gỡ bản vá thì đỏ (`'msg-049' == 'msg-060'`). TD-0334 → Done. Store 500/500. |
| P2 | `services/runtime/cache.py:212-232` | Gateway Redis **cache `None` cho suốt đời pod** nếu Redis lỗi lúc pod khởi động (HA rollout, failover). Quota tụt về per-pod (N× giới hạn), singleflight/cache/semantic tắt tới khi restart. Docstring của `rate_limit_redis` khẳng định "Redis lên lại thì nhận" là sai. | **Đã vá**: kết nối lỗi được thử lại sau cooldown `_RETRY_AFTER_S` 30 s (không dial mỗi request); kết nối khoẻ vẫn là singleton. Test `test_a_failed_connect_is_retried_after_the_cooldown_not_cached_forever` đỏ khi gỡ; `test_cache.py` 30 passed. |
| P2 | `services/api/sse_bus_redis.py:193`, `:224` | Bus SSE mở client Redis riêng (`redis.from_url`) thay vì đi qua gateway. Đây là đường thứ 2 (§13.1.3) và **không Sentinel-aware**, nên failover có thể cắt fan-out cross-pod trong lúc chạy. | Ghi **TD-0344** (cần factory async Sentinel-aware; ngoài phạm vi vá nhỏ). |
| P2 | `infra/k8s/local/pgbouncer.yaml:68` | `ignore_startup_parameters=…options…` làm mất im lặng `statement_timeout` / `idle_in_transaction_session_timeout` (`db_pool.session_options`) khi đi qua PgBouncer. Hôm nay chưa kích hoạt vì primary chưa route qua pooler (TD-0318). | Ghi **TD-0345**. |
| P2 | `routes_kb_chat.py` `GET /kb/conversations/{id}` + `kbApi.getConversation(limit=50)` | Transcript trả 50 tin cũ nhất: thread >25 lượt mở lại thì không thấy lượt mới (có từ trước nhánh). | Ghi **TD-0343**. Không tự áp vì đổi hành vi hiển thị. |
| P3 | `services/runtime/knowledge/intent_seed.py:84-89` | Comment nói exemplar "vượt ngưỡng 0.84 out_of_scope", trái với router: router đã bỏ phương án 0.84, ngưỡng vẫn 0.88. | **Đã sửa comment** (chỉ comment, tuple seed không đổi). |
| P3 | `services/runtime/ai/guard/engine.py:252` + `llm_service.py:281` | Retry guard có giới hạn nhưng không tuyệt đối ≤ `guard_timeout_s`. Gateway tự retry 502/503 ×3 trước khi guard retry thêm 1 lần, nên vượt ngân sách tối đa khoảng 2×2.5 s. R-11 vẫn đúng: lỗi lần 2 vẫn propagate thành fail-closed, không có đường nào đổi block thành allow. | Ghi **TD-0349** (không sửa: đụng hành vi gateway của mọi feature). |
| P3 | `services/api/admission.py:199` ↔ `ui-v2/src/lib/kbTypes.ts` `KbDone` | Frame busy gửi `null` cho các field mà kiểu FE khai non-null. FE hiện vẫn an toàn nhờ `?? []`. | Ghi **TD-0347**. |
| P3 | `routes_kb_chat.py` list | Không fail-loud với `?offset=`/`?page=`; key envelope là `conversations` thay vì `items`. Quyết định này đã được ghi lại. | Ghi **TD-0346**. |
| P3 | `services/requirements.txt:30` | `redis>=5.0` không pin. Ngữ nghĩa chặn của `PubSub.listen()` phụ thuộc phiên bản. Venv local không có `redis`. | Ghi **TD-0348**. |
| P3 (quan sát, không sửa theo đề bài) | `guard/default_policy.json` (OQ-1, live v7) | Chuỗi policy mới chứa gần nguyên văn các câu probe ("Hoàng Sa/Trường Sa/biển Đông là của nước nào"), nên bộ probe 6/6 **không còn là bằng chứng generalization** cho lớp chủ quyền. Held-out độc lập vẫn 100%, nhưng held-out không có câu chủ quyền. Seed `"log nghỉ phép trên hệ thống nào"` cũng sát câu fail gốc. | **Báo cáo cho B**: nên cho một agent độc lập viết thêm câu chủ quyền và thủ tục vào held-out. |
| P3 | repo root | `.playwright-mcp/` (snapshot trang) và `docs/agentops-platform-architecture.html.zip` đang **untracked nhưng không bị ignore** (`git check-ignore` rỗng). | Stage commit phải `git add` có chủ đích, không dùng `git add .`. |

**Trả lời 4 câu bắt buộc (§8.2.5) cho phần mình vá:**
- Vá triệu chứng? Không. Cả 3 bản vá đều ở tầng generic: một cơ chế cleanup cho mọi stream KB, một cửa đọc store cho mọi consumer lịch sử, một gateway cho mọi purpose.
- File không trace được? Không. Mọi file mình chạm đều gắn với một finding ở trên.
- Symbol chưa xác nhận? Không. `anyio.CancelScope(shield=True)` đã kiểm bằng probe chạy thật trên anyio 4.13 (local) / 4.15.1 (pod).
- Theo khuôn có sẵn? Có. Test viết cạnh test TD-0320, test cache theo fake `_install_fake_redis`, test PG theo `pg_conn`.

Phần không phải mình viết: các handoff S/G/R/paging/dialog-quality đều có root cause + test đỏ-khi-gỡ. Mình đã đọc lại diff và không thấy per-case hardcode trong production. `THANKS_TERMS`, `_INFORMATIONAL` và các exemplar seed là các lớp marker đóng, deterministic, không chép transcript (trừ ghi chú P3 ở trên).

## 2. Scope ✅/❌

| Deliverable | Trạng thái | Bằng chứng / ghi chú |
|---|---|---|
| S1 — "cảm ơn" trả copy cảm ơn + tách `kb_persona_copy` | ✅ | `test_kb_persona`, `test_kb_closing_turn` xanh (trong 690 passed); handoff S xác nhận đã live |
| S2 — TD-0337 e2e | ✅ | handoff S: lane 14/15 (1 flake guard-busy → TD-0340) |
| S3 — đổi slug/file sang tiếng Anh | ✅ | grep slug tiếng Việt trên `services/ui-v2`, `services/api`, `services/runtime` và `git ls-files` (trừ `docs/requirements/`) = **rỗng** |
| S4 — KPI dialog trong report | ✅ | mọi key `DIALOG_KPIS`/`_DIALOG_COLS` đều được sinh trong `kb_golden_dialog*`/`score` (đã grep); `test_kb_golden_dialog` xanh |
| S5 — runbook "1 replica" | ✅ (docs) | gap overlay → TD-0338 |
| G — retry guard một lần, chỉ lớp kết nối (TD-0326) + policy OQ-1 | ✅ code / ⚠️ **chưa deploy** | `test_guard_retry` + `test_guard_surfaces` xanh; policy DB v7 do stage G đo |
| R — `find_faq_for_turn`, chữ của nhân viên đi trước | ✅ | `test_kb_intent_routing` xanh; hằng số cổng không đổi |
| Paging `GET /kb/conversations` BE + FE | ✅ | trace qua ingress ở §3; FE tsc/vitest/eslint xanh |
| dialog-quality G1–G6 (frame, faq_clean, verifier formats, cache body v3) | ✅ | các suite tương ứng xanh; FAQ vẫn nguyên văn và liền (strip chỉ cắt prefix/suffix, `clean_faq_answer` assert) |
| Enterprise: admission + quota + SSE Redis bus + read replica + progressive | ✅ code (sau vá P0) / ❌ **perf SLO + multi-pod Redis thật chưa chạy** | commit adf08e46 tự ghi "perf SLO NOT yet run"; test SSE chỉ chạy với fake (`redis` không có trong venv) |
| Golden vLLM / bake-off trên server | ❌ (track server, ngoài phạm vi) | — |

## 3. Boundary shape (đọc hai phía, so field-by-field)

| Contract | Kết quả |
|---|---|
| `GET /kb/conversations` ↔ `kbTypes.KbConversationPage` / `kbApi.listConversations` / `useKbChat` | Khớp. Gọi thật qua ingress (`finance.lead`): key `conversations, has_more, next_cursor`; item `created_at, id, message_count, scope_id, scope_label, status, title, updated_at` đúng bằng `KbConversationBrief`. Trang 2 theo cursor tiến đúng (`05:54:48.978` → `05:54:36.861`, không trùng); `cursor=zzz` → **400**; không token → **401**. `getNextPageParam: next_cursor ?? undefined` + refetch tuần tự của TanStack v5 khớp với keyset (Context7 `/tanstack/query/v5.90.3`). |
| SSE `done` ↔ `ChatBubble` / `useKbChat` | `DONE_FIELDS` (13 key) = `KbDone` (13 field). Frame busy có null cho các field FE khai non-null nhưng FE vẫn an toàn → TD-0347. |
| `CachedAnswer.body` ↔ `emit_hit` | `cache_write` lưu `outcome.body` (không có frame); `emit_hit` dựng frame bằng `wrap_reply(body, prior_replies=…)` và dùng **một** chuỗi cho cả delta lẫn done. Schema v3 bump cho cả `ANSWER` và `SEMANTIC`. Field đã đổi tên `reply`→`body`, nên reader cũ fail loud. ACL R-2 (`groups/roles`) vẫn nằm trong `answer_cache.get`. Không rò frame giữa các hội thoại. |
| `ComposeOutcome` json ↔ singleflight | `to_json`/`from_json` có thêm `body`. `compose_singleflight` **không có trên đường live** (đã có trong docstring/ledger) nên không thể phát lại `reply` của caller khác. |
| Guard verdict ↔ `kb_answer` | `GuardVerdict` không đổi. Retry nằm trong `_call_model`, lỗi lần 2 propagate về nhánh fail-closed sẵn có. `test_guard_surfaces` xanh. |
| `faq_clean` ↔ `faq_publish` ↔ `_FAQ_SQL` | Đã vá đại từ ⇒ publish `needs_review=True, reason=tone_pronoun`; `_FAQ_SQL` có `AND NOT f.needs_review`; backfill chỉ gỡ cờ của chính nó (không xoá `source_changed`/thủ công). Rule chỉ cắt slice prefix/suffix ⇒ kết quả là chuỗi con liền (R-24/R-32). |
| `kb_golden_dialog` ↔ `kb_golden_report` | Đủ 10 key KPI + 10 cột; cột per-conversation dùng `multiple_openers`, không dùng key aggregate. |
| `list_messages(newest=True)` ↔ `history_rows` / `history_for_model` / `trim_history_window` | Vẫn oldest-first; dòng cuối là câu đang hỏi (test PG). |

## 4. Tech freshness

| Dep | Cài (local / pod) | Mới nhất (`pip index` / `npm view`) | API deprecated? |
|---|---|---|---|
| httpx | 0.28.1 / 0.28.1 | 0.28.1 | Không. `TimeoutException` và `NetworkError` là hai nhánh tách rời (stage G đã kiểm qua Context7 `/encode/httpx`, mình xác nhận lại bản cài) |
| redis-py | **không có trong venv** / 8.1.0 | 8.1.0 | `aclose()` là API hiện hành (Context7 `/redis/redis-py`); `PubSub.listen()` chặn vô hạn ở 8.x. Spec để range mở → TD-0348 |
| @tanstack/react-query | 5.102.8 (package.json `^5.90.0`) | 5.104.2 | Không. `initialPageParam`, `getNextPageParam`→`undefined`, `isFetchNextPageError` đều đúng v5 (Context7) |
| starlette / fastapi / anyio / uvicorn | 0.38.6 / 0.115.2 / 4.13 (pod 4.15.1) / 0.47 (pod 0.54) | — | Hành vi huỷ của StreamingResponse (task group + `cancel_scope.cancel()`) là nguồn gốc P0, đã kiểm trong source cài thật |

## 5. Tests (số thật)

- Lane hồi quy rộng (đề bài): `pytest services/tests -k 'kb or guard or cache or sse or admission or rate_limit or faq or golden or persona or tone or db_pool or knowledge' -n 4` cho ra **2667 passed, 6 failed, 6 skipped** (25m05s), chạy **sau** khi đã áp cả 3 bản vá.
- Cả 6 test đỏ đều **đỏ sẵn**, đã chứng minh trên `git worktree add --detach /tmp/wt-rev HEAD` (3d79d6f7). Cùng 6 test cho **6 failed** ở HEAD sạch. `test_db_pool…zero_leaves_server_default` và `test_worker_memory_activation…` còn đỏ cả ở `44fa1d97` (trước adf08e46). Worktree đã gỡ. Tất cả đã có trong ledger: 4× `test_marketing_personas` (TD-0339), `test_db_pool` (TD-0319), `test_worker_memory_activation` (TD-0256). ⇒ **Nhánh không thêm failure mới nào.**
- Suite mục tiêu sau mọi bản vá: 19 file (disconnect, frame_policy, cache, kb_routes, paging, guard_retry, faq_clean, persona, intent_routing, cascade, answer_cache, cache_wiring, rate_limit_redis, sse_bus_multipod, admission, golden_dialog, guard_surfaces, turn_connection, kb_conversation) cho ra **690 passed**.
- Đỏ-khi-gỡ: P0 2 failed; P1 1 failed; P2-cache 1 failed. Phục hồi lại đều xanh.
- FE `services/ui-v2`: `npx tsc --noEmit` OK; `vitest run src/lib/kbApi.test.ts src/pages/KbChat.test.tsx src/components/kb` 6 file **62 passed**; `eslint --quiet` 14 file đã đổi OK; không có palette thô / `window.location` / raw `fetch` / `as any` trong diff.
- `ruff check` các file đã sửa: sạch. `lint-guardrails.sh` (whole-repo): chỉ còn 2 BLOCK có sẵn (`spec_workflow.py`, `intake_from_columns.py`, đều không đổi so với HEAD). `kb_answer_router.py` 500/500.
- `secret-scan.sh` trên 206 file đã đổi/untracked: **BLOCK=0 WARN=0 INFO=36 → CLEAN**.

## 6. File review này đã chạm

```
services/api/routes_kb_chat.py              P0 (anyio shield + slot try/finally), 400 LOC
services/runtime/ai/kb_answer_store.py      P1 list_messages(newest=), history_for_model, 500 LOC
services/runtime/ai/kb_answer_stages.py     P1 history_rows → newest=True
services/runtime/cache.py                   P2 retry sau cooldown
services/runtime/knowledge/intent_seed.py   P3 chỉ sửa comment
services/tests/test_kb_chat_disconnect.py   +2 test anyio
services/tests/test_kb_frame_policy.py      +1 test PG thread dài
services/tests/test_cache.py                +1 test retry gateway
docs/techdebt/TECHDEBT.md                   TD-0334 → Done; +TD-0343…TD-0349
docs/specs/kb-policy-chatbot.html           §Reviewer Log Pass 5 (append)
docs/_handoff/kb-alpha-release-review.md    file này
```

## 7. Ledger (`docs/techdebt/TECHDEBT.md`, ID kế tiếp sau TD-0342, đã kiểm không trùng)

TD-0334 → **Done** (nâng lên P1 silent-wrong và đã vá) · mới: **TD-0343** P2 transcript cũ nhất · **TD-0344** P2 SSE bus không qua gateway/Sentinel · **TD-0345** P2 PgBouncer nuốt GUC phiên · **TD-0346** P3 lệch nhỏ api-contract §3 · **TD-0347** P3 kiểu frame busy · **TD-0348** P3 pin redis · **TD-0349** P3 tổng ngân sách retry guard.

## 8. Còn lại cho orchestrator

1. Deploy `api` + `worker`, rồi chạy e2e:kb + phép thử ngắt kết nối (xem VERDICT).
2. Đọc và so golden stage 2 với run trước (`kb_golden_report --compare`), loại lớp lượt "cảm ơn" như handoff S đã dặn.
3. B quyết: TD-0343 (hiển thị đuôi transcript) và việc bổ sung held-out chủ quyền/thủ tục (P3 quan sát).
4. Commit: `git add` đúng danh sách, không `git add .` (vì `.playwright-mcp/`, `*.zip` untracked). File tham chiếu của các rename phải nằm cùng commit với rename.
