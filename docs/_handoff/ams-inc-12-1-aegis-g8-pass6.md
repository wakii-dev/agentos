# ams-inc-12-1-aegis — G8 senior review, pass 6 (#2302)

> 2026-11-20 · CHỈ BÁO CÁO. Pass này chỉ ghi một file repo là file này. Không commit / push / `git add` / issue / MR,
> không gọi API ghi, không chạy `rebuild.sh`, không sửa mã / test / pack / script / spec. Đột biến chạy trên **bản sao**
> `scratchpad/pass6/copy/` (rsync `services/` + `pyproject.toml`, bỏ `ui-v2` / `bff` / `edge-gateway`); script
> `pass6/bin/mut6.py` thay đúng một chỗ (assert đúng 1 lần xuất hiện), chạy test, trả file về rồi assert md5 sau = trước.
> Không file repo nào bị ghi tạm.
> Phạm vi chính: phần đổi từ pass 5 — `services/tests/test_ams_2302_inc121_upstream_code_path.py` (mới), test PG thêm
> vào `services/tests/test_mcp_call_activity.py`, phần spec của fix 7. Phụ: rà lại toàn diff đã stage so với `1317fcef`
> (85 file, +12357 / −748), agentos-mcps `servers/ict-log-center`, aegis A `feat/ict-pis-read`, aegis B
> `feat/ict-log-pis-partner-calls` (phần trên `2123fccf`).
> Coi là đã chấp nhận (không báo lại): mọi mục pass 4 và pass 5 ghi là chấp nhận; lỗ phạm vi 300 / 256 ký tự của
> `mask_content_echo` ghi ở AD-62 (5) (có từ AD-34, tech-debt P3); test PG / EKS và E2E chưa chạy; va version W1 với `ci`.

## Tổng số

| Mức | Số | Finding |
|---|---|---|
| P0 | 0 | — |
| P1 | 0 | — |
| P2 | 0 | — |
| P3 | 2 | F-130, F-131 |

F-120 **đóng**: 11 đột biến trên đường `upstream_code` (gồm 2 đột biến từng sống ở pass 5) đều đỏ với module mới. Mã
nền tảng byte-identical với trạng thái pass 5. Hai finding P3 đều là độ chính xác của chữ / double trong test, không
đổi hành vi runtime, không làm F-101 có thể quay lại mà không bị bắt.

## F-120 → trạng thái

| # | Trạng thái | Bằng chứng (pass 6 tự chạy) |
|---|---|---|
| F-120 | **Đóng** | `mut6.py` trên bản sao, chạy `test_ams_2302_inc121_upstream_code_path.py` (`--noconftest`): M1 bỏ kwarg `upstream_code=` ở chỗ activity raise ⇒ đỏ 3/3 · M1b `upstream_code=""` ⇒ đỏ 3/3 · M2 `mask_content_echo` không giữ trường ⇒ đỏ 1 (`…_echoed_file…`) · M3 `scrub_secrets` không giữ ⇒ đỏ 1 (`…_echoed_token…`) · M4 hub bỏ qua `mask_content_echo` ⇒ đỏ 1 · M5 hub bỏ qua `scrub_secrets` ⇒ đỏ 1 · M6 `refused_for_item_actor` không chép mã ⇒ đỏ 3 · M7 hook không ghi mã ⇒ đỏ 3 · M8 details của `McpCallActivityError` không có khoá ⇒ đỏ 3 · M9 bỏ khoá khỏi `_BOUNDED` ⇒ đỏ 3 · M10 hook parse mã trên chữ đã cắt (`text[:40]`) ⇒ đỏ 3. Không đột biến: xanh 3/3. md5 từng file bị đột biến (bản sao) sau = trước: `mcp_call.py c1891579…`, `mcp_file_input.py 70b767ef…`, `mcp_credentials_call.py 69daec56…`, `mcp_client_hub.py eb863194…`, `mcp_item_actor_sso.py f80f6e1d…`, `mcp_aegis_result.py d3b72684…`, `workflow_step_policy.py 935292f6…` (đúng bằng md5 file repo) |

