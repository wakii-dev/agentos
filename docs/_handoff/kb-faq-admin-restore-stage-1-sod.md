# kb-faq-admin-restore — Stage 1 · agent `sod` · T-7 (R-9, U-2, OQ-1 = (b))

> "4 mắt" (`assert_four_eyes`) is now per-step policy DATA: `sod_mode = 'no_self_edit'`,
> default `off` (= v2), switched in the Portal "Chuỗi duyệt" tab, every change audited.
> Nothing committed (orchestrator commits).

## Files changed

| File | Change |
|---|---|
| `services/runtime/migrations/kb_sod_self_edit.py` | **NEW.** Owns the widened vocabulary `SOD_MODES = (off, no_prev_actor, no_self_edit)` + `SOD_NO_SELF_EDIT`. Lock-free `schema_complete` (named CHECK exists AND its `pg_get_constraintdef` admits every mode); `apply_postgres` = DROP + ADD `kb_approval_stage_sod_mode_chk` in ONE transaction; self-skips without the table. |
| `services/runtime/migrations/__init__.py` | import + `_apply_kb_sod_self_edit_postgres(conn)` registered LAST in `_apply_all` (after `kb_retire_status`). 469 LOC. |
| `services/runtime/knowledge/approval_chain.py` | `SOD_MODES` now imported from `kb_sod_self_edit` (API validation + `vocabularies()` follow automatically); `assert_four_eyes` returns unless `stage.sod_mode == 'no_self_edit'`; docstrings; `SOD_NO_SELF_EDIT` exported. `no_prev_actor` untouched. |
| `services/runtime/knowledge/faq_approval.py` | re-export `SOD_NO_SELF_EDIT` only. Callers at `approve` (~294) and `approve_document` (~333) unchanged — the gate reads the stage they already pass. |
| `services/api/routes_kb_approval.py` | docstring only: the three modes, their 403 codes, the vocabulary owner, the audit path. 395 LOC (≤ 400). No code change needed (see "audit path"). |
| `services/tests/test_kb_approval_chain_category.py` | +4 tests (R-9 section) + vocabulary assertions moved to the new owner. 777 LOC (≤ 800). |
| `services/ui-v2/src/lib/kbApprovalTypes.ts` | `KbApprovalSodMode = "off" \| "no_prev_actor" \| "no_self_edit"` + doc. |
| `services/ui-v2/src/components/kb/StageSodSelect.tsx` | **NEW** sub-component (64 LOC): `<select>` per tenant-owned row, options = backend `sod_modes`, VN labels, `aria-label`, semantic tokens, TanStack `useMutation` → `kbFaqApi.patchApprovalStage(id, {sod_mode})`, refetch on settle, inline VN error; shared row = read-only label. |
| `services/ui-v2/src/components/kb/ApprovalStagesTab.tsx` | on/off toggle button removed; column "Khác người" → "Tách người duyệt" rendering `StageSodSelect`. 255 LOC. |
| `services/ui-v2/src/components/kb/ApprovalStagesTab.test.tsx` | **NEW** vitest (4 tests). |

`test_kb_faq_approval.py` NOT edited: it is at 796/800 LOC (TD-0523). The HR-seed-flow tests live in
`test_kb_approval_chain_category.py` and reuse its `seeded`/`_client`/`_faq` helpers by import (the
pattern `test_kb_faq_lifecycle_doors.py` already uses).

## Audit path used (spec §Verification "chưa kiểm" resolved)

The spec said only `logger.info` exists. **Wrong — verified in code:** every stage create/patch already
goes `routes_kb_approval` → `_kb_faq_http.stage_written` → `_audit_stage_write` →
`get_store().audit(event_type="kb.approval_stage.write", actor, tenant_id, payload={id, stage_key, role,
ord, status, granularity, sod_mode, category_id})` → `audit_events` (`services/runtime/store.py:818`), the
same v3 admin-write trail `routes_rbac` uses. So a `sod_mode` change is audited with no new code; the new
test `test_switching_four_eyes_is_an_audited_admin_write` pins it (two writes → two rows, actor, tenant,
`no_self_edit` then `off` in the payload). No new audit table.

## Contract / shape

- `kb_approval_stage.sod_mode` CHECK: `sod_mode IN ('off','no_prev_actor','no_self_edit')` (verified on
  the scratch DB: `CHECK ((sod_mode = ANY (ARRAY['off'::text, 'no_prev_actor'::text, 'no_self_edit'::text])))`).
