# ams-inc-12-1-aegis — G8 senior review, pass 5 (#2302)

> 2026-11-20 · CHỈ BÁO CÁO. Pass này chỉ ghi một file repo là file này. Không commit / push / `git add` / issue / MR,
> không gọi API ghi, không chạy `rebuild.sh`, không sửa pack / script / test / spec. Đột biến chạy **trong bộ nhớ**:
> pack W3 nạp bằng `load_pack_file` rồi thay chữ trên bản dict; mã nền tảng vá bằng plugin pytest (chỉ gán lại đúng
> hàm / lớp / hằng bị đột biến trong tiến trình test); `pis_partner.py` vá bằng plugin pytest. Không file repo nào bị ghi
> tạm. md5 pack W3 trước = sau: `534ad0c3c04dff24c2410c7ca8942420` (bản authoring `71d73ee0…` cũng không đổi).
> Phạm vi: diff đã stage của `wt-inc-12-1` so với `1317fcef` (81 file, +11812 / −748), trong đó có 7 file nền tảng
> mới của fix 6; `agentos-mcps/servers/ict-log-center` (F-103); aegis A `feat/ict-pis-read` (route `ict-pis-app-service`
> → server `ict-pis-read`); aegis B `feat/ict-log-pis-partner-calls` (phần thêm trên `2123fccf`).
> Coi là đã chấp nhận (không báo lại): mọi mục pass 4 đã ghi là chấp nhận, các AD của spec (đến AD-63), đánh đổi F-103
> trong AD-48 (`RefundTransaction` bị che; `Nguyen` và tên chữ thường nối `-` lọt), che thừa F-102 trong AD-39,
> 403 RSA ICT ở `s03a` / `s03b` mất chữ «HTTP 403» (ghi chú cuối AD-62), tech-debt OCR thô, W3 khác thiếu `actor_from`,
> test PG / EKS chưa chạy, va version W1 với `ci` (xử lý khi merge).

## Tổng số

| Mức | Số | Finding |
|---|---|---|
| P0 | 0 | — |
| P1 | 0 | — |
| P2 | 1 | F-120 |
| P3 | 0 | — |

F-100..F-104 đều **đóng**: mọi đột biến gỡ bản sửa đều đỏ (bảng dưới). Không thấy hồi quy runtime do fix 6. Mã
nền tảng mới đúng ở cả hai phía Temporal (đã probe qua failure converter **có codec triển khai**). Riêng F-120 là lỗ
test: hai dòng mang `upstream_code` trên đường thật (chỗ activity dựng `McpCallActivityError`, và `mask_content_echo`)
bị gỡ mà không test nào đỏ. Đây đúng là tầng mà golden và test ranh giới đi vòng qua, và cũng là tầng đã sinh F-101.

## F-100..F-104 → trạng thái

