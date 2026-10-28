# kb-doc-faq-lifecycle — Stage 2 / agent B done (T-2: FAQ governance)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` · 2026-10-27 · No commit (orchestrator commits). Spec NOT edited.
> **Exit gate: PASS for B's scope** (gate set 211 passed, ruff clean, guardrails ALL CLEAN, error-contract
> baseline pass, secret-scan CLEAN). **9 tests in OTHER files go red BY DESIGN** (list in §Tests) — not
> in B's file list; owners named below.

## Files
| File | Change |
|---|---|
| `services/runtime/knowledge/approval_chain.py` (499) | `held_roles` (token roles + `LEGACY_ROLE_EQUIVALENTS`); `may_act` honours it and **drops the platform.admin override** (D-15); D-4 helpers `acted_through` (skip-ahead; stops at a granularity change or a `no_prev_actor` step), `passed_stages`, `holds_final`, `entry_after_creator`, `refusal_code`; codes `ADMIN_READ_ONLY`, `FORBIDDEN_APPROVAL_STAGE`, `FINAL_STAGE_ONLY`. Docstrings trimmed for budget. |
| `services/runtime/knowledge/department_access.py` (NEW, 275) | D-5/D-15: `scope_roles` (role ∧ active membership of `kb_category.owner_department_slug`; member `kb_role` caps/downgrades the level; no owner dept ⇒ role alone; `seed:` system actors exempt), `DepartmentDenied` (`FORBIDDEN_DEPARTMENT` / `ADMIN_READ_ONLY`), `visible_departments` + `filter_visible`, department-aware `pending_counts` / `pending_for_stage` (moved here, re-exported by `faq_approval`), `load_faq` (faq_store row + lifecycle cols + doc `serving`/owner dept), `is_terminal`, `final_stage_only` (owner-lock: `origin_kind=LEAD` **or** doc `serving`), `claim` (D-12 version claim; `None` ⇒ still bumps; stale ⇒ `StaleVersion` enriched with last journal actor/time). |
| `services/runtime/knowledge/faq_approval.py` (492) | approve = skip-ahead + SoD/four-eyes on every passed step + owner-lock + department + version claim + gate on a release that skipped a step (`gate_check` injected, override by final stage) + `first_decided_at` + `recompute_serving`; `approve_document` same rules (+ optional `row_versions`); `reject` = alias of cancel (reason_code required); `request_changes` refused `SEND_BACK_DISABLED` while a chain exists (no chain ⇒ historical); `submit` refuses terminal rows; shared `journal`, `refusal_error`, `run_gate`, `record_gate_override`, `mark_first_decision`, `recompute_serving`, `GateBlocked`. Published rows are pinned to the releasing stage id. |
| `services/runtime/knowledge/faq_delete.py` (184) | D-13: `delete_faq` RETIRED (always raises `DeleteNotPermitted`, still re-exported by `faq_lifecycle`). Now hosts the two ends: `cancel_faq` (R-7) and `remove_faq` (R-8), `cancel_reason`. **Kept the file because `faq_lifecycle.py` (not mine) imports it** — S3-H may rename/merge. |
| `services/api/_kb_faq_db.py` (500) | `grounding_verdict` / `row_grounding` (the one grounding check; restore reuses it), `create_manual` (R-9 eligibility, entry-by-creator, dept, admin refusal, gate + override, `origin_kind`/`source_kind` (via `faq_provenance.document_provenance`)/`display_seq`, duplicate `warnings`, recompute), `update_manual` (terminal 409, final stage for Đã duyệt, skip-ahead/owner-lock edit at a stage, gate + override, version claim, recompute), `retract` (HTTP + chain ⇒ `remove_faq`; internal `roles=None` ⇒ historical), `restore`/`acknowledge` governed when `roles` given, `approve` wrapper (gate wired), `detail` returns lifecycle cols incl. `row_version`. |
| `services/api/_kb_faq_http.py` | `faq_errors` (ONE mapper: StaleVersion 409 · PermissionError 403 · GateBlocked 422 · ChainStateError 409 · TransitionError 409 · ValueError 422), `stale_version`, `gate_blocked`, `override_reason`; 403 body gains `department`. |
| `services/api/routes_kb_approval.py` (393) | Bodies gain `row_version`, `override_gate`/`override_reason`, reject `reason_code`/`note`, `row_versions`; chain/queue: `can_act` = skip-ahead ∧ department, badges + queue filtered to caller's departments (admin: all). |
| `services/api/routes_kb_faq.py` (395) | PATCH `row_version` + override; POST `/kb/faq` override + roles; retract `row_version` + roles; restore/acknowledge roles; mounts the new router. |
| `services/api/routes_kb_faq_lifecycle.py` (NEW, 84) | `POST /kb/faq/{id}/cancel`, `POST /kb/faq/{id}/remove` (mounted on the FAQ router — no `app.py` change). |
| tests | 7 previously-red files migrated + NEW `test_kb_faq_governance.py` (44 tests). |
| `metrics.py` | not touched (counter `agentos_kb_faq_decision_total` left to T-7, D-11). |