- `POST /kb/approval/stages` / `PATCH /kb/approval/stages/{id}`: `sod_mode: str` (max_length 20, unchanged;
  `no_self_edit` = 12 chars) validated by `_kb_approval_db._validate` against `approval_chain.SOD_MODES`;
  unknown value → 422 `VALIDATION_ERROR` (tested). Response row carries `sod_mode`.
- `GET /kb/approval/stages` → `sod_modes: ["off","no_prev_actor","no_self_edit"]` (tested).
- Verdicts (`POST /kb/approval/faq/{id}/approve`, `POST /kb/approval/documents/{id}/approve`):
  step `off`/`no_prev_actor` → editor may pass it on (200); step `no_self_edit` and actor == `kb_faq.edited_by`
  → 403 `{"error":"FORBIDDEN_SELF_APPROVAL","message_vi":…}` (envelope unchanged).
- FE: `KbApprovalSodMode` widened; selector reads `sod_modes` from the list response (no FE copy of the vocabulary).

## Exit gate — real output

```
$ AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest \
    services/tests/test_kb_faq_approval.py services/tests/test_kb_approval_chain_category.py -n 0 -q
FAILED services/tests/test_kb_approval_chain_category.py::test_the_stage_admin_surface_is_gated_by_kb_admin
1 failed, 67 passed, 1 warning in 18.79s
```
The 1 failure is **pre-existing**: reproduced identically on a clean `origin/ci` worktree (`8eb87ff`,
`tmp/wt-base-sod`, removed after): `assert 500 == 403` — the isolated test app has no `AppException`
handler, so `PERMISSION_DENIED` surfaces as 500. Not caused by this branch (proposed TD below).

New R-9 tests (all green): `test_hr_can_edit_step_edits_then_sends_on_when_four_eyes_is_off`,
`test_no_self_edit_step_refuses_the_editor_and_lets_another_person_decide`,
`test_switching_four_eyes_is_an_audited_admin_write`, `test_the_sod_self_edit_migration_widens_the_check_idempotently`.
**Red-when-removed checked:** removing the `sod_mode` gate in `assert_four_eyes` turns
`test_hr_can_edit_step_edits_then_sends_on_when_four_eyes_is_off` red (1 failed, 3 passed); restored.

Migration twice (`python -m services.runtime.migrate`, DSN via `AGENTOS_DB_MIGRATE_URL`/`AGENTOS_DB_URL` =
fresh scratch DB `agentos_sod_scratch` on **5434**, dropped afterwards):
```
run 1 exit=0
  INFO services.runtime.migrations.kb_sod_self_edit kb_sod_self_edit: kb_approval_stage.sod_mode admits off, no_prev_actor, no_self_edit (R-9)
  INFO agentos.migrate migrate: OK — schema up to date (version=unknown)
run 2 exit=0          (no kb_sod_self_edit line → probe complete, no ALTER)
  INFO agentos.migrate migrate: OK — schema up to date (version=unknown)
```
Also green: `test_migration_registry_split.py` + `test_kb_v2_port_schema.py` (registry snapshot filters to
known steps, so the appended step does not break it).

FE:
```
$ cd services/ui-v2 && npm run check:fe   → exit=0 (eslint --max-warnings=0, fe-tokens violations=0, tsc, tsc e2e)
$ npx vitest run src/components/kb        → Test Files 30 passed (30) · Tests 270 passed (270)
```
`ruff check` on the changed .py: All checks passed. `bash scripts/secret-scan.sh <10 changed/new files>`:
`BLOCK=0 WARN=0 INFO=0 CLEAN`.

## ⚠️ Needed OUTSIDE my file list (not edited — orchestrator please assign)

