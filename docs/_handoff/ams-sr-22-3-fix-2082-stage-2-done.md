# ams-sr-22-3-fix-2082 — Stage 2 done (agent P, SR-22.3 pack)

> Orchestrator: `docs/_handoff/ams-sr-22-3-fix-2082.md` · reads `…-stage-1-done.md` (`report[].reason` / `.code`)
> · Issue #2082 · branch `fix/2082-ams-sr-22-3-aegis`. No commit, no push, no stash. Runtime files of stage 1 untouched.

## Files changed (stage 2)

| File | Change |
|---|---|
| `packs/authoring/ams-w2-order-payment-investigation.json` | `wf_ams_sr_22_3` 1.0.0 → **1.1.0** (P1–P4, below) + one `_comment` line (#2082) |
| `packs/ams-w2-order-payment-investigation.json` | finished through the ONE finish path (`_dwf_finish_support.finished_text`), only `wf_ams_sr_22_3` + `_comment` spliced **in place** (workflow order kept) |
| `packs/drafts/…` | **unchanged** (no binding changed) |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_22_3.jsonl` | 11 cases kept (expectations changed only where the brief changes behaviour) + 3 new cases + 4 more pins per case |
| `…/wf_ams_sr_22_3_broken.jsonl` | rebuilt from the new case d (only the deliberate `check_id` break left) |
| `tools/mcp_mock/fixtures/lc-rsa-order-read.json` | ADD-only: `…2207` = `{"$tool_error": "call failed, status: 504, …"}` + 1 `_comment` line. `…2209` (RSA 403) unchanged |
| `services/tests/_golden_fake_engine.py` | **generic, +4 lines**: `_for_each` now fills `report[].reason/.code` from `workflow_step_policy.item_error_fields(exc)` and passes `fields=` to `step_for_each.collect` — exactly what the real `run_items` does since stage 1. Every golden of every pack goes through it (pytest set below: no change in any other golden) |
| `services/tests/test_ams_2082_sr223_errors.py` | **new**, 16 tests, 242 LOC |
| `services/tests/test_ams_2077_sr223_pack.py` | pins only: version 1.1.0; the "item failure is reported" test reads `item_status` / `read_failed` instead of `error` / `read_error` (317 LOC) |
| `docs/integrations/*` | **not changed**: both generators re-run to the scratchpad give byte-identical html + xlsx |

## Classification table (order read `s01a`, pack data in `s01b_order_facts`)

Inputs: `${s01a_get_order_history.report.0.status?|reason?|code?}` — `report.0.error` is no longer bound anywhere in the workflow (#1916, test).

| `report[0]` | Facts | Outcome |
|---|---|---|
| status `succeeded`, answer has `orderCode` | `order_found 1` | as 1.0.0 (invoice read, rules) |
| status `succeeded`, no `orderCode` | `order_found 0` | **`order_not_found`**, neutral sentence, hand-off W1-02 Bước 8 |
| `failed`, `reason not_permitted` **and** `code upstream_forbidden` (RSA's own 403) | `rsa_refused 1` | **`order_not_found`**, neutral sentence, hand-off |
| `failed`, `reason http` (aegis 504 / 5xx) | `lookup_failed 1`, `failure_text` "lỗi kết nối" | **degraded**, no conclusion, no hand-off, no image |
| `failed`, `reason timeout` | "hết thời gian chờ" | degraded |
| `failed`, `reason not_permitted` + `code forbidden` / no code, `auth`, `policy`, `sso_required`, `sso_relogin` | "bị từ chối" | degraded |
| `failed`, no reason (non-MCP failure / older worker) or any other reason | "lỗi tra cứu" | degraded |
| stale company sign-in | — | no row: the run parks (stage 1, runtime) |

Invoice read `s02a` (`s02b_invoice_facts`): ANY item status other than `succeeded` ⇒ `read_failed 1` ⇒ degraded with
"Chưa đọc được hoá đơn điện tử của đơn <code> trên RSA (<words>) …" — never `einvoice_not_read` (even RSA's 403).

**Degrade mechanics (same as the no-Monitor path):** `s02b.ready = 1` iff the order lookup did not fail and the invoice read
did not fail. `s02c_check_table`, `s03a_detect`, `s03b_conclusion` guard on `ready == 1`; `s03c_evidence` on
`order_found == 1 and ready == 1`; `s03d` / `s03e` already skip without a conclusion. `s02c` declares
`degrade_when_skipped` with `unless: can_conclude != 1` (the no-Monitor skip keeps its own single reason) and two
cases:
- order: `Chưa tra được đơn <code> trên RSA (<failure_text>) — chưa kết luận, chưa chuyển WF-W1-02; chạy lại sau.`
- invoice: `Chưa đọc được hoá đơn điện tử của đơn <code> trên RSA (<failure_text>) — chưa kết luận, chưa chuyển WF-W1-02; chạy lại sau.`

No `recheck` flag (as the no-Monitor declaration). Open point for B: a "kiểm lại" button may suit a 504.

## P2 regex (`s00b.asks_who`, 127 chars ≤ 200)

```
(?i)(?:(?-i:\bai\b)|\b(?:NV|nhân viên|user|tài khoản|người)\s+nào\b)[^.?\n]{0,40}?(?:thêm|sửa|xuất|huỷ|hủy|điều chỉnh|cập nhật)
```
- `ai` is matched lower-case only (`(?-i:…)`): the old regex matched `[AI TEST]` + "xuất" and "log cấp phát" (the use
  case's own title) — that is how TADS-66986 got the "Truy vết" sentence. Both are dropped.
- Not matched: TADS-66986's description, "[AI TEST] SR-22.3 Check log cấp phát hóa đơn điện tử", "số hoá đơn 123".
  Matched: "user nào thêm MST công ty vào HĐ", "NV nào sửa sai tên đơn vị mua", "Nhân viên nào đã sửa …", "ai đã huỷ …",
  "ai hủy HĐ" (test, real `derive_column` op).

## P3 / P4

- `order_not_found` rule reason: "Bước 8: RSA không trả đơn (không có đơn hoặc đơn không được xem) — AMS kiểm lại mã đơn
  trên ticket rồi hỏi lại Requester"; order sentence "RSA không trả đơn <code> (không có đơn hoặc đơn không được xem) —
  chưa kiểm được giờ tạo / hoàn tất và hoá đơn điện tử."; result label "RSA không trả đơn". No Monitor, no grant, no
  error text, no "lỗi tra cứu".
- Evidence "Ghi chú": `''` except a preview (`invoiceFormType 1` ⇒ "bản xem trước, chưa phải HĐ chính thức — AMS xem
  HĐĐT của đơn trên RSA") and/or a code with no meaning ("mã chưa có nghĩa ở cột <Hình thức|Trạng thái|Tính chất> — AMS
  xem trên RSA"). The reduced answer (…2202) now has an empty note (its sentence in the ticket note is unchanged).

## Golden — `wf_ams_sr_22_3.jsonl`, 14 cases, all strict

| Case | Order | Result | Changed vs 1.0.0 |
|---|---|---|---|
| a_missing_info, a2_bad_code_no_monitor | — / 9900122 | missing_info | +pins only |
| b_order_not_found | …2209 RSA 403 | order_not_found, neutral note | reason + note (no quoted error) |
| c, d, g, j | …2206 / …2201 / …2201 / …2204 | as before | frame "Ghi chú" `''` (was "HĐ chính thức") |
| e_einvoice_not_read_reduced | …2202 | einvoice_not_read | "Ghi chú" `''` |
| f_einvoice_not_read_preview | …2203 | einvoice_not_read | "Ghi chú" = preview sentence |
| h_unknown_status_code | …2205 | einvoice_issued | "Ghi chú" = unknown-code sentence |
| i_no_monitor | …2201 | degraded (Monitor) | none |
| **k_order_read_504** | **…2207** | **degraded** "(lỗi kết nối)", 1 order call, 0 invoice, no conclusion / image / hand-off | new |
| **l_who_not_asked_tads66986_wording** | …2201 | einvoice_issued, `asks_who 0`, no "Truy vết" | new |
| **m_who_asked_user_added_tax_code** | …2201 | einvoice_issued, `asks_who 1` | new |

Expectation diff on the 11 old cases (regenerated then compared): exactly the rows above, nothing else.
New pins on every case: `s01b.rsa_refused`, `lookup_failed`, `failure_text`, `s02b.ready`.

**Gateway `forbidden` is not in the golden:** a gateway refusal is a transport 403, not a tool error, and the
mock fixture format (`$tool_error`) can only express an upstream status (403 ⇒ `upstream_forbidden`). Adding a
gateway-refusal mechanism to the mock/fake engine would be a new mechanism outside this brief, so it is covered in
`test_ams_2082_sr223_errors` by running the compiled workflow on the fake engine with `GoldenMocks.run` raising the
hub's `McpCallError(reason="not_permitted", code="forbidden")` (plus http, timeout, auth, no-code, non-MCP, and three
invoice-read failures). An invoice failure is not in the golden either (`lc-rsa-order-invoice-read.json` is not in this
stage's write list); it is covered the same way.

## Red on revert (each revert applied to the finished pack / fake engine, the file run, then restored, md5 checked)

| Revert | Red in `test_ams_2082_sr223_errors.py` |
|---|---|
| P1a `rsa_refused` ignores reason/code | 7 (6 order-failure params + golden 504) |
| P1b degrade gate removed (guards back to `can_conclude`) | 11 (order ×6, invoice ×3, 504, bounded-fields) |
| P2 old `asks_who` regex | 2 |
| P3 old `order_not_found` reason | 1 |
| P4 old `grid_note` | 1 |
| fake engine without `fields=` | 8 (incl. both RSA-403 tests) |

## Gate outputs

```
golden wf_ams_sr_22_3.jsonl        rc 0 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
golden wf_ams_sr_22_3_broken.jsonl rc 1 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 0.975, "decision_strict": 0.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
```
(runner = `run_golden(golden, out, compile_workflows(load_pack_file(W2), "long_chau"), tenant="long_chau")`.)

- **Overlay script idempotent:** authoring md5 `22ed2c98…` on both runs. **Finish idempotent:** finished md5
  `978460b6…` on both runs. `finished() == file` for SR-22.3: `test_the_finished_workflow_is_the_draft_plus_the_overlay` passes.
- **`scripts/check_pack_versions.py --base origin/ci packs/ams-w2-order-payment-investigation.json`: rc 0.**
- **pack_lint** (`scripts/pack_lint.py packs/*.json --json`): branch 2 findings = clean `origin/ci` 2 findings, same set
  (0 new, 0 gone); the 16 SyntaxWarnings are emitted identically on base.
- **Offline pytest** (`--noconftest -o addopts='' -n 8`) on 94 files: every test file that uses the golden fake engine or
  a workflow golden (all packs), `test_mcp_mock_*`, `test_s3_w2_*`, `test_ams_20*` (incl. stage 1's
  `test_ams_2082_item_errors`, the new file, `test_ams_2077_sr223_{pack,routing}`), `test_check_pack_versions`,
  `test_mcp_{tool_contracts,requirements}_doc`, `test_pack_golden_lane`, `test_dwf_debt_generator`, `test_dwf_pack_lint`.
  Branch: `47 failed, 2480 passed, 24 skipped, 29 errors`; clean `origin/ci` worktree (92 files existing there):
  `47 failed, 2448 passed, 24 skipped, 29 errors`. **Failing lists identical** (76 = 76, `comm` empty both ways). Reds are
  pre-existing (PG fixtures under `--noconftest`; `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay`
  shop_value drift, …). Scratch worktree removed.
- New file: 16 passed. `test_ams_2077_sr223_pack.py`: 16 passed.
- `ruff check` on the 3 touched/new Python files: All checks passed.
- `bash scripts/secret-scan.sh <8 touched files>`: `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Not verified

- PG tests and EKS (as stage 1: no ECR permission / PG offline). Temporal: the `report[].reason/.code` round trip is
  stage 1's test; here only the fake engine (same `collect` + `item_error_fields`).
- Real CI: the actual reason/code an aegis 504 gives on CI (stage 1 says `http`, no code) and that `degrade_when_skipped.unless`
  + cases render as expected on the real engine (same `run_terminal` code as the fake engine, not run on Temporal here).
- The real TADS-66986 summary text (assumed "[AI TEST] … log cấp phát …"; both summary and description are tested).
- The rendered PNG with an empty "Ghi chú" column.
- Spec §Design / §Tasks and issue #2082 not edited (orchestrator owns them). Decision for B: `recheck` on the lookup-failure degrade.
