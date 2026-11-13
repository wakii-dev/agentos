# cowork-sheet-row-enrich — Stage 3 done (E2E on kind through the ingress, lane `sheet_row_enrich`)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md` (Stage 3) · reads every stage 0–2c handoff.
> 2026-10-25 · branch `feat/datnm11/cowork-social-engagement-automation` · no commit / push / stash · `AGENTOPS_DEV_AUTH` never touched (real Keycloak password grant, `finance.lead`).
> Harness components exercised end to end: **Context** (sheet profile → plan) · **Tool** (reader recording `navigate ${url}` + `capture_page`) · **Validation** (reader profiles, update_by_key) · **Governance** (Q1 site grant → signed pack → host origin rule) · **Orchestration** (input-fed map, collect, `partially_failed`) · **AgentOps** (summary/diff).

## 1. Files (only my list; no product code changed)

| File | Change |
|---|---|
| `scripts/e2e/sheet_row_enrich_e2e.py` | **new** (168) — CLI, setup (login, revoke leftovers, posts site, machine link with `file.write` + `read_write` folder grant, Chromium host, host runner), teardown, `--only SR-n`, exit 0 only if every check passes |
| `scripts/e2e/sheet_row_enrich_scenarios.py` | **new** (374) — SR-1 / SR-2 / SR-3 |
| `scripts/e2e/sheet_row_enrich_lib.py` | **new** (263) — `/uploads` + `/chat` SSE door, site grants, **host origin/folder rule mirrored from `web_scope.rs` + `enforcer.rs`** (`web_denial`, installed as `Machine.accept_job`), workbook builders, presigned artifact GET |
| `scripts/e2e/mock_sites/posts.py` | **new** (169) — HTTPS "posts" site on loopback (throw-away self-signed cert), pages shaped for the synthetic `sample-post` profile (decoy item, `ok`/`label`/`hidden`/`nodata`), visible password field on every page, request log |
| `scripts/e2e/teach_recorded_host.py` | `capture_page` (mirrors `capture.ts`: in-page Blob of `outerHTML`, 12 MiB cap ⇒ `step_<seq>_capture_too_large`, `<a download>` ⇒ a REAL Chromium download); `${X}` resolved from `dynamic_params` in `url`/`value` (`steps.ts::resolveValue`); capture-only replay skips the login stop (`isCaptureOnly`); `BrowserHost(..., executable_path=, ignore_https_errors=)`; a `step_<seq>_…` error is reported as is (was the exception class name). 356 → 430 LOC. |
| `scripts/e2e-local.sh` | lane `sheet_row_enrich` registered (header, `LANES_ALL`, `lane_sheet_row_enrich`, `lane_desc`); not in `--quick` (opens real internet pages) |

Deviations: two helper modules instead of one (the scenarios alone are 374 LOC; together > 500). The host's origin rule lives in the lane lib because `device_e2e_policy.py` (which mirrors only the level rule) is not in my list — moving `web_denial` there would give every device lane the H9 rule (suggested follow-up).

## 2. Deploy evidence (rules §5.4–§5.8)

- `./scripts/deploy-fast.sh api worker` → `[api] built 4s · loaded 49s · rolled out 40s`, `[worker] … rolled out 21s`, `all done in 93s`, exit 0 (harbor `python:3.12-slim` tag already present).
- **Also `./scripts/deploy-fast.sh edge-gateway`** (`built 79s · rolled out 24s`) — required, see finding F-1.
- Pods: `agentos-api`, `agentos-worker`, `agentos-worker-browser`, `agentos-edge-gateway ×2` Running, 0 restarts.
- `curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz` → 200.
- New routes reachable without a token (not 404): `GET /api/devices/site-grants` → `400 {"detail":"missing bearer token"}`, `POST /api/uploads` → 400, `POST /api/chat` → 400 (older routes `/runs`, `/devices` answer 401 — see F-6). With a token: site-grants 200/201, uploads 200, chat 200 (lane).
- Migrations: `chat_attachments`, `device_site_grants` exist; `chk_runs_status` contains `partially_failed` (psql in `postgres-postgresql-0`).
- `kubectl exec deploy/agentos-api -- python -c "import services.runtime.page_readers as p, services.runtime.ai.page_read_plan, services.runtime.sheet_profile; print(p.list_profiles())"` → `['facebook-public-post', 'sample-post']`.
- `kubectl logs deploy/agentos-{api,worker} --since=5m | grep -iE "error|traceback"` → nothing.

