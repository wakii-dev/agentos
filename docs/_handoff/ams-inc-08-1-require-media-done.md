# INC-08.1 bắt buộc ticket có ảnh/clip — done (chưa commit), 2026-11-09

Spec: `docs/specs/ams-inc-08-1-aegis.html` (bản nháp 6, R-14, AD-46…AD-49, T-24, OQ-16 đã chốt, OQ-17, Pass 8 + Pass 9).
Nhánh `fix/inc-08-1-require-media` (từ `origin/ci` 3a75dcc8). Không commit, không push.

**Quyết định của owner (OQ-16 = B, 2026-11-09):** INC-08.1 giữ CHỈ ĐỌC (L1, OQ-4). Đọc ticket bằng PAT Jira của người chạy qua
`jira-requester-read`; **không** comment xin ảnh, không thẻ duyệt, không ghi Jira. Bản làm trước đó (đọc bằng `jira-confluence` +
comment sau thẻ duyệt) đã bỏ hoàn toàn; `grep s00c` trên mọi pack: 0 kết quả.

## Cái gì chạy

`s00a_jira_get_issue` (đọc ticket) → `s00b_media_check` (`has_media`) → `s01a_get_order_by_order_code` (guard `has_media`) → … như 1.5.2.
Không có ảnh/clip ⇒ `s01a` bị bỏ qua, kéo theo toàn bộ chuỗi tới `s03d_handoff` (guard của chúng đọc đầu ra bước trước), lượt `degraded`
với đúng một lý do. Có ⇒ y hệt 1.5.2. Workflow 1.6.0 (origin/ci: 1.5.2).

## Vì sao trước đây "bị bộ sinh chặn" (cụ thể) và cách sửa ở tầng bộ sinh/dữ liệu

Brief nói pack "đã có workflow/skill gọi `jira-requester-read`". Thực tế không: server chỉ được **bước suy input** `issue_type`
(`x-agentos-derive`, `workflow_inputs.read_servers`) dùng; không có bước nào gọi, thư viện không có skill cho nó. Ba chỗ chặn:

1. **Thư viện:** không skill nào có `mcp_server: jira-requester-read` ⇒ thêm `mcp_jira_requester_read_jira_get_issue@1.0.0` vào
   `library-atlassian-aegis.json` (pack_version 1.7.1 → **1.8.0**), nhân từ `mcp_jira_jira_get_issue@1.0.2` (cùng hợp đồng `jira_get_issue`,
   test có sẵn đối chiếu byte-for-byte fixture hai server). Quy ước `skill_id = mcp_<server>_<tool>` và `library_key = mcp:<server>.<tool>`
   được `test_atlassian_aegis_library_defs` ép.
2. **Bộ sinh (finish):** `_pack_from_template_finish._servers` ném `FinishError("read server(s) [...] are also called by a step")` khi
   server khai ở `read_servers` cũng do một bước gọi (đã tái hiện bằng mã của `origin/ci` trên draft mới). Ngoài ra bước gọi server
   sinh entry mặc định `skill_owner_secret` (danh tính sai, `runner_pat` mới đúng). Sửa: **một server, một danh tính** — server có trong
   `read_servers` giữ danh tính khai báo (token_strategy, transport, base_url, credential_*), tool = hợp (bước ∪ derive), mức = mức của tool.
   `_pack_from_template_build._servers(records, declared)` và `_pack_from_template_finish._servers` (bỏ `clash`).
3. **Binding:** `docs/specs/_tools/dwf-tool-bindings.json` thêm `INC-08.1#0` (`tools: jira-requester-read.jira_get_issue`,
   `after: column_derive media_check`). Hai bước đầu của draft **do chính bộ sinh dựng** từ binding này trên một hàng mẫu
   (`_steps` của `_pack_from_template_build`, workbook nằm ngoài repo) rồi dán vào draft: id, skill_ref, title, `source_ref` khớp;
   các bước `s01b…s03c` dựng cùng cách ra **giống hệt** draft hiện có (kiểm bằng so sánh), nên cách dựng hàng mẫu đáng tin.