## Trả lời các câu hỏi của pass

| Câu hỏi | Kết luận | Bằng chứng |
|---|---|---|
| Test mới có đi thật activity → hub → chuỗi except → converter Temporal → `item_error_fields`? | **Có** | Đã đọc `mcp_call.py:240,373,384-422`, `mcp_client_hub.py:276-345,400-446`, `mcp_wire.py:431-445`. Activity import `call_tool` trong thân hàm (monkeypatch không chạm tới); `_dial` nhánh `transport == "aegis"` dựng `tool_error_hook` thật rồi gọi `mcp_wire.call_tool` qua thuộc tính module (chỗ duy nhất bị thay); fake trả `isError` vào `mcp_wire.tool_output` **thật** với `qualified=name`, đúng như `mcp_wire.call_tool:445`. Chuỗi except chạy thật theo thứ tự `mask_content_echo` → `scrub_secrets` → `refused_by_system` → `refused_for_item_actor` → `stale_sign_in_refusal`; activity raise thật; `encode_failure` / `decode_failure` với `build_data_converter()`, bọc `activity_failure_info` như Temporal; `item_error_fields` thật. M6..M10 (các chặng trước activity) đều đỏ ⇒ test thật sự đi qua các chặng đó |
| Double có trung thực (chỉ PG và socket)? | **Gần đúng; 1 lệch nhỏ (F-131)** | Bị thay: `resolve_tool_policy` / `with_usage_strategy`, `system_of` / `system_label`, `zone_lookup`, `gating_approval`, `acting_identity`, `activity_audit`, ledger `store` (đều là đọc / ghi PG); `_resolve_token` (credential, docstring có khai; `CallIdentity(kind="user", sub=Monitor, token=…)` đúng shape `item_actor_sso_identity`, `mcp_item_actor_sso.py:66`); `mcp_wire.call_tool` (socket). Lệch: `resolve_file_inputs` bị thay **cả hàm** và schema `img` không khai `format` tệp, nên logic thật của AD-34 (dò trường tệp, `deepcopy`) không nằm trên đường test (F-131) |
| Có bắt được F-101 quay lại? | **Có** | Mọi cách làm mất mã ở 7 file nền tảng (M1..M10) đều đỏ; test ghim cả `item_error_fields(decoded) == {reason, code, upstream_code}` lẫn `non_retryable`, và chữ lỗi / lỗi sau decode / `cause` không chứa `PISCoreAPI` hay message của hệ thống |
| Tất định (không mạng, thời gian, thứ tự)? | **Có** | Plugin `pass6/bin/nonet_plugin.py` chặn `socket.connect` / `connect_ex` / `getaddrinfo` / `create_connection`: 0 lần thử mạng. Chạy 2 lần thứ tự xuôi + 2 lần đảo ngược + từng test riêng: 3/3 (hoặc 1/1) xanh mọi lần. 403 có `retryable=False` ⇒ `_dial` không vào `asyncio.sleep(_backoff)`. Fixture không autouse, `monkeypatch` trả lại mọi thay đổi; `answers` là list mới mỗi test; không đọc giờ hệ thống trong assert. `asyncio.run` trong test sync là mẫu sẵn có (334 module test dùng) |
| Test PG có đúng khi chạy trên EKS? | **Có (đọc mã, chưa chạy)** | Theo đúng khuôn `test_upstream_error_text_is_redacted_before_it_becomes_the_step_error` cùng file: fixture `seeded` (PG thật), monkeypatch `mcp_client_hub.call_tool` (activity import trong thân hàm ⇒ bị thay đúng chỗ). `err.final = True` đúng như `mcp_person_pat._final:207-211` ⇒ `call_is_final` ⇒ `non_retryable`. `park_if_person_wait` trả `None` cho lỗi không phải `PersonPatMissing` / `PersonSessionExpired`. Đột biến M1 làm `details[0]` thiếu khoá ⇒ test này đỏ (suy từ `McpCallActivityError.__init__:70-75`). Ở máy: plainrun bỏ qua (cần `pg_store`) |
| Mã nền tảng byte-identical với pass 5? | **Có** | `git diff --cached 1317fcef -- 'services/runtime/*.py'` > `pass6/platform_py.diff` ⇒ md5 `a46b43c01835ab7990ab3c3de8dc8b14`, `cmp` với `pass5/platform.diff` (pass 5 lưu đúng 7 file này) ⇒ **IDENTICAL**. md5 4 file của `fix7/md5_before.txt` khớp hiện tại. Pack W3 `534ad0c3…`, bản authoring `71d73ee0…` như pass 5. Ngân sách: `mcp_call.py` 499, `mcp_client_hub.py` 500 (không đổi) |