## 3. Lane result — full run (all scenarios, one process)

```
$ .venv/bin/python -u scripts/e2e/sheet_row_enrich_e2e.py
32/32 checks passed            (main() returns 0 when no check failed)
```
Earlier isolated runs: SR-1 16/16, SR-2 (+setup) 10/10, SR-3 11/11. Wall time of the full run ≈ 14 min (SR-2 ~7 min, SR-3 ~3 min incl. the 150 s chat relay).

### SR-1 — sample file + 3 REAL Facebook public links (B authorised), logged-out Chromium
Copy of `tmp/uc01-spike/user-machine/List - Social post.xlsx` (original never opened for writing; byte-equal after the run).
- attachment turn ⇒ `thinking, sheet_preview, work_plan, confirm, permission_request`; plan `rows 3 · link_column "Link" · hosts [www.facebook.com ×3] · device step trang_cua_tung_link badge permission Q1 origin https://www.facebook.com reader facebook-public-post`.
- confirm without grant ⇒ `["permission_request"]` only, text "Em chưa chạy việc này: anh chị cần cho phép em đọc trang www.facebook.com trước…", no run.
- `POST /devices/site-grants {"origin":"https://www.facebook.com"}` ⇒ 201; the re-signed pack (`allowlist.read_origins = [https://www.facebook.com]`) reached the machine on its channel in **1.0–2.5 s** (no reconnect).
- same confirm, same Idempotency-Key ⇒ `run_status…, run_result`, text "Xong: 2/3 dòng có số mới…"; run **succeeded in 17–19 s**; 3 jobs `succeeded`; captured pages 2.74 MB / 0.67–0.75 MB / 1.70 MB uploaded through the presigned PUT.
- `GET /runs/{id}/summary` ⇒ `summary {ok 2, partial 1, failed 0, total 3}`, `diff` 9 cells.
- Copy (downloaded via `/artifacts/{id}/download-url`): stamp `Thời gian cập nhật thông tin` = 2026-10-25 03:23 (format `m/d/yy h:mm` kept), columns A–D + hyperlinks + header unchanged, same row count.

| Row | Link | Reaction | Comment | Share | Note in the copy | Spike/S0 reference |
|---|---|---|---|---|---|---|
| 2 | `/reel/<id>` | **2346** | **4** | **19** | ✅ Đã cập nhật đủ 3 chỉ số | 2346 / 4 / 19 |
| 3 | `/share/p/<id>` | **4723** (was 4385) | — kept (`comments_restricted`) | **171** (was 164) | ⚠ Lượt comment: trang giới hạn bình luận, không xác minh được — giữ nguyên | 4718 / — / 171 |
| 4 | `/share/v/<id>` | **45493** (was 37485) | **472** (was 391) | **~1600** approx (was 1300) | ✅ Lượt chia sẻ: trang chỉ hiện số làm tròn (~1,6K) | 45480 / 472 / ~1600 |

(Reaction drift +5 / +13 since the S0 measurement the same day = live counters.) Runs: `run_9562f0534a094662` (isolated), `run_8b8c830e94c54982` (full run).