| # | Trạng thái | Bằng chứng (pass 5 tự chạy; `pass5/bin/mut_pack.py`, `mutplat.py`, `run_mutplat.sh`, `mut103_plugin.py`) |
|---|---|---|
| F-100 | **Đóng** | Đột biến `has_monitor` bỏ điều kiện `reassign` (trên bản pack trong bộ nhớ) ⇒ golden đỏ 1: `c121_manual_open_monitor_outside_team_no_read`. Đã soát thứ tự trên pack thật: `s00b_ticket_facts.depends_on` có `ib_fields_handoff`, bước này phụ thuộc `ib_fields_plan`, nên engine thật đọc `monitor_reassign` sau khi plan chạy xong (không có chuyện engine chạy song song làm `${…monitor_reassign?}` thành `None`). Điều kiện của `monitor_reassign` trong skill (`library-ams-intake.json`: ngoài `ams_monitors` và (`status_open` hoặc `monitor_ams_required`)) khớp guard của `ib_fields_handoff`, vì 2 dòng FADS INC-12.1 / 12.3 có `monitor_ams_required: false`. Vì vậy khi `reassign = 1` luôn có thẻ `fields_only`, không có lượt `no_monitor` nào mà thiếu thẻ gắn lại |
| F-101 | **Đóng** | Đột biến nền tảng chạy trên `test_ams_2302_inc121_pis_403` + `test_ams_2082_item_errors` (`--noconftest`): bỏ dòng chép mã ở `refused_for_item_actor` ⇒ đỏ · hook không ghi mã ⇒ đỏ · bỏ khoá khỏi `_BOUNDED` ⇒ đỏ · details của `McpCallActivityError` không mang mã ⇒ đỏ · `scrub_secrets` bỏ mã ⇒ đỏ · parser lấy cả `error.message` ⇒ đỏ · nới `UPSTREAM_CODE_RE` thành `^.{1,300}$` ⇒ đỏ · chép mã cho cả 403 của gateway ⇒ đỏ. Đột biến pack `s04b` chỉ đọc chữ lỗi: golden 0 đỏ (đúng dự kiến, golden đi đường `user`), nhưng **test ranh giới đỏ** (`assert 1 == 0` ở `not_found`). Hai đột biến **sống**: xem F-120. Probe `pass5/bin/probe_temporal.py`: hook thật → `refused_for_item_actor` thật → kwargs đúng như `mcp_call.py:420-422` → `encode_failure` / `decode_failure` với cả `DataConverter.default` và `build_data_converter()` (`SafeSizePayloadCodec`), bọc thành `ActivityError` như Temporal ⇒ `item_error_fields` ra `{reason: not_permitted, code: upstream_forbidden, upstream_code: PISCoreAPI:00404}`; mã khác (`PISCoreAPI:00500`) được giữ để làm nhãn lỗi; thân lỗi không có `code` thì không có khoá; message không chứa thân lỗi (có SĐT mẫu trong `message`) |
| F-102 | **Đóng** | Đột biến dùng lại bộ phân cách cũ (10 chỗ thay trong pack) ⇒ golden đỏ 1 (`c121_partner_phone_forms_masked`); bỏ dạng SĐT 2 nhóm ⇒ đỏ 1 (cùng case). Độ dài pattern: `ANY_RUN` 104, `LONE_GROUPS` 170 ký tự (dưới mức 200 của engine). Probe backtracking trên chuỗi 10000 ký tự (`1 1 …:1`, `1) …`, `1,1,…`, `(1/…`, `12.…`) ⇒ < 2 ms mỗi pattern |
| F-103 | **Đóng** | Plugin pytest trên `tests/test_pis_partner.py` (177 test): `_has_unknown_word` luôn False (trạng thái F-83) ⇒ đỏ 14 · bỏ `PARTNER_NAMES` ⇒ đỏ 2 · thêm âm tiết tên (`nguyen`, `thi`, `minh`, `khai`) vào allowlist ⇒ đỏ 5. Không âm tiết tên người Việt nào nằm trong `API_WORDS` / `PARTNER_NAMES` (đã đọc 46 + 10 từ). Mock AgentOS `ict-log-read.json` của `searchPisPartnerCallLogs` chỉ có path `/api/v1/transaction/process`. Path này qua `mask_segments` thật vẫn giữ nguyên, nên mock không lệch với service |
| F-104 | **Đóng** | Đột biến đưa «Bước 2.1» trở lại ⇒ golden đỏ 2 (`c121_missing_shop_and_order_code`, `c123_missing_order_code`). Quét toàn bộ chuỗi của `wf_ams_inc_12_1` trên pack (trừ `title` / `description` / `source_ref`) và các bảng có INC-12: 0 chỗ «Bước <số>» |

## Checklist §8 quy chuẩn (kiểm trên pack thật)