## API contract (new / changed) — all `kb.faq.edit` gate first, envelope `{error, message_vi, …}`
| Method · path | Body | 200 | Errors |
|---|---|---|---|
| POST `/kb/faq/{id}/cancel` | `{reason_code, note?, row_version}` (row_version required) | FAQ row incl. `cancel_*`, `row_version` | 422 VALIDATION_ERROR (missing/unknown/archived code, KHAC w/o note, LOI_OCR on non-OCR, note>500) · 409 NOT_IN_CHAIN / FAQ_TERMINAL / STALE_VERSION · 403 FORBIDDEN_APPROVAL_STAGE / FINAL_STAGE_ONLY / FORBIDDEN_DEPARTMENT / ADMIN_READ_ONLY · 404 |
| POST `/kb/faq/{id}/remove` | `{reason, row_version}` | row, `status=retracted`, `removal_code=HR_GO_LE`, `removal_note` | 422 (empty reason) · 409 NOT_PUBLISHED / FAQ_TERMINAL / STALE_VERSION · 403 · 404 |
| POST `/kb/approval/faq/{id}/approve` | `{note?, row_version?, override_gate?, override_reason?}` | row | 422 GATE_BLOCKED `{reason, mismatch}` / VALIDATION_ERROR (override w/o reason) · 403 + OVERRIDE_FORBIDDEN, FORBIDDEN_SOD, FORBIDDEN_SELF_APPROVAL · 409 + WRONG_GRANULARITY, FAQ_TERMINAL, STALE_VERSION |
| POST `/kb/approval/faq/{id}/reject` (alias) | `{reason_code, note?, reason?, row_version?}` | as cancel | as cancel |
| POST `/kb/approval/documents/{id}/approve` | `{stage?, note?, row_versions?: {faq_id: v}}` | unchanged shape | + department/admin/owner-lock 403, STALE_VERSION |
| POST `/kb/faq` | + `override_gate`, `override_reason` | row + `warnings[]` (`DUPLICATE_QUESTION` / `NEAR_DUPLICATE`, never blocks) | 409 DOCUMENT_NOT_ELIGIBLE · 422 GATE_BLOCKED · 403 OVERRIDE_FORBIDDEN / ADMIN_READ_ONLY / FORBIDDEN_DEPARTMENT |
| PATCH `/kb/faq/{id}` | + `row_version`, `override_gate`, `override_reason` | row | 409 FAQ_TERMINAL / INVALID_TRANSITION / STALE_VERSION · 422 GATE_BLOCKED · 403 FINAL_STAGE_ONLY / OVERRIDE_FORBIDDEN / … |
| POST `/kb/faq/{id}/retract` | + `row_version` | under a chain = remove (reason required) | as remove |
| POST `/kb/faq/{id}/request-changes` | unchanged | — | 409 **SEND_BACK_DISABLED** while a chain is configured |
| 409 STALE_VERSION body | `{error, code:"STALE_VERSION", edited_by, updated_at (ISO), current_row_version, message_vi:"Đã được X xử lý lúc T …"}` | | |

## Rule table as implemented (2-level chain; generic for any chain)
| State \ actor | Cấp 1 (kb.author / hr.operator) | Cấp 2 (kb.lead / hr.lead) | platform.admin (non-member) |
|---|---|---|---|
| Thêm (UC13) | → Chờ duyệt, `MANUAL_AUTHOR`; gate blocks, no override | → Đã duyệt, `MANUAL_LEAD`; gate, override w/ reason | 403 ADMIN_READ_ONLY |
| Mở | approve → Chờ duyệt · edit (keeps Mở) · cancel (lvl 1, stage 1) | approve → Đã duyệt (skip-ahead, gate+override) · edit · cancel (lvl 2, stage 1) | 403 |
| Chờ duyệt | 403 FORBIDDEN_APPROVAL_STAGE | approve → Đã duyệt · edit (keeps) · cancel (lvl 2, stage 2) | 403 |
| Đã duyệt | 403 (edit/remove) | edit in place (gate+override, recompute) · remove (HR_GO_LE) | 403 |
| Huỷ / Đã gỡ | 409 FAQ_TERMINAL on every write | 409 FAQ_TERMINAL | 403/409 |
| owner-lock (`origin_kind=LEAD`) or doc `serving` | 403 FINAL_STAGE_ONLY (add still allowed) | allowed | 403 |
| Other department | 403 FORBIDDEN_DEPARTMENT | 403 FORBIDDEN_DEPARTMENT | reads + config open |
| Send-back | refused SEND_BACK_DISABLED (any chain) | refused | — |

Reads (GET faq, chain, stages, queue) stay open to `kb.admin`. Every transition journals `kb_gate_log` (actor, actor_role = stage role, stage id, decision, reason_code = cancel / removal code or gate reason, detail); override adds a `overridden` row.