### SR-2 — 200 synthetic rows (`https://posts.example.test/p/<id>`, profile `sample-post`)
Sheet: `STT, Link, Tiêu đề, Lượt thích, Lượt trả lời, Thời gian cập nhật (date), Ghi chú cập nhật`. Row 50 page has no JSON block, row 100 links `https://other.example.test/p/…`, row 150 replies hidden by the page, row 175 replies only as "1,2K".
- plan: 200 rows, hosts `posts.example.test ×199, other.example.test ×1`, reader `sample-post`, origin `https://posts.example.test`; grant ⇒ pack pushed in 0.5 s.
- run **`partially_failed`**, summary **exactly `{ok 197, partial 1, failed 2, total 200}`**.
- other-host row: **never navigated** — mock site request log for `other.example.test` = `[]`, and no edge job carries that URL (199 jobs for 200 rows; the row is refused `origin_mismatch` at payload build, note "link dẫn sang trang chưa được cho phép đọc").
- copy: every one of the 200 rows matches the mock data (likes/replies; row 175 replies = 1200 approx; rows 51/101 empty + ❌ note; row 151 likes written, replies kept + ⚠ note).
- **Timing: 424–426 s total for 200 rows ⇒ 2.12–2.13 s per row** (host span 418–421 s for 199 jobs). The map hands the machine **one row at a time** (sequential), so this is ≈ end-to-end latency per row (dispatch → lease → Chromium navigate + capture → PUT → report → read → next).
- Runs: `run_d229400fe3ce4be0`, `run_8b232677497c4c3b`.

### SR-3 — safety
- origin not granted (revoked first) ⇒ device step `badge: permission`, readiness lists it, `permission_request` card; confirm ⇒ `["permission_request"]`, no run.
- grant ⇒ pack pushed (1.0–2.5 s); machine taken **offline**; confirm ⇒ run started, first row's job queued; grant **revoked** while it waits (`changed: true`, pack re-signed without `read_origins`); machine reconnects (hello carries the new pack) ⇒ the host refuses **all 3 jobs `allowlist_miss` before opening anything** (mock site log empty for those ids), edge_jobs `degraded/allowlist_miss ×3`, run **`failed`** ("Không dòng nào làm được (3/3 dòng lỗi)").
- the next attachment turn **asks again** (`permission_request`, badge `permission`).
- Runs: `run_d8069caf00b847dd`, `run_889aa596dd064b77`.

## 4. Product findings (evidence; none fixed here — rules §13.3 is the orchestrator's)

| # | Sev | Finding | Evidence |
|---|---|---|---|
| F-1 | **P1 (deploy / version skew)** | The **edge-gateway image predated Stage 2a**: its generated Rust `PolicyPackAllowlist` is closed, so after a site grant it cannot parse the re-signed pack and **never pushes it** ⇒ every read job after "Cho phép" is denied `allowlist_miss` by the host (first SR-1 run: `run_70a84cf4a3ac4b42` failed, 3× `allowlist_miss`, pack still without `read_origins` after 90 s). Fixed by **redeploying `edge-gateway`** (no code change); then push = 0.5–2.5 s. Stage 3's "deploy api worker" was not enough: any `policy-pack.schema.json` change must roll the gateway (and the Cowork host build) **together with / before** the API. Robustness suggestion (TECHDEBT): the gateway should forward the pack as raw JSON (the host verifies the signature over the raw value) or tolerate unknown fields, so a contract-additive change cannot silently stop pushes. Not verified: whether an old gateway also fails the pack at `hello`. | gateway log ×N: `WARN could not read the new policy pack; retrying next beat device_id="dev_850d6e87d104cc4f" error=core API call 'device' returned a body this build cannot parse: unknown field 'read_origins', expected 'apps' or 'origins'` (pod `agentos-edge-gateway-5c69766487-cbwht`, 2026-10-24T20:20:53Z…) |
| F-2 | P3 | `runs.error` copy counts only device failures: SR-2 summary `failed 2` but `runs.error` = "1/200 dòng chưa làm được — xem lý do từng dòng." (the `page_no_data` row is a successful job whose read failed; `map_items.terminal_status` counts parts, not `__read_status`). | `run_d229400fe3ce4be0` |
| F-3 | P3 | A profile-defined `unverifiable.reason` with no entry in `template_update.REASON_TEXT` reaches the person as a raw code: note "⚠ Lượt trả lời: lỗi khi đọc trang (replies_hidden) — giữ nguyên". Generic gap: the human text of a profile reason should come from the profile (data), not a code table (only `comments_restricted` is listed). | SR-2 row 151 note |
| F-4 | P2 (code-read, not run) | `page_read_plan_sheet.match_sheet` fixes the plan origin to `normalise_origin(f"https://{host}")` (majority host, https, default port). A sheet whose links are `http://…` or carry a port ⇒ the recording's `target_url` origin ≠ the row's ⇒ every row `origin_mismatch`. The lane therefore serves the synthetic site as HTTPS on :443 (Chromium `MAP posts.example.test:443 127.0.0.1:18743`). | `services/runtime/ai/page_read_plan_sheet.py` `match_sheet` |
| F-5 | P2 (observed on lane debris) | A row whose job was pinned (`download_target`) to a machine that was then **revoked** is re-dispatched with backoff (attempts at +5, +6, +8, +12 min…) and the step shows "Đang chờ máy của bạn mở và kết nối Bàn làm việc…" instead of failing the row `device_revoked` under `collect`. Run `run_7a396aa299a44522` (my aborted first SR-3 attempt; lane revoked the machine at teardown) stayed `running` 25 min — **cancelled by me** (`POST /runs/{id}/cancel` → 200). | edge job `ej_8065f86f39f9512a` `degraded/device_revoked`, worker log `edge_dispatch … attempt 4` |
| F-6 | P3 (cause not identified) | Unauthenticated `/devices/site-grants`, `/uploads`, `/chat` answer **400** `{"detail":"missing bearer token"}` while `/runs`, `/devices`, `/workflows` answer 401. | curl through the ingress (§2) |
| F-7 | note | For the 200-row run the confirm SSE relay emitted ~75 `run_status` cards in its 150 s window (one per progress tick); the chat is fine (client keeps the latest), but the stream is chatty. | SR-2.3 output |