## Finding mới

| # | Mức | File : dòng | Vấn đề / kịch bản lỗi | Đề xuất sửa · test |
|---|---|---|---|---|
| F-130 | **P3** (chữ spec / handoff sai số, không đổi hành vi) | `docs/specs/ams-inc-12-1-aegis.html` AD-62 (5) «Lưu ý phạm vi …»; `docs/_handoff/ams-inc-12-1-aegis-g8-fix7-agentos.md` mục «Phát hiện khi viết test» và «Quyết định cho spec» 1 | Câu «nhánh echo … chỉ chạy khi nội dung tệp bắt đầu trong khoảng **44 ký tự đầu của thân lỗi**». Trong cùng AD-62, «thân lỗi» là thân JSON sau `response:` («thân lỗi có `code` / `error.code`»). Tính lại (`pass6`, Python): hook giữ `text[:300]`, tiền tố `call failed, status: 403, response: ` dài 36, `_CONTENT_ECHO` cần ≥ 256 ký tự liền ⇒ base64 phải bắt đầu ở vị trí ≤ 8 của **thân JSON** (≤ 44 của **chữ lỗi**). Offset 0..8 bắt được, 9+ không. Người đọc theo câu hiện tại sẽ ước lượng cửa sổ rộng gấp ~5 lần thật, và đánh giá sai mức lộ của tech-debt P3 đã ghi. Thêm: test `…_echoed_file…` dùng `{"img":"` (offset 8) nên run sau khi cắt dài **đúng 256**, nằm sát ngưỡng; spy `masked == [True]` làm test đỏ (không xanh câm) nếu ngưỡng / tiền tố đổi, nên không phải lỗ test | Sửa chữ thành «… khi nội dung tệp bắt đầu trong 8 ký tự đầu của thân JSON (vị trí ≤ 44 của chữ lỗi, sau tiền tố 36 ký tự)». Ghi trong docstring test rằng fixture cố ý ở sát ngưỡng 256 và spy giữ điều kiện tiên quyết. Kiểm: đọc lại AD-62 (5); không cần test mới |
| F-131 | **P3** (double rộng hơn khai báo; không lỗ phủ toàn bộ vì PG suite giữ) | `services/tests/test_ams_2302_inc121_upstream_code_path.py:9-11` (docstring «Doubles: only the PG reads …, the credential … and the socket»), `:50-56` (`POLICY.input_schema` khai `img` là `string` trơn), `:92-95` (thay cả `mcp_client_hub.resolve_file_inputs`) | Test thay **toàn bộ** `resolve_file_inputs` bằng lambda luôn trả bản sao có `img`, trong khi schema không khai `format: CONTENT_FORMAT` + `x-agentos-max-bytes`. Với schema này, hàm thật trả nguyên `arguments` (không trường tệp) ⇒ `wire is arguments` ⇒ nhánh echo không bao giờ chạy trên môi trường thật. Hệ quả: case «upstream trích lại tệp» dựng một cấu hình mà runtime không sinh ra, và phần AD-34 trên đường (dò trường tệp, `deepcopy`, liên kết với điều kiện `wire is arguments` của `mask_content_echo`) không được chạy. Đột biến M11 (`wire = arguments` thay `copy.deepcopy(arguments)` ở `mcp_file_input.py:156`) ⇒ module fix 7 **xanh**. M11 vẫn bị `test_mcp_file_input.py:140` (`arguments == _args()`, cần PG, chạy trên EKS) giữ, nên chỉ là độ trung thực của double so với điều docstring tuyên bố, không phải lỗ phủ | Khai `img` đúng như contract thật: `{"type": "string", "format": mcp_file_input.CONTENT_FORMAT, mcp_file_input.MAX_BYTES_KEY: 4096}`; bỏ double `resolve_file_inputs`, chỉ thay hai cửa PG / object store `mcp_file_input._read` (trả bytes) và `mcp_file_input._audit` (no-op). Đã thử trên bản sao (`copy/services/tests/test_pass6_realfile_probe.py`, đã xoá): **3/3 xanh**; M2 ⇒ đỏ 1, M4 ⇒ đỏ 1, M11 ⇒ **đỏ 1** (module gốc: xanh). Cập nhật docstring cho khớp danh sách double |