Không ảnh hưởng pack khác: chạy bộ sinh cũ (`git archive` của origin/ci) và mới trên mọi draft ⇒ cùng quan hệ với bản đã commit ở
14 pack (W2 đổi có chủ ý; W1 và W6 đã lệch sẵn ở cả hai).

## Bước và guard

| Id | Skill | Guard | Ghi chú |
|---|---|---|---|
| `s00a_jira_get_issue` | `mcp_jira_requester_read_jira_get_issue@1.0.0` (đọc, L0) | — | `issue_key = ${issue_key}`, server `jira-requester-read` (aegis `jira`, `runner_pat`) |
| `s00b_media_check` | `column_derive@1.0.1` | — | `rows = [{ticket_attachments: ${s00a_jira_get_issue.attachments?}}]`; `has_media = any([regex_match(cell_text(map_value('filename', a, '')), '(?i)\.(jpe?g\|png\|heic\|webp\|mp4\|mov)$') for a in (col['ticket_attachments'] or []) if a])` |
| `s01a_get_order_by_order_code` | (như cũ) | `s00b_media_check.rows_derived.0.has_media` | `depends_on [s00b_media_check]`; `degrade_when_skipped.cases[0] = {when: not has_media, reason: "Ticket chưa có ảnh/clip đính kèm — chưa tra RSA ICT cho đơn ${order_code}. AMS xin Requester đính kèm ảnh hoặc clip lỗi (jpg, png, heic, webp, mp4, mov) vào ticket rồi chạy lại."}` (+ `reason` dự phòng không có `${…}`) |
| `s01b_payment_summary` | (như cũ) | (như cũ) | thêm `degrade_when_skipped.unless = "not s00b_media_check.rows_derived.0.has_media"` để không ghi thêm "Không tìm thấy đơn" |

`cases` bắt buộc để `${order_code}` được thay: `run_terminal.degrade_causes` chỉ render `cases[].reason`, không render `reason` thường
(có sẵn từ trước: `s01f` ra `…${order_code}…` nguyên chữ — chưa sửa, cần issue `kind::bug P3`).

## Credential (mục 4 của brief)

Cổng publish `mcp_credential` (`mcp_credentials_resolve.missing_credentials`) chỉ tính usage của server `skill_owner_secret`. INC-08.1
nay chỉ gọi `ict-order-read` (`user`) và `jira-requester-read` (`runner_pat`) ⇒ **không** đổi gì so với origin/ci: đã khôi phục
`USER_TOKEN_ONLY = {INC08, SR021}` (diff của `test_s3_w2_pack.py` không còn dòng nào về nó) và `jira-confluence.allow_tools` về
`['jira_add_comment', 'jira_get_attachment']` (khớp từng byte `mcp_servers` của origin/ci cho hai server liên quan). Test mới ép:
mọi lời gọi MCP của workflow là đọc, không bước approval, usage = `{jira-requester-read, ict-order-read}`, strategy = `{runner_pat, user}`.
Hệ quả vận hành duy nhất: **người chạy cần PAT Jira của chính họ** (như bước suy `issue_type`); không có ⇒ `s00a` lỗi rõ ràng (fail-loud,
không đoán "chưa có ảnh"). Chưa kiểm với aegis/Jira thật.

## File đổi (`git diff origin/ci --stat`: 16 file sửa + 2 file mới)