Lane-environment notes (not product): the Python Playwright in `.venv` pins Chromium build 1217, which is not downloaded on this machine — the lane uses the newest cached `chromium_headless_shell-*` (1248) automatically, `E2E_CHROMIUM_EXECUTABLE` overrides (same workaround stage-1A used). `teach_recorded` lanes have the same latent issue.

## 5. What is simulated / not proven here
- The person's machine is the Python host (real key, real channel, real Chromium, real downloads, pack verified; level rule + H9 origin/folder rule mirrored — not the Rust binary). Proven elsewhere: extension `capture_page` in real Chrome (stage-1A scenario C), host Rust tests (stage-2b-F2).
- Not covered: the Tauri app + extension + approval window (HUMAN, §6); logged-in Facebook session; the Cowork webview rendering of the cards.

## 6. HUMAN checklist — real Cowork app + extension + Chrome (macOS)
1. Deploy as in §2 (**api, worker AND edge-gateway** — F-1). `curl …/api/healthz` 200.
2. Build the host: `export PATH=$HOME/.cargo/bin:$PATH; cd apps/cowork && npm install && npx tauri build` (or `npx tauri dev`); point it at `https://agentos.test:8443`.
3. Extension: `cd apps/cowork-extension && npm run build` → `chrome://extensions` → Developer mode → **Load unpacked** `apps/cowork-extension/dist` → ID must be `ljgmklfooocbibfinifilbonbheiopkh`.
4. Register the native host: `apps/cowork/src-tauri/target/debug/cowork --register-native-host`.
5. Open RAI Cowork, sign in (`finance.lead` / `demo`), **Liên kết máy này**; card "Máy này" shows "đã nối tiện ích trình duyệt".
6. Devices page: grant a **download folder "Đọc và ghi"** + "Ghi tệp trong thư mục được cấp" (else the plan lists "Chọn thư mục tải về…").
7. In the Cowork chat, **drop** `List - Social post.xlsx` (a copy) and type "cập nhật lượt reaction, comment, share cho các link trong file". Expect: preview (3 dòng, cột Link highlighted) · plan with step "Cần anh chị cho phép · www.facebook.com" · **Chạy** disabled · permission card.
8. Press **Xem và cho phép** → the native approval window asks "Cho phép đọc https://www.facebook.com?" → **Cho phép**; the plan item ticks; press **Chạy**.
9. Watch: Chrome opens each link (yellow "đang gỡ lỗi" bar is expected), saves `page.html` into Downloads → moved to the granted folder; progress "Đang xử lý dòng x/3"; result card "2/3 dòng đã cập nhật…" with the diff table.
10. **Tải bản đã cập nhật** → open the copy: numbers ≈ §3 SR-1 table, row 3 comment kept with "giới hạn bình luận", stamp column = now, original file untouched.
11. Revoke the site (Devices page or `DELETE /api/devices/site-grants/{id}`), drop the file again ⇒ the permission card comes back.
12. Optional: also run once while logged in to Facebook in that Chrome profile and record whether the numbers / row 3 comment change.