| Mục §8 | Trạng thái | Kiểm trên pack / golden |
|---|---|---|
| Issue + spec; claim | ✅ (không kiểm lại claim) | #2302, spec có AD-62 / AD-63 và dòng đồng bộ pass 4 + fix 6 (phần chưa stage của spec) |
| Khai 5 chỗ ở W1 (§2.4) | ✅ / lệch có chủ ý | Như pass 4. `pack_lint` W1: 0 finding cho `12_1`; còn đúng các finding có sẵn trên `ci` |
| Đọc bằng danh tính Monitor, không tự ghi Jira | ✅ / lệch có chủ ý | `mcp_server_strategies`: `ict-order-read` / `ict-pis-read` = `item_actor_sso`, `jira-*` = `skill_owner_secret` (AD-60). F-100 đóng: Monitor ngoài đội ⇒ 0 lời gọi tra. F-101 đóng: 403 «không có giao dịch» ra `pis_not_found` dưới `item_actor_sso` (test ranh giới) |
| Bảng kết luận là dữ liệu; mỗi kết luận một hướng (§3.1) | ✅ | Không đổi so với pass 4 |
| Handoff W1-02 §4.2 | ✅ / lệch có chủ ý | Không đổi. Ca Monitor ngoài đội chỉ có thẻ `fields_only`, không có thẻ kết luận |
| Handoff W1-04 §5.2 | ✅ / lệch có chủ ý | Không đổi |
| Câu phản hồi; lỗi hệ thống gửi Monitor | ✅ | F-104 đóng. `pis_not_found` lại trả lời requester ở runtime (F-101) |
| Nâng version; test pack + golden + luật + ranh giới | ✅ / ⚠ ranh giới chưa đủ | `wf_ams_inc_12_1` 2.0.0, `check_pack_versions --base 1317fcef` rc 0. Có test ranh giới, nhưng test này không đi qua activity và chuỗi except của hub: **F-120** |
| Test EKS so danh sách đỏ với ci | ❌ (ledger) | Chỉ offline |
| Sau merge: `seeding failed`; bộ ticket E2E | ❌ (ledger T-11) | T-11 đã có thêm 3 mục E2E của fix 6 |

## Finding mới

| # | Mức | Repo · file : dòng | Vấn đề | Kịch bản lỗi (đã chạy) | Sửa ở đâu · cách test |
|---|---|---|---|---|---|
| F-120 | **P2** (lỗ test trên đường của một fix P1; hiện runtime đúng) | AgentOS · `services/runtime/activities/mcp_call.py:420-422` (`raise McpCallActivityError(…, upstream_code=getattr(exc, "upstream_code", ""), …)`); `services/runtime/tools/mcp_file_input.py:184-187` (`mask_content_echo`, `upstream_code=exc.upstream_code`); test `services/tests/test_ams_2302_inc121_pis_403.py:171-187` (`_as_the_hub`), `:153-166` (`test_activity_error_*`) | F-101 sống được ở runtime là nhờ mã đi qua đủ 5 chỗ. Theo thứ tự: hook → chuỗi except của hub (`mcp_client_hub.py:442-446`: `mask_content_echo` → `scrub_secrets` → `refused_by_system` → `refused_for_item_actor` → `stale_sign_in_refusal`) → activity `mcp_call` dựng `McpCallActivityError` → Temporal → `item_error_fields`. Test ranh giới chỉ thay `GoldenMocks.run` rồi gọi thẳng `refused_for_item_actor`, nên **bỏ qua** chuỗi except thật của hub và activity. Test Temporal dựng tay `McpCallActivityError(upstream_code=…)`, nên không kiểm dòng 421. `test_mcp_call_activity` (PG, chạy ở EKS) không có test nào cho lỗi upstream có mã. Kết quả là dòng 421 và dòng 187 không được test nào giữ. Người sửa sau gỡ một kwarg (vd khi gộp dòng để giữ ngân sách 500 dòng: `mcp_call.py` đang 499, `mcp_client_hub.py` đang 500) thì F-101 quay lại y nguyên trên môi trường thật, trong khi golden, test ranh giới và gate EKS vẫn xanh. Ngoài ra, AD-62 (5) và báo cáo fix 6 ghi «`scrub_secrets` và `mask_content_echo` giữ trường này», nhưng bằng chứng chỉ có `test_scrub_keeps_the_code` | `MUT=F101_activity_raise_drops` (bỏ kwarg `upstream_code=` ở `mcp_call.py:421`) ⇒ **0 đỏ mới** (chỉ còn đỏ có sẵn `test_unusable_sign_in_parks_for_that_person`). `MUT=F101_echo_drops` (bỏ `upstream_code=` ở `mcp_file_input.py:187`) ⇒ **0 đỏ mới**. Cả hai mutant đều làm `report[].upstream_code` biến mất ở runtime; với dòng 421 là mọi lượt, với dòng 187 là lượt có file input bị upstream trích lại. Test ranh giới không đỏ vì không đi qua hai dòng này. Đối chiếu: 8 đột biến nền tảng khác đều đỏ (bảng F-101) | (1) **Activity, PG-free**: tách kwargs của chỗ raise thành một hàm thuần, vd `McpCallActivityError.from_hub(exc, shown, *, non_retryable)` ngay trong `mcp_call.py` (không tăng số dòng nếu thay luôn 3 dòng hiện tại), rồi thêm test: hook thật → `refused_for_item_actor` thật → `from_hub` → `encode_failure` / `decode_failure` với `build_data_converter()` → `item_error_fields`, ghim `upstream_code == PISCoreAPI:00404`. Đột biến bỏ kwarg phải đỏ. (2) **Activity, PG (EKS)**: thêm vào `test_mcp_call_activity.py` một test có `call_tool` (monkeypatch) ném `McpCallError` final có `upstream_code`, rồi assert `exc.value.details[0]["upstream_code"]`. (3) **Hub**: thay `_as_the_hub` bằng một test gọi `mcp_client_hub.call_tool` với `_dial` (monkeypatch) trả lỗi qua `tool_error_hook` thật, để đi hết chuỗi `mask_content_echo` → … → `stale_sign_in_refusal`. Cần 1 case có file input và upstream trích lại nội dung (phủ dòng 187), 1 case có upstream trích lại token (phủ `scrub_secrets`). (4) Sửa chữ AD-62 (5) / báo cáo fix 6 cho đúng phạm vi bằng chứng. Test: chạy lại `run_mutplat.sh` của pass 5, `F101_activity_raise_drops` và `F101_echo_drops` phải đỏ |