## Tests
Gate set (mutex :5434, `-n 0`): 7 migrated files + `test_kb_faq_governance.py` + `test_kb_doc_faq_lifecycle_schema.py` + `test_kb_faq_lifecycle_store.py` → **211 passed**.
Other files importing changed modules (25 files) + every other `test_kb_*.py` (168 files, 2 chunks): 568 + 1934 (+4 skipped) + 2387 (+1 skipped) passed. Reds, **all caused by intended rule changes, files outside B's list**:
- `test_kb_faq_routes.py` ×6 (`test_edit_flips_origin…`, `…number_absent…refused`, `retract_then_restore_round_trip`, `restore_is_blocked…not_live`, `acknowledge_clears_needs_review`, `acknowledge_refuses…`) — EDITOR `finance.lead` holds no chain level, so edit/retract/restore/acknowledge of Đã duyệt is now 403 (BR-04). Fix: act as `kb.lead`, retract with reason (= remove).
- `test_kb_faq_list.py::test_retracted_row_offers_restore_not_retract` — same; **and `faq_actions.allowed_actions` (not mine) still offers retract/approve by stage-local `may_act`** ⇒ button-vs-endpoint drift (R-12): must use `acted_through`, final-stage-only for Đã duyệt, add `cancel`/`remove`, drop `request_changes`, honour departments/owner-lock. **P1 for S3-H/S4-I.**
- `test_kb_openapi_route_coverage.py` ×2 — `/kb/faq/{id}/cancel|remove` not yet in `contracts/` (T-8, S3-H).
- `test_kb_settings_admin.py::TestFaqVariantSettings::test_put_variant…` failed once in the 83-file chunk, passes alone and in its file (46/46) — order-dependent, FAQ-variant prompt area (S2-E edits in flight), not touched by B.

Deleted tests (removed behaviour): `test_kb_faq_delete.py` TestSoftDelete ×6 + TestDeletePermission ×3 (delete door retired; replaced by a parametrised refusal test); `test_kb_faq_approval.py::test_request_changes_sends_the_row_back_one_stage`, `::test_a_sent_back_row_is_still_in_its_stage_queue` (send-back gone with a chain). Re-purposed with same intent: submit-after-reject → terminal refusal; admin override → admin read-only; 3-level walks → 2-level / per-document via `_override_stage(granularity=…)`; R-6 loop tests run under a `no_chain` fixture (historical path still supported).

## Autonomous decisions
1. Skip-ahead never crosses a `no_prev_actor` step or a granularity change (else one holder walks both).
2. Owner-lock = `origin_kind = LEAD` (S2-E writes it from uploader membership) OR document `serving` (BR-04 "văn bản đang tra cứu: NV chỉ thêm lẻ").
3. Membership `kb_role` downgrades a higher token level in that department; non-level roles pass through; `seed:` actors exempt (approval_seed).
4. `cancel_by_level` = 2 if actor holds the final stage else 1; `cancel_stage` = 1 if cancelled at the first stage else 2; `cancel_edited_before` = content ≠ oldest `kb_faq_revision` snapshot, NULL for MANUAL_*.
5. Gate on approve only when the release SKIPPED a step (D-14 "duyệt thẳng ở Mở"); pending edits are gated without override (override only for content going to Đã duyệt).
6. `row_version` REQUIRED on cancel/remove; optional on legacy routes (absent ⇒ still bumped) until the FE sends it — make required in T-8 contracts.
7. Terminal = a cancel/removal code is recorded; pre-lifecycle rejected/retracted rows keep the old doors (internal `roles=None` calls unchanged).
8. `retract` HTTP under a chain = `remove` (one door to Đã gỡ). `request_changes` refused whenever a chain exists.
9. Cancel/remove live in `faq_delete.py` (the file D-13 replaces), size budgets forced the split.

## For S3 / S4
- **T-8 (H)**: add cancel/remove (+ body fields above) to `contracts/`; update `faq_actions.allowed_actions` (see P1 above); `faq_lifecycle` re-export of `delete_faq` can go with `faq_delete` rename; `approval_consistency` still counts `hr.*` as orphan editors / ignores legacy equivalence (report-only false positive — ledger).
- **T-4 (D)**: document events must write `removal_code` CASCADE_* themselves (not here); call `faq_approval.recompute_serving`/`serving_gate.recompute`.
- **T-7 (G)**: `first_decided_at/first_decision`, `cancel_*`, `gate_override`, `kb_gate_log.reason_code` (= cancel code) are written; counter not added.
- **T-9 (I)**: send `row_version` everywhere (from `GET /kb/faq/{id}` / list rows — list `_LIST_SQL` lacks lifecycle cols: use detail or extend list in T-8); handle 409 STALE_VERSION, 422 GATE_BLOCKED (`mismatch`, offer override for Cấp 2), `warnings[]` on add; `/kb/approval/chain` `can_act` already skip-ahead + department aware.
- **T-10/T-11**: seed `kb_department_member` + `kb_category.owner_department_slug` for HR before E2E, else every HR category write is role-only.