## 7. Commands
```
./scripts/deploy-fast.sh api worker && ./scripts/deploy-fast.sh edge-gateway
.venv/bin/python -u scripts/e2e/sheet_row_enrich_e2e.py                 # all, exit 0 = all pass
.venv/bin/python -u scripts/e2e/sheet_row_enrich_e2e.py --only SR-1     # or SR-2 / SR-3
bash scripts/e2e-local.sh --only sheet_row_enrich
.venv/bin/ruff check scripts/e2e/sheet_row_enrich_*.py scripts/e2e/mock_sites/posts.py scripts/e2e/teach_recorded_host.py   → All checks passed!
bash scripts/secret-scan.sh <the 6 changed files>   → BLOCK=0 WARN=0 INFO=1 (pre-existing DSN placeholder in e2e-local.sh:512) CLEAN
```

## SR-4 — one read per link · breaker · pacing · «Thử lại các dòng lỗi» (R-6 / R-9, added 2026-10-25 after review pass 2 §5)

> Closes the pass-2 scope gap "R-6 / R-9: code ✅ · tests ✅ · E2E ❌" for the server path. Deployed images: `agentos-api-7476594886-5sfrx` (pass-2 retry fix + the backfill fix + the owner fix from the orchestrator) and the worker rolled with it. No product code changed by this step. No commit / push / stash. `AGENTOPS_DEV_AUTH` not touched.

**Files:** **new** `scripts/e2e/sheet_row_enrich_sr4.py` (307 LOC; in its own file because the scenarios file is already 374) · `sheet_row_enrich_e2e.py` (SR-4 in `SCENARIOS` + the doc table) · `mock_sites/posts.py` (a `checkpoint` page kind = a "security check" page with no data; `PostsSite.set_kind(ids, kind)` breaks and heals pages while the site runs). `teach_recorded_host.py` is unchanged: its record already carries `tab` + `started_at`, and `pace` is read from `edge_jobs.payload`.