### Đã soát, không có finding

- **`upstream_code` có giới hạn chặt.** Regex `^[A-Za-z]{1,32}:[0-9]{5}$` được kiểm bằng `fullmatch` ở hai phía:
  parser (`mcp_aegis_result.py:136-155`) và `item_error_fields` (`workflow_step_policy.py:114-118`). Đuôi `\n`
  bị loại. Mã kiểu số bị loại. Mã chỉ lấy từ `code` / `error.code` của thân JSON sau `response:`, và phần đầu chữ lỗi
  phải đúng dạng `call failed, status: <n>`. Message, details và validationErrors không bao giờ được lấy (đột biến
  «lấy cả `error.message`» đỏ). 5 chữ số không đủ để thành SĐT hay dãy ≥ 9 số. Chuỗi chữ tối đa 32 ký tự chỉ lấy từ
  ô `code` của hệ thống. Câu lỗi cuối dưới `item_actor_sso` vẫn là câu trung tính #2082 (probe: không có thân lỗi,
  không có SĐT mẫu trong message).
- **#2082 và caller khác.** Câu trung tính, `final.code`, `reason`, `retryable` / `final`, lời chờ đăng nhập
  (`PersonSessionExpired` cho 401 và cho `token exchange failed`), câu R-4 cho 403 của gateway: không đổi. Gateway
  403 không mang mã (đột biến «chép cả cho gateway» đỏ). Strategy `user` / PAT / `skill_owner_secret`:
  `refused_for_item_actor` trả nguyên `exc`. `refused_by_system` của PAT dựng lỗi mới không mang mã, nhưng chữ lỗi PAT
  vẫn giữ thân upstream như trước. `stale_sign_in_refusal` chỉ áp cho gateway với `user`. Hai lớp con `PersonSessionExpired`
  và `PersonPatMissing` đều gọi `McpCallError.__init__`, nên truy cập thẳng `exc.upstream_code` ở `scrub_secrets` /
  `mask_content_echo` không gây `AttributeError`. Khi không có mã, details vẫn đúng `{"reason","code"}` (đã ghim bằng
  test, và khớp với probe).
- **Temporal.** Probe đi qua `encode_failure` / `decode_failure` với codec triển khai và bọc `ActivityError` thật ⇒
  khoá giữ nguyên. `item_error_fields` dùng `re` của stdlib, chạy được trong sandbox. Không có `workflow.patched` mới:
  lượt cũ khi replay chỉ có thêm khoá trong `report[]`, không đổi command. Cũng không pack đang chạy nào đọc khoá này,
  trừ `wf_ams_inc_12_1` 2.0.0, là bản chưa triển khai.