### Đã soát, không có finding

- **Spec fix 7.** Changelog thêm dòng pass 5 + fix 7; AD-62 «Why not caught before» thêm F-120; AD-62 (5) thêm bằng
  chứng + lưu ý phạm vi (chỉ sai số ở F-130); T-10 ghi pass 5 / fix 7 / pass 6 đang chạy; Reviewer Log thêm **Pass 11**
  (append-only, Pass 9 / 10 giữ nguyên). Các con số trong spec (3 test, đỏ 3/3, 1, 1, 1, 499/500) khớp kết quả pass 6.
- **Test PG mới** đi đúng khuôn của file, không thêm fixture mới, không đụng thứ tự / dữ liệu của test khác
  (`seeded` cô lập theo clone mỗi test của harness).
- **Kích thước / lint.** Module mới 183 dòng, `test_mcp_call_activity.py` 321 (< 800). ruff sạch.
- **Diff toàn nhánh (phụ).** So với pass 5, đổi đúng 4 file stage mới / sửa (module test mới, `test_mcp_call_activity.py`,
  `g8-fix7-agentos.md`, `g8-pass5.md`) và spec (trước là phần chưa stage, nay đã stage). Không còn phần chưa stage. Mã
  nền tảng, pack, golden (`score121` như pass 5) không đổi. Danh sách 85 file stage không có file lạ (`.env`, secret,
  output tạm). Không thấy P0–P3 nào khác mà pass 1–5 bỏ sót trong phần này.
- **agentos-mcps / aegis.** HEAD, nhánh, md5 `git status --short`, `--cached --stat` của 3 checkout giống hệt
  `pass5/after.txt` ⇒ không đổi từ pass 5; gate chạy lại đều xanh (dưới).

## Lệnh đã chạy

`PY=~/.cache/ams-usecase-aegis/venv/bin/python`, `D=~/.cache/ams-usecase-aegis/inc-12-1-scripts`, `S` = scratchpad `pass6/`.

1. Trạng thái trước của 4 checkout + md5 hai bản pack W3 ⇒ `S/before.txt`; `diff` với `pass5/after.txt`: chỉ dòng
   `wt-inc-12-1` đổi (81 → 85 file stage; không còn phần chưa stage). agentos-mcps, aegis A, aegis B giống hệt.
2. Nền tảng: `git diff --cached 1317fcef -- 'services/runtime/*.py'` ⇒ `cmp` với `pass5/platform.diff` ⇒ IDENTICAL
   (md5 `a46b43c0…`). md5 7 file nền tảng + pack W3 ghi ở bảng F-120.
3. `plainrun`: `test_ams_2302_inc121_upstream_code_path` 3/0 · `test_mcp_call_activity` 4/0 (+14 cần `pg_store`) ·
   `test_ams_2302_inc121_pis_403` 22/0 · `test_ams_2302_inc121_monitor` 6/0 · `test_s1_w3_pack` 2/0 (+2 cần fixture) ·
   `test_s1_w3_golden` 24/0 · `test_ams_2082_item_errors` 10/6 (6 đỏ có sẵn do plainrun không chạy fixture, đúng danh
   sách fix 7) · `test_mcp_wire` 39/0 · `test_mcp_aegis_transport` 18/0 (+26) · `test_for_each_item_cause` 4/0.
   `pytest --noconftest` 2082 + pis_403 + module mới (`-k "not boundary"`): 39 passed, 1 đỏ có sẵn
   (`test_unusable_sign_in_parks_for_that_person`, như pass 5).
