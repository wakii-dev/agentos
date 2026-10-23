# kb-faq-admin-restore — Stage 1 · agent `etl` · T-4 (R-8, U-1 "Chờ duyệt OCR")

> Spec `docs/specs/kb-faq-admin-restore.html` R-8 · §Design-7 · RCA §3.1-A / U-2 · OQ-2.
> Harness component: **Context (ETL)** + **Validation** (plan-build check, reconcile) + **Governance** (journalled repair).

## Files changed

| File | Change |
|---|---|
| `services/runtime/etl_v2/plan_knowledge.py` | Dropped `value_maps={"status": {"ocr_review": "processing"}}` on `kb_document`; status now carried 1:1. |
| `services/runtime/etl_v2/value_map_check.py` (new, 69 LOC) | `VOCABULARIES` registry (data: `(dst_table, column)` → vocabulary owned by the migration module; today `("kb_document","status") → DOC_CHECK_STATUSES`). `check_value_maps(specs)` raises `ValueMapError(EtlError)` naming every target not in the vocabulary. `reconciled_columns(spec)`. |
| `services/runtime/etl_v2/plan.py` | **Outside my listed files, allowed by the brief ("hook it in plan_knowledge.py / plan.py")**: +1 import, +1 line `check_value_maps(PLAN)` right after `PLAN` is assembled → a bad map makes the plan (and so every ETL entry point) fail at import. `engine.py` untouched (500/500). |
| `services/runtime/etl_v2/reconcile.py` (303 → 363 LOC) | New `status_distribution(src, dst, spec)`: per-value counts of each registered column, **v2 raw (untranslated)** vs v3, over rows in `etl_id_map` (joined by `src_id`). Wired into `reconcile_entity` (skipped on dry run, like the checksum); a mismatch → `problems` + `ETL_MISMATCH{entity,"distribution"}` → job exits non-zero. |
| `services/runtime/etl_v2/repair_ocr_status.py` (new, 222 LOC) | One-shot CLI, see below. |
| `contracts/naming-map.json` | Removed `enum_values."kb_document.status": {"ocr_review": "processing"}`. naming-map is **not** a codegen input (`contracts/README.md`), so no generated file changed (`make contracts-check` OK). |
| `services/tests/test_etl_v2_ocr_status.py` (new, 8 tests) | see Tests. |

Why the reconcile needed a new check: the existing checksum runs the SAME `value_maps` on the expected side, so a map that folds one legal state into another (`processing` is legal) passes both the CHECK and the checksum. Only a raw-v2-vs-v3 distribution sees it. `test_old_fold_map_fails_the_pass_loudly` re-introduces the original map via `job.specs_for` and asserts `EtlFailure`; verified **red when the `status_distribution` call is removed** (mutation run: 1 failed).

## Repair CLI (`python -m services.runtime.etl_v2.repair_ocr_status --dry-run|--apply`)

- Selection: v3 `kb_document.status='processing' AND provenance='ocr'` (`doc_ingest.OCR_PROVENANCE`) **AND** in `etl_id_map` (entity `kb_document`, `dst_id` via `retire.dst_key_expr`) **AND** v2 source row (same `src_id`, keyed with `canonical_value` like `job._src_key`) has `status='ocr_review'` (`doc_ingest.OCR_REVIEW_STATUS`). Everything else in processing+ocr is listed as `skip: <reason>`. v3-native docs (no idmap row) are never selected.
- `--dry-run` (default): prints table `v3 id · v2 id · tenant · title(≤42) · status · target` + counts; dest rolled back; source `SET TRANSACTION READ ONLY`.
- `--apply`: one dest transaction; `UPDATE … WHERE id=%s AND status='processing'` (fails loud + rolls back if a row moved meanwhile) + one `kb_gate_log` row per doc through the canonical writer `faq_store.log_gate` (`subject_kind='document'`, `decision='restored'`, `reason_code='etl_ocr_status_repair'`, `actor='etl-ocr-status-repair'`, detail names v2 id). Idempotent: run 2 selects 0.
- DSNs: `etl_v2/config.py` only (`AGENTOS_ETL_SOURCE_DB_URL` v2 RO, `AGENTOS_DB_URL` v3) + `assert_distinct_endpoints()`; connections via `db_pool.pooled_connection` (guardrail: no raw `psycopg.connect`).

## Tests (real output)

```
$ AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest services/tests/test_etl_v2_ocr_status.py -n 0 -q
8 passed in 9.79s
# existing suites, -n 0, chunked (after my change):
test_etl_v2_plan.py            26 passed
test_etl_v2_kb_port.py         16 passed
test_etl_v2_migration.py       17 passed
test_etl_v2_idmap.py           10 passed
test_etl_v2_succession.py      17 passed
dangling+schema_privilege+self_reference+tenant_home+unique_guard+workflow_scope  19 passed
test_kb_v2_port_config_metrics.py + test_etl_v2_plan.py  44 passed
$ make contracts-check
[contracts/check] OK — contracts and generated clients are in sync.
```
No red → no origin/ci baseline worktree needed. `ruff` clean; `lint-guardrails.sh` (whole repo) no BLOCK for these files; `secret-scan.sh` on all 7 files: `BLOCK=0 WARN=0 INFO=0 CLEAN`.
Note: to run `make contracts-check` in this worktree I symlinked the gitignored toolchain dirs `scripts/contracts/node_modules` and `scripts/contracts/.venv` to the main checkout's (both `git check-ignore`d; nothing tracked).

Tests: ocr_review→ocr_review (+ processing stays processing) · bad map ⇒ `ValueMapError` (direct + **plan-build wiring** via `importlib.reload(plan)`) · reconcile per-status mismatch (`'ocr_review': (1, 0)`, `'processing': (1, 2)`) · old fold map ⇒ `EtlFailure` · repair keyed on v2 state, journal row, run 2 = 0 · repair ignores v3-native docs · CLI dry-run/apply/apply.