- **11 workflow khai `item_actor_sso`**: W2 `03_1` 2.5.0, `03_2` 2.4.0, `07_1` 2.1.0, `11_1` 2.0.3, `14_1` 2.0.3,
  `15_1` 1.10.1, `15_2` 2.2.4, `19_1` 2.1.0, `sr_22_1` 1.0.2, `sr_22_3` 1.2.4 (server `lc-*`, `vac-order-read`), và
  W3 `12_1`. Đã đọc mọi chỗ dùng `report` trong W2: chỉ có `map_value('error'|'reason'|'code'|'status', …)`, hoặc
  gắn nguyên `rep` vào hàng trung gian. Không biểu thức nào duyệt khoá hay so bằng cả dict. Khoá mới, nếu có, là mã có
  giới hạn. Kết luận và hướng đi của W2 không đổi.
- **Các module test khác có chạm hàm đã đổi** (ngoài danh sách fix 6): `test_chat_run_public_error` 21, `test_s3_w2_inc211_rsa_product`
  21, `test_mcp_wire` 39, `test_mcp_aegis_transport` 18, `test_for_each_item_cause` 4, `test_mcp_call_approval_audit` 2,
  `test_ext_t13_a_bindings` 3, `test_mcp_file_input` (pytest) xanh. Đỏ trong `test_mcp_soft_read` (3) và
  `test_ext_t13_a_guard` (1) là do `NerUnavailableError` (máy không có NER), không liên quan đến fix 6. Phần cần PG
  được bỏ qua.
- **Mock / aegis.** Mock `ict-pis-read.json` trả `$tool_error` dạng aegis, có `error.code PISCoreAPI:00404`
  (2 order), nên E2E trên EKS với mock cũng đi được đường `upstream_code`. Aegis A không dùng `upstreamErrors:
  status-only`, nên thân ABP tới được hook (tools.yaml ghi rõ cách đọc `error.code`). Rủi ro còn lại là Higress cắt
  thân lỗi dài, khi đó parser ra `""`. Rủi ro này thuộc mục E2E T-11 đã ghi ở AD-62, không báo lại.
- **Nhãn lỗi PIS dưới `item_actor_sso` khi 403 không có mã** (`err_label` ⇒ «không có quyền đọc»): cùng loại với ghi
  chú 403 của RSA ICT cuối AD-62, nên coi là đã chấp nhận và không báo lại.

## Lệnh đã chạy

`PY=~/.cache/ams-usecase-aegis/venv/bin/python`, `D=~/.cache/ams-usecase-aegis/inc-12-1-scripts`, `S` = scratchpad `pass5/`.

1. Trạng thái trước của 4 checkout (nhánh, HEAD, md5 của `git status --short`, `git diff --cached --stat`,
   `git diff --stat`) và md5 hai bản pack W3 ⇒ `S/before.txt`. wt: 81 file stage; chưa stage có từ trước pass này:
   `docs/specs/ams-inc-12-1-aegis.html` (đồng bộ pass 4 + fix 6) và `ams-inc-12-1-aegis-g8-pass4.md` (1 dòng F-102
   viết lại).