| File | Việc |
|---|---|
| `scripts/_pack_from_template_build.py`, `scripts/_pack_from_template_finish.py` | server khai ở `read_servers` giữ danh tính khi một bước gọi nó; bỏ `clash` |
| `docs/specs/_tools/dwf-tool-bindings.json` | + `INC-08.1#0` |
| `services/runtime/workforce_seed/packs/library-atlassian-aegis.json` | + `mcp_jira_requester_read_jira_get_issue@1.0.0`, pack_version 1.8.0 |
| `…/packs/drafts/ams-w2-order-payment-investigation.json` | + `s00a`, `s00b` (do bộ sinh dựng), `s01a.depends_on [s00b]` |
| `…/packs/authoring/ams-w2-order-payment-investigation.json` | giá trị tác giả của `s00a`/`s00b`; guard + `cases` của `s01a`; `unless` của `s01b`; `data_classes` + `ticket_attachment`; `data_purpose` (chỉ đọc); version **1.6.0**; một dòng `_comment` |
| `…/packs/ams-w2-order-payment-investigation.json` | thành phẩm sinh lại qua `finish()` (xem dưới) |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_08_1.jsonl` (+ `_broken`) | dựng lại từ origin/ci: ticket mock `jira-requester-read` cho 12 ca cũ, 5 ca mới; `users.approver` như cũ |
| `services/tests/test_s3_w2_inc08_media.py` (mới) | rule 17 tên tệp qua engine, guard, lý do một câu, chỉ đọc/không credential chủ, 4 lần revert |
| `services/tests/test_s3_w2_golden.py`, `test_s3_w2_pack.py` | `_OneAnswer`/`_ticket`, `INC08_NO_MEDIA`, bước/ref/lời gọi mới, version 1.6.0 |
| `services/tests/test_atlassian_aegis_library_defs.py`, `test_project_role_groups.py` | server mới + pack_version 1.8.0 |
| `services/tests/test_s1d_finish.py`, `test_dwf_pack_from_template.py` | hành vi mới của bộ sinh (thay phép thử "bị từ chối") |
| `docs/specs/ams-inc-08-1-aegis.html` | thiết kế sau quyết định (bỏ phần comment), OQ-16 đã chốt, Pass 9 nối thêm (Pass 8 giữ làm lịch sử) |
| `docs/_handoff/ams-inc-08-1-require-media-done.md` | file này |

Không đổi: W1-02 và mọi workflow khác (so canonical JSON), `jira-confluence` allow_tools, `infra/`, mock fixture.

## Kết quả chạy (máy không có EKS/PG)

Gói Python test có sẵn ở `…\scratchpad\deps` (`PYTHONPATH`); không `pip install`.

| Cổng | Lệnh | Kết quả |
|---|---|---|
| ruff | `python -m ruff check` trên 9 file `.py` sửa/mới (tests + 2 script) | All checks passed |
| pack lint | `python scripts/pack_lint.py <w2 pack>` (và `library-atlassian-aegis.json`) | 0 finding cả hai |
| version | `python scripts/check_pack_versions.py --base origin/ci <w2 pack>` (và library) | rc 0 cả hai |
| sinh lại byte-stable | `finish()` ghi 3 lần liên tiếp | SHA-256 không đổi |
| `s00c` | grep trong `packs/*.json` + `packs/*/*.json` | 0 kết quả |
| pytest cổng | `python -m pytest --noconftest -q -p no:cacheprovider -o addopts='' services/tests/test_s3_w2_inc08_media.py …golden.py …inc08_texts.py …w2_pack.py` | **142 passed, 1 skipped, 1 failed (có sẵn), 2 errors (cần PG)** |
| golden | trong đó `test_the_golden_passes_every_r8_gate[wf_ams_inc_08_1-fptshop]`, `…broken…` | 17 ca strict 1.0, evidence 1.0, 0 ghi; broken exit 1 |
| thư viện/bộ sinh | `test_atlassian_aegis_library_defs`, `test_project_role_groups`, `test_s1d_finish`, `test_dwf_pack_from_template` | 176 passed; 7 failed + 2 errors **trùng từng tên với origin/ci** |
| 15 file pack liên quan | handoff_only_inputs, pack_catalog_reseed, pack_golden_lane, r3_slots, s1e, w2_sr021, wl_orders, chat_run_followup, ict_sales, aegis_server_key, w3/w4/w5/w6 pack, worker_pack_schema | 13 failed + 7 errors, **danh sách trùng từng tên với origin/ci** (origin/ci: 271 passed) |
| git | `git diff origin/ci --stat` | 16 file sửa (bảng trên) + 2 file mới; không file lạ |
| secret scan | `bash scripts/secret-scan.sh` trên các file đổi | BLOCK 0 / WARN 0 |

"origin/ci" ở các so sánh = `git archive HEAD` (HEAD = origin/ci 3a75dcc8) giải nén ra thư mục tạm (đã xoá), chạy cùng lệnh.

**Đỏ có sẵn trên origin/ci (không phải do thay đổi này):** `test_the_finished_pack_is_the_draft_plus_the_overlay` (pack thành phẩm các pack lệch bộ
sinh: input handoff-only `shop_value` của overlay W6 chưa lan ra 13 workflow W2…), `test_s1d_finish` ×3, `test_handoff_only_inputs` ×2,
`test_pack_golden_lane::test_inc08_plan…` (đòi pack_version "1.2.0"), `test_fifteen_drafts_cover_every_template_row`,
`test_generator_code_names_no_use_case`, `test_mcp_tool_contracts_doc::test_build_is_deterministic…` và các test cần PG. Nên có issue
`kind::tech-debt` cho nhóm "pack thành phẩm lệch bộ sinh".

**Không chạy được:** 2 test PG của `test_s3_w2_pack.py` (cài/publish; giữ nguyên như origin/ci), lane `pack_goldens`/EKS, Temporal, aegis/Jira thật
(PAT người chạy), `test_the_draft_is_reproducible_from_the_template` (cần workbook, skip), review G8 độc lập.

## Cách sinh pack thành phẩm (không có workbook)

Nạp mọi `drafts/*.json`, gọi `pack_from_template.finished(packs, library)` (overlay → `finish` → `derive_dispatch` → `widen_contracts` →
`check_markers`), lấy pack W2, bỏ đúng 13 mục `shop_value` mà bản commit không có, `dump()`, ghi CRLF như working tree. Sinh lại đầy đủ sẽ thêm
`shop_value` vào 13 workflow W2 (phải tăng version từng cái) — ngoài phạm vi "chỉ `wf_ams_inc_08_1`". Mọi bước chạy qua mã bộ sinh, không sửa
tay file thành phẩm.

## Còn mở

- **OQ-17 (workbook):** cần thêm dòng INC-08.1 `TT 0`, chữ "Đọc ticket Jira: tệp đính kèm", hệ thống Jira. Không có dòng đó, với workbook thật
  `check_coverage` báo binding `INC-08.1#0` mồ côi và lần sinh lại sẽ làm mất hai bước đầu.
- Tài liệu sinh từ binding/pack (`docs/specs/mcp-enabler.html`, `docs/integrations/mcp-requirements.xlsx`, `docs/integrations/mcp-tool-contracts.html`)
  chưa sinh lại: cần workbook, hoặc đã lệch sẵn trên `ci` (`mcp-tool-contracts.html`: lệnh `python docs/integrations/_tools/build_mcp_tool_contracts.py`,
  sinh lại đổi ~2,8 nghìn dòng do thứ tự khối).
- Hai quan sát có sẵn, chưa sửa (cần issue): `reason` thường không thay `${…}` (`s01f`, `reason` dự phòng của `s01b`); bước đọc ticket kéo cả
  mô tả/comment vào blackboard của lượt (chỉ `attachments[].filename` được dùng).

## Lệnh chạy lại

```
python -m ruff check services/tests/test_s3_w2_golden.py services/tests/test_s3_w2_pack.py services/tests/test_s3_w2_inc08_media.py scripts/_pack_from_template_build.py scripts/_pack_from_template_finish.py
python scripts/pack_lint.py services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json
python scripts/check_pack_versions.py --base origin/ci services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json
python -m pytest --noconftest -q -p no:cacheprovider -o addopts='' services/tests/test_s3_w2_inc08_media.py services/tests/test_s3_w2_golden.py services/tests/test_s3_w2_inc08_texts.py services/tests/test_s3_w2_pack.py
```
