# ams-w7-mail-send — Stage 1 done (2026-12-08)

Branch `feat/2830-ams-w7-mail-send` from ci 810b32ab2. Nothing committed.

## T-1 — column type `account_list` ✅
- `services/runtime/workforce_seed/pack_tables.py`: `COLUMN_TYPES` + `account_list`; `ACCOUNT_NAME_RE = ^[a-z0-9._-]{1,64}$`;
  list ≤ `MAX_ARRAY_ITEMS` (20), empty allowed; only this type skips `person_like`.
- ADR `docs/adr/adr-pack-table-account-list.html`.
- Tests `services/tests/test_pack_tables_account_list.py` — EKS 30/30 (`tmp/test-eks/20261208-080159-2497304`).

## T-1b — Portal + contract ✅
- `contracts/schemas/worker-pack.schema.json` enum + `contracts/generated/**` (stage both together for `make contracts-check`).
- `services/ui-v2/src/lib/adminPackTablesApi.ts`, `components/admin/PackTableEditor.tsx` (comma split, client check, hint),
  `PackTables.test.tsx`, `i18n/en/admin.json`, `i18n/vi.json`; guides VN/EN. vitest admin 135/135, check:fe exit 0.

## T-2 — skill `write_ref` 1.0.0 ✅
- Op `services/runtime/operations/write_ref.py`; registered in `operations/__init__.py`, `skill_types/__init__.py` (family fetch),
  `ai/intake_mapper.py`, `specs/schemas/operation_kinds.schema.json`; skill in `packs/library-table.json` (1.32.0 → 1.33.0) + trial case.
- **Contract:** input `files` (table, rows with `filename`, `text` | `base64`, `mime_type`), `max_files` (default 10, ≤ 50);
  output `refs` rows `name, ref, size_bytes, content_type`. Use `${<step>.refs.0.ref}` for body_ref.
- Key `tenants/<tenant>/refs/<run_id>/<sha256[:16]>/<name>`; trial ref `minio://trial/tenants/trial/refs/trial/<sha16>/<name>`.
- Tests `services/tests/test_write_ref.py` 18; gate run 435 passed, 1 pre-existing red (`tmp/test-eks/20261208-080918-2513450`).

## T-3 — mail-worker 1.1.0 ✅
- `mail` gains optional `approver` (→ `approve_send.approver_from: ${mail.approver?}`, empty ⇒ role inbox) and `approval_summary`.
  Card shows To, CC, subject, attachments (refs) + summary ⇒ W7 must put attachment NAMES + ticket link in `approval_summary`.
- `allowed_targets` (approve_send.on_approve + track) include `wf_ams_sr_data_export_mail_result` (canonical id is right).
- Result-flow input contract (7): `request_id, correlation_id, status (replied|timeout|tracking_failed), sent_at, expires_at`
  required; `reply_ref, received_at` optional (see `wf_mail_test_result` in mail-worker.json as template).
- Tests `test_mail_flows.py` +9; run 532 passed / 2 pre-existing reds (`tmp/test-eks/20261208-080323-2499893`).

## Pre-existing reds (proved on clean ci 810b32ab2)
- `test_pack_sync_plan::test_the_manifest_lists_every_shipped_pack_exactly_once` → #2785
- `test_pack_lint_display_labels::…`, `test_gov_rai_records::…` → #2833 (run 20261208-080821-2510813)