2. `plainrun` trên `test_ams_2302_inc121_pis_403` 22/0, `test_s1_w3_golden` 24/0, `test_ams_2302_inc121_monitor` 6/0,
   `test_s1_w3_pack` 2/0 (+2 cần fixture), `test_ams_2082_item_errors` 10/6 (6 đỏ do plainrun không chạy fixture, giống
   fix 6). `pytest --noconftest` cho 2082 + pis_403: 1 đỏ có sẵn (`test_unusable_sign_in_parks_for_that_person`, chữ
   «đăng xuất» mà #2207 đã bỏ).
3. `$PY $D/score121.py …/wf_ams_inc_12_1.jsonl S/out_main` ⇒ exit 0, `passed True`, 63 case, `decision_strict 1.0,
   decision_lenient 1.0, evidence_rate 1.0, unapproved_writes 0, pii_hits 0, http_5xx 0, case_errors 0`, 0 dòng
   «PII GROUPED DIGITS». `…_broken.jsonl` ⇒ rc 1.
4. `$PY scripts/pack_lint.py` W3 ⇒ `OK (0 finding(s))`. W1 ⇒ 0 finding cho `12_1` (còn các finding có sẵn trên `ci`).
   `$PY scripts/check_pack_versions.py --base 1317fcef` ⇒ rc 0.
5. `git diff --cached --name-only 1317fcef -- '*.py' | xargs uvx ruff@0.8.6 check` ⇒ `All checks passed!`;
   `bash scripts/lint-guardrails.sh --staged` ⇒ `ALL CLEAN`; `bash scripts/secret-scan.sh --staged` ⇒ `BLOCK=0 WARN=0
   INFO=0 CLEAN`. Dòng thêm (đã stage và chưa stage) so với `1317fcef`: dãy ≥ 9 chữ số ⇒ 0; SĐT theo luật F-102
   (ngoặc, `/`, `,`, 2 nhóm) ⇒ 0.
6. Đột biến pack trong bộ nhớ `S/bin/mut_pack.py` (golden chính): F100_reassign_ignored đỏ 1 · F101_s04b_text_only đỏ 0
   (golden) · F102_old_separators đỏ 1 · F102_no_two_group_phone đỏ 1 · F104_step_number_back đỏ 2. md5 pack trước =
   sau `534ad0c3…`. Test ranh giới với `MUT=F101_s04b_text_only_pack` (plugin thay `load_pack`) ⇒ đỏ; không đột biến ⇒
   xanh (45 s).
7. Đột biến nền tảng trong bộ nhớ `S/bin/run_mutplat.sh "not boundary" test_ams_2302_inc121_pis_403.py
   test_ams_2082_item_errors.py`: đỏ ở 8 đột biến (bảng F-101). **Sống** 2: `F101_activity_raise_drops`, `F101_echo_drops` (F-120).
8. `S/bin/probe_temporal.py`: 4 thân lỗi × 2 converter (mặc định, `build_data_converter()`) ⇒ như bảng F-101.
9. Test khác chạm hàm đã đổi: xem «Đã soát».
10. agentos-mcps: `uv run --frozen ruff check servers/ict-log-center` ⇒ `All checks passed!`; `uv run --frozen pytest
    servers/ict-log-center -q` ⇒ **353 passed**. Đột biến F-103 bằng `S/bin/mut103_plugin.py` (3 đột biến, đều đỏ).
    Probe `mask_segments` trên path mock của AgentOS.
11. aegis A `kong-routes`: `build.py lint` ⇒ `lint: 32 API(s), 152 tool(s), 1 existing MCP server(s), ok`;
    `ict_pis_read_test.py`, `data_class_test.py`, `upstream_errors_test.py` ⇒ OK. aegis B: diff trên `2123fccf`
    4 file (+217 / −2), `build.py lint` ⇒ `lint: 31 API(s), 149 tool(s), 1 existing MCP server(s), ok`; có
    `AGENTOS_MCPS_OPENAPI=…/openapi.json`: `ict_log_pis_partner_calls_test.py`, `log_center_multi_chain_test.py`,
    `ict_log_errors_test.py` ⇒ OK.
12. Dọn: đã xoá `S/out_main`, `S/out_broken`, `S/out_mut`. Scratchpad `pass5/` còn khoảng 230 KB (script, `before.txt`,
    `after.txt`, kết quả đột biến).
13. Trạng thái sau: chạy lại lệnh 1 ⇒ `S/after.txt`, rồi `diff before.txt after.txt`. Ở `wt-inc-12-1`, chỉ md5 của
    `git status --short` đổi, do có thêm `?? docs/_handoff/ams-inc-12-1-aegis-g8-pass5.md` (báo cáo này). HEAD,
    nhánh, `--cached --stat`, `--stat` của cả 4 checkout và md5 hai bản pack giống hệt.

Chưa chạy: test PG / EKS, E2E T-11, `compare_tests.sh` với `ci` (đĩa còn khoảng 3 GB; các module ngoài danh sách fix 6
chỉ chạy trên nhánh, và mọi đỏ đã truy ra nguyên nhân môi trường).