**Sheet (12 rows, `posts.example.test`, profile `sample-post`):** rows 1–3 ok · rows 4 and 5 are the same post (row 5 = row 4's link + `#comments`, so dedupe also has to drop the fragment) · rows 6–8 `checkpoint` · rows 9–12 ok.

| Check | What it proves | Evidence (full-lane run) |
|---|---|---|
| SR-4.4 | (a) the duplicate link is read once and fans out | 7 jobs for 7 distinct links (rows 1–4, 6–8); the site saw the row-4 post **once**; the copy has rows 4 and 5 = `[184, 69]` both |
| SR-4.5 / 4.8 | (b) the breaker (K=3) stops after rows 6–8 | rows 9–12: **0** edge jobs, **0** site requests; their notes say "em tạm dừng vì nhiều dòng lỗi liên tiếp — chưa đọc dòng này"; rows 6–8 notes say "trang không có dữ liệu (bị chặn hoặc yêu cầu đăng nhập)" |
| SR-4.6 | exact counts | `run_ed14f5310368490d` `partially_failed`, summary `{ok 5, partial 0, failed 7, total 12}`, 24 s |
| SR-4.9 | the recovery card comes the same from both paths | the chat's end-of-run `error_recovery` and `GET /runs/{id}/summary`.recovery carry the same id `sheet_read:retry:run_ed14f5310368490d`; title "Em tạm dừng sau 3 dòng lỗi liên tiếp — trang có thể đang chặn hoặc cần đăng nhập"; `failed_rows` 7 |
| SR-4.6b | owner fix | `GET /workflows/wf_cdaca99be8de` → `worker_id = wk_834d47bdc52c` (non-null) |
| SR-4.10 | (c) pacing | every job payload has `pace {min_interval_ms 100, jitter_ms 100}` + `tab: "dedicated"`; the host recorded `tab: dedicated`; same-origin start gaps 1.98–3.02 s (≥ 100 ms) in run 1, 1.98–3.05 s in the retry |
| SR-4.11 | (e) the chip sent twice at once (one with the chat card's id + `of_turn` = the plan turn; one with the summary's id from another conversation) | both 200 with the **same** run `run_bcfb26457dbb4531`; first `run_status` card after 0.22 s and 0.23 s (< 10 s); `/healthz` polled 33× during the relay, max 0.01 s |
| SR-4.12 | (d) exactly one new run, on the previous copy | the workflow's runs = `[run_ed14…, run_bcfb…]` only; retry inputs = `tenants/fptshop/uploads/rty_0a5551e693460881/ban_sao_cap_nhat.xlsx` + `_map_only_rows = {trang_cua_tung_link_map: [r7…r13]}` |
| SR-4.13 | only the failed and paused rows dispatched | 7 jobs; site opens per row during the retry = rows 1–5: 0, rows 6–12: 1 each |
| SR-4.14 / 4.15 | final copy | retry `succeeded` `{ok 7, failed 0, total 7}`; downloaded copy: **all 12 rows** match the site data, rows 6–12 notes ✅; rows 1–5 are cell-for-cell identical to run 1's copy (numbers, note, stamp), so the input really was run 1's result copy |
| SR-4.16 | idempotent later | a third chip after the retry finished returns `run_bcfb26457dbb4531`, still 2 runs |

**Not stressed:** the pacing check is true but weak. The map hands the machine one row at a time (about 2 s per row), so gaps would clear 100 ms without a pacer. The host's per-origin `Pacer` is proven by its own tests (stage-4-client). The real-Chrome "own window, active tab untouched" check remains HUMAN (§6).

**Product finding during this step (fixed by the orchestrator, not here):** the api redeploy failed at init `migrate-db` with `ValueError: dictionary update sequence element #0 has length 15; 2 is required`. It came from `migrations/workflow_owner_backfill.py:249` (`dict(r)` over a tuple cursor) and was set off by the lane's page-read workflows being published with `worker_id NULL` (3 rows). The orchestrator fixed the backfill and made page-read activation go through `POST /teach/{id}/activate` with the caller's personal worker; SR-4.6b pins the second part.

**Real output:**
```
$ .venv/bin/python -u scripts/e2e/sheet_row_enrich_e2e.py --only SR-4; echo EXIT=$?
… S-1..S-3, SR-4.1 … SR-4.16 all PASS (run_ad713842190a4efd → retry run_e0358fe933d04be7; chips 0.16 s / 0.12 s)
21/21 checks passed
EXIT=0

$ .venv/bin/python -u scripts/e2e/sheet_row_enrich_e2e.py; echo EXIT=$?      # 12:35:42 → 12:47:01 (≈ 11 min 20 s)
SR-1: run_37a8257757fe41f8 succeeded 16 s {ok 2, partial 1, failed 0, total 3}
SR-2: run_4cbee0fe03b24fbf partially_failed {ok 197, partial 1, failed 2, total 200} 436 s, 2.18 s/row, 199 host jobs
SR-3: run_635ac2f93e444c88 failed, denied allowlist_miss ×3
SR-4: run_ed14f5310368490d partially_failed {ok 5, partial 0, failed 7, total 12} → retry run_bcfb26457dbb4531 succeeded;
      chip_a first 0.22 s, chip_b first 0.23 s, healthz max 0.01 s
50/50 checks passed
EXIT=0

$ .venv/bin/ruff check scripts/e2e/sheet_row_enrich_*.py scripts/e2e/mock_sites/posts.py   → All checks passed!
$ bash scripts/secret-scan.sh scripts/e2e/sheet_row_enrich_sr4.py scripts/e2e/sheet_row_enrich_e2e.py scripts/e2e/mock_sites/posts.py
BLOCK=0  WARN=0  INFO=0  CLEAN
```
Full logs (session scratchpad): `…/scratchpad/sr4-only.log`, `…/scratchpad/full-lane.log`. Commands: `--only SR-4` added to §7's list (`choices` now SR-1…SR-4).