1. **`services/tests/test_kb_faq_lifecycle_doors.py::test_the_author_cannot_approve_their_own_faq_whatever_their_role`
   is now RED by design** (it pinned the old always-on rule; with default `off` the author's approve is 200).
   Fix = make the step opt in, then keep every assertion. Suggested patch at the top of the test body:
   ```python
   with kb_connection() as conn, conn.cursor() as cur:   # R-9: four-eyes is per-step data
       cur.execute("UPDATE kb_approval_stage SET sod_mode = 'no_self_edit' WHERE tenant_id IS NULL")
       conn.commit()
   ```
   and rename to `test_at_a_no_self_edit_step_the_author_cannot_approve_their_own_faq`.
2. **Contract**: `contracts/openapi/agentos-core.yaml` line ~8165 `enum: ['off', no_prev_actor]` and ~8320
   `description: 'off | no_prev_actor'` must gain `no_self_edit`, then `make contracts-gen` (regenerates
   `contracts/generated/{python,ts}`); ~3626 prose can mention `no_self_edit` → `FORBIDDEN_SELF_APPROVAL`.
   Not done here (file not in my list); `make contracts-check` will flag the drift until it is.
3. `FaqApprovalBar.test.tsx:73` mocks `sod_modes: ["off","no_prev_actor"]` — still type-valid, cosmetic only.

## Autonomous decisions

- **AD-sod-1 Modes are mutually exclusive** (one column, one value): `no_self_edit` does not also imply
  `no_prev_actor`. Keeps `no_prev_actor` semantics byte-identical (brief) and needs no new column.
- **AD-sod-2 Vocabulary owner = new migration.** Wave 3 (not in my list) still installs its 2-value CHECK on a
  fresh DB by name; `kb_sod_self_edit` then widens it once. `approval_chain` imports the widened tuple, so the
  API and `vocabularies()` follow without touching `_kb_approval_db.py`.
- **AD-sod-3 No route code change:** validation and audit already flow through `_kb_approval_db._validate`
  and `_kb_faq_http.stage_written`; adding a second audit call would double-write.
- **AD-sod-4 HR-seed tests placed in `test_kb_approval_chain_category.py`** because `test_kb_faq_approval.py`
  is at 796/800 LOC; switching the step is done through the real admin `POST /kb/approval/stages` (tenant
  override of the shared `draft-review` row), not by direct SQL.
- **AD-sod-5 Selector options come from the API (`sod_modes`)**; if the stored value were missing from the list
  it is still shown (no silent re-mapping).

## User-guide paragraphs (orchestrator applies)

**VN — `docs/guide/user-guide.html`, mục Quản trị kho văn bản › tab "Chuỗi duyệt":**
> Cột **"Tách người duyệt"** đặt quy tắc phân tách nhiệm vụ cho TỪNG bước, bằng một ô chọn ba giá trị:
> **Không yêu cầu** (mặc định, giống bản cũ — người ở bước được sửa có thể sửa câu hỏi rồi gửi tiếp luôn);
> **Phải khác người bước trước** (ai đã gửi/duyệt FAQ ở bước liền trước thì không được quyết ở bước này);
> **Người soạn/sửa không tự gửi tiếp** (quy tắc "4 mắt": ai đã soạn hoặc sửa nội dung FAQ thì không được tự
> gửi tiếp ở bước này — hệ thống báo "không thể duyệt nội dung do chính mình soạn/sửa", cần một người khác
> duyệt). Đổi giá trị có hiệu lực ngay, không cần phát hành lại, và mỗi lần đổi đều được ghi vào nhật ký quản
> trị (ai đổi, lúc nào, giá trị mới). Bước dùng chung chỉ hiện quy tắc ở dạng chữ; muốn đổi cho riêng đơn vị
> thì thêm bước cùng mã ở biểu mẫu phía trên.

**EN — `docs/guide/agentops-user-guide.html`, Knowledge base admin › "Approval chain" tab:**
> The **"Separation of approvers"** column sets the separation-of-duties rule for EACH step with a
> three-value selector: **Not required** (default, same as the previous version — a person at an editable
> step may correct a question and send it on); **Must differ from the previous step** (whoever sent or
> approved the FAQ at the step right before may not decide this one); **Author/editor may not send it on**
> (the "four-eyes" rule: whoever wrote or edited the FAQ content cannot pass it forward at this step — the
> system answers that you cannot approve content you wrote or edited, and another person must approve it).
> A change takes effect immediately with no release, and every change is recorded in the admin audit log
> (who, when, the new value). Shared steps show the rule as read-only text; to change it for your unit, add a
> step with the same key in the form above.

## Proposed TD entries (orchestrator assigns TD-13xx)

| Sev | Area | Description | Proposed fix |
|---|---|---|---|
| P2 | test | `test_kb_approval_chain_category.py::test_the_stage_admin_surface_is_gated_by_kb_admin` red on clean `origin/ci` (`8eb87ff`): isolated FastAPI app lacks the `AppException` handler → `PERMISSION_DENIED` = 500 not 403. | Register the app's exception handlers in the test `_client` factory (or use the shared app factory). |
| P3 | api | `kb.approval_stage.write` audit payload records only the NEW `sod_mode`, not the previous value; "who switched four-eyes off" needs two rows to reconstruct. | Include `before` fields for patched keys in `_audit_stage_write`. |
| P3 | migrations | `sod_mode` CHECK now has two writers (`kb_governance_wave3` 2 values → `kb_sod_self_edit` widens), against the kb-v2-port "one final writer per CHECK" principle. | Move `SOD_MODES` widening into wave 3 / `_kb_vocab.FINAL_CHECKS` and turn `kb_sod_self_edit` into a verify-only step (like `kb_governance_wave4`). |

## Context7 / versions

No new library or API. React/TanStack Query/Testing Library usage copies existing patterns in the same folder
(`useMutation` + `invalidateQueries`, `fireEvent.change` on `<select>`). Postgres `pg_get_constraintdef`,
`ALTER TABLE … DROP/ADD CONSTRAINT` — standard catalog/DDL. Context7 not consulted (no dependency touched).

## Open issues

- Not verified in the real app/kind (brief scope = unit/PG/vitest); T-13 Playwright lane covers the HR 3-step walk.
- Items 1–2 of "Needed OUTSIDE my file list" must land before the stage commit, or the full suite /
  `contracts-check` will be red.

## Integration pass (orchestrator request, 2026-10-22) — items 1–2 of "Needed OUTSIDE" now DONE

Files added to my ownership and changed:

| File | Change |
|---|---|
| `services/tests/test_kb_faq_lifecycle_doors.py` | test renamed `test_at_a_no_self_edit_step_the_author_cannot_approve_their_own_faq`; it first sets `sod_mode='no_self_edit'` on the shared chain (per-test PG clone), then keeps every original assertion (author 403 `FORBIDDEN_SELF_APPROVAL` for `hr.operator` and `platform.admin`, another person 200). Still a real test of the opt-in rule: it was red without the opt-in (previous run), and dropping `assert_four_eyes` from `approve` still turns it red. 120 LOC. |
| `contracts/openapi/agentos-core.yaml` | `KbApprovalSodMode.enum` += `no_self_edit`; `KbApprovalStageCreate.sod_mode` description `off \| no_prev_actor \| no_self_edit` (the only other `sod_mode` vocabulary line — the patch schema has none); `kb_approve_faq` description + errors list now name `no_self_edit` → 403 `FORBIDDEN_SELF_APPROVAL`. |
| `contracts/generated/python/openapi_models.py` | regenerated (`KbApprovalSodMode.no_self_edit`, description). |
| `contracts/generated/ts/openapi.ts` | regenerated (enum union + descriptions). |

`contracts/generated/ts/schemas.ts`, `python/schemas.py`, `rust/schemas.rs` were regenerated byte-identical (no diff).
`contracts/naming-map.json` shows as modified in the worktree but is NOT mine (pre-existing change by another agent).

FE type: kept the hand-maintained union in `kbApprovalTypes.ts` — today nothing in `services/ui-v2/src/lib`
imports `contracts/generated/ts`, so switching one type would open a second pattern (no gold-plating). The union
and the generated enum now list the same three values.

### Rerun — real output

```
$ AGENTOPS_TEST_PG_URL=…@127.0.0.1:5434/agentos_test pytest test_kb_faq_lifecycle_doors.py test_kb_faq_approval.py \
    test_kb_approval_chain_category.py -n 0 -q
FAILED services/tests/test_kb_approval_chain_category.py::test_the_stage_admin_surface_is_gated_by_kb_admin
1 failed, 71 passed, 1 warning in 18.51s        (the 1 = pre-existing red on clean origin/ci, see above)
$ cd services/ui-v2 && npm run check:fe          → exit=0
$ make contracts-gen                             → "done — 3 languages generated"; re-running gives an identical diff (sha 3defe9fe…)
$ make contracts-check
```
`contracts-check` compares the worktree to the git INDEX, so with nothing staged it reports drift by design
(exit 2: "commit contracts/ together with contracts/generated/"). I did not stage (brief: orchestrator commits).
Run against a throwaway copy of the index with `contracts/` added (`GIT_INDEX_FILE=<scratch copy> git add contracts/
&& make contracts-check`; real index untouched, verified by `git status`):
`[contracts/check] OK — contracts and generated clients are in sync.` ⇒ it passes once the orchestrator stages
`contracts/openapi/agentos-core.yaml` together with `contracts/generated/`.

secret-scan on the 4 newly owned files: `BLOCK=0 WARN=0 INFO=0 CLEAN`.