## CI read-only findings (2026-10-22, SELECT only, session `default_transaction_read_only=on`)

v3 CI PG (`agentos` DB), `kb_document` by status/provenance:

| status | provenance | n |
|---|---|---|
| archived | – | 9 |
| failed | – | 3 |
| **processing** | **ocr** | **14** |
| ready | – | 275 |
| ready | ocr | 4 |
| superseded | – | 3 |

`etl_id_map` exists, 306 `kb_document` rows; **all 14 stuck docs are in it** with `src_id == dst_id` (236, 280–289, 291, 292, 294; tenant `long_chau`, `updated_at` 2026-10-17; titles = the "(ảnh)" quỹ / cà thẻ / bán nợ … documents of RCA §3.1). The 4 `ready+ocr` (190, 191 fptshop; 290, 293 long_chau) are not touched (not `processing`). `kb_gate_log` has 9 `document` rows today.

**v2 source state is NOT reachable from anywhere I could check:** no `AGENTOS_ETL_SOURCE_DB_URL` in the CI `agentos-api`/`agentos-worker` ConfigMaps/Secrets (only `AGENTOS_DB_URL`), no v2 database on the v3 CI PG host, and `docs/devops-deployment/ci-v3-round-4-after-mr-11-14.md:306` says DevOps must issue a **read-only v2 CI DB account** as `AGENTOS_ETL_SOURCE_DB_URL` for the ETL window. Therefore **no CI dry-run was run** (it needs the v2 side by design — OQ-2 forbids a v3-only heuristic).

**The repair cannot run inside the CI api/worker pods either:** importing `services.runtime.etl_v2` there fails — `NamingContractError: naming map not found at /app/contracts/naming-map.json` (the images ship `policies scripts services templates`, not `contracts/`; `plan_workforce.py:27` loads the map at import). This is pre-existing for the whole ETL package (proposed TD below).

## Exact CI commands (run only after B's "go" for `--apply`)

From a workstation on the VPN (v3 CI PG reachable — it is from this Mac), at the deployed branch, repo root:

```bash
export AGENTOS_DB_URL='postgresql://<v3 app user>:<pw>@<v3 CI PG host>:5432/agentos'   # .env.ci/agentos-ci.txt (PG block)
export AGENTOS_ETL_SOURCE_DB_URL='<v2 CI READ-ONLY DSN issued by DevOps>'               # never the v3 DSN (refused)
.venv/bin/python -m services.runtime.etl_v2.repair_ocr_status --dry-run   # expect: candidates 14 · to repair 14 · skipped 0
# → send the table to the main session, wait for B "go"
.venv/bin/python -m services.runtime.etl_v2.repair_ocr_status --apply     # expect: changed: 14
.venv/bin/python -m services.runtime.etl_v2.repair_ocr_status --dry-run   # expect: candidates 0 · to repair 0
```
Verify after: `SELECT status, provenance, count(*) FROM kb_document GROUP BY 1,2` → `ocr_review|ocr = 14`, `processing|ocr = 0`; UI filter "Chờ duyệt OCR" shows 14. If B prefers in-cluster: a Job would need an image that contains `contracts/` (not today) — not recommended.

## Autonomous Decisions

1. **Vocabulary = `DOC_CHECK_STATUSES`, not `DOC_STATUSES`.** `DOC_CHECK_STATUSES` (= `DOC_STATUSES` + `incomplete`, `link_only`) is exactly what `kb_document_status_chk` admits and is owned by the same module; rejecting a map into the two wave-2 held-back states would refuse a legal v3 state. Strictly a superset of the spec wording; `ocr_review → processing` is still caught (by the distribution reconcile — `processing` is legal in both lists, so no vocabulary check alone could have caught the original bug).
2. Check hooked in `plan.py` (import-time on `PLAN`) rather than `job.py`/`engine.py` — every entry point (job, verify, repair, reconcile) builds the same plan.
3. Distribution reconcile treats any v3-side change of a migrated row's status as a mismatch — consistent with the existing checksum, which already does.
4. Repair journal: `decision='restored'` (existing vocab, as `faq_tone_unflag`), `subject_kind='document'`.
5. Test source DB widens the declared v2 `kb_document_status_check` to include `ocr_review` (real v2 CI has it; the declared shape at `a51e47ba` predates v2's OCR port) — test-local `ALTER`, `source_schema.py` untouched.

## Proposed TD entries (orchestrator assigns ids)

- P2 · infra/etl · `services.runtime.etl_v2` cannot be imported in the api/worker images (`contracts/naming-map.json` not shipped; `plan_workforce.py:27` loads it at import) → ETL/repair only runnable from a workstation. Fix: ship `contracts/naming-map.json` in the image or load lazily.
- P3 · etl · declared v2 source DDL (`source_schema.py` `kb_document_status_check`) lacks `ocr_review`, which v2 CI has → the synthetic coverage gate never exercised the OCR state (why the old map went unnoticed). Fix: widen the declared shape.
- P2 · ops · v2 CI read-only DSN for `AGENTOS_ETL_SOURCE_DB_URL` not provisioned (blocks T-15 repair dry-run).

## Open issues / notes for the main session

- **Security note:** while inspecting the layout of `.env.ci/agentos-ci.txt` my masking filter missed the `user / pass / db` lines, so the two PG passwords in that file appeared in this agent's tool output (session transcript only; written to no file, not committed, not sent anywhere). Flagging so B can decide whether to rotate.
- T-15 (CI repair) is blocked on the v2 RO DSN from DevOps.
- No UI change → no guide paragraph.