4. Tất định: `nonet_plugin.py` (chặn mạng, `REVERSE=1` đảo thứ tự) ⇒ 4 lượt module + 3 lượt từng test: xanh, 0 lần thử mạng.
5. `$PY $D/score121.py …/wf_ams_inc_12_1.jsonl S/out_main` ⇒ rc 0, `passed True`, `decision_strict 1.0,
   decision_lenient 1.0, evidence_rate 1.0, unapproved_writes 0, pii_hits 0, http_5xx 0, case_errors 0,
   cases_not_run 0`. `…_broken.jsonl` ⇒ rc 1.
6. `pack_lint` W3 ⇒ `OK (0 finding(s))`; W1 ⇒ 4 finding có sẵn trên `ci` (handoff `voucher_code` / `shop_value`), 0 cho
   `12_1`. `check_pack_versions --base 1317fcef` ⇒ rc 0 (4 cảnh báo không chặn #2068 về `ams_w3_conclusions`, như trước).
7. `git diff --cached --name-only --diff-filter=AM 1317fcef -- '*.py' | xargs uvx ruff@0.8.6 check` ⇒ `All checks
   passed!`; `lint-guardrails.sh --staged` ⇒ `ALL CLEAN`; `secret-scan.sh --staged` ⇒ `BLOCK=0 WARN=0 INFO=0 CLEAN`;
   dòng thêm: dãy ≥ 9 chữ số ⇒ 0, SĐT VN ⇒ 0.
8. Đột biến `S/bin/mut6.py` trên `S/copy`: M1..M10 (module mới) đều đỏ; M2 / M4 / M11 trên module mới + bản thử F-131.
9. agentos-mcps: `uv run --frozen ruff check servers/ict-log-center` ⇒ `All checks passed!`; `uv run --frozen pytest
   servers/ict-log-center -q` ⇒ **353 passed**.
10. aegis A `kong-routes` (`PYTHONDONTWRITEBYTECODE=1`, `uv run -q --no-project --with pyyaml python …`):
    `scripts/build.py lint` ⇒ `lint: 32 API(s), 152 tool(s), 1 existing MCP server(s), ok`; `ict_pis_read_test.py`,
    `data_class_test.py`, `upstream_errors_test.py` ⇒ OK. aegis B: `git diff --stat 2123fccf` 4 file (+217 / −2),
    lint ⇒ `lint: 31 API(s), 149 tool(s), 1 existing MCP server(s), ok`; với `AGENTOS_MCPS_OPENAPI=…/openapi.json`:
    `ict_log_pis_partner_calls_test.py`, `log_center_multi_chain_test.py`, `ict_log_errors_test.py` ⇒ OK.
11. Dọn: đã xoá `S/copy` (≈ 63 MB, gồm bản thử F-131), `S/out_main`, `S/out_broken`, `S/spec.txt`, các file diff tạm.
    Còn `S/bin/` (`mut6.py`, `nonet_plugin.py`), `S/before.txt`, `S/after.txt`, `S/score*.txt`, `S/cpv.txt`.
12. Trạng thái sau ⇒ `S/after.txt`; `diff before.txt after.txt`: chỉ md5 `git status --short` của `wt-inc-12-1` đổi do
    thêm `?? docs/_handoff/ams-inc-12-1-aegis-g8-pass6.md` (báo cáo này); mọi thứ khác giống hệt.

Chưa chạy: test PG / EKS (gồm `test_mcp_call_activity::test_a_system_error_code_rides_the_step_error_details`), E2E
T-11, `compare_tests.sh` với `ci` (tuỳ chọn; fix 7 đã chạy cho 6 module, đỏ mới 0; pass 6 không đổi mã nên bỏ qua).
