# digital-worker-factory — Stage S1e: platform debt of the pilots (TD-1971..TD-1977) — 2026-10-25

> Worktree `tmp/wt-factory-s1e`, branch `feat/digital-worker-factory-s1e` @ `20427fd3`. Nothing committed. No kind.
> Harness: **Validation** (N-way comparison, duplicate detection, one empty-cell / filter composer, typed date guard,
> conditions-only rule table) · **Context** (conclusion → masterdata PL code + labels, array cells, frame-envelope
> paths) · **Governance** (per-version deprecation with verified pins; Portal edit = new audited version + re-publish
> proposals) · **Tool** (3 new library definitions, rule_table_decision@1.1.0).

## Result per row (all `Done` in TECHDEBT.md with the test)
| Row | Generic fix (tier) | Pilot effect | Test |
|---|---|---|---|
| **TD-1971** N-way comparison | Library `keyed_totals_reconcile@1.0.0` (aggregate both sides per key → reconcile; sources of different grain only agree on per-key SUMS) + `table_union@1.0.0` (merge concat). Generator: read phase with ≥ 3 TABLE sources (parts whose definition outputs `array`/`table`) ⇒ N-1 totals comparisons of CONSECUTIVE sources + N-2 unions (inputs generated); < 3 ⇒ unchanged single `keyed_reconcile`. Config `compare.multi_definition/union_definition/…` | INC-05.1 = RSA ↔ BCQ (by `method`) + BCQ ↔ Bravo (by `type`), unioned. A Bravo-only difference is now PL1 (new golden `inc05_bravo_amount_differs_three_way`); a missing Bravo voucher concludes PL1 (was: degrade) | `test_s1e_compare.py` (12) |
| **TD-1972** duplicates | Library `key_duplicate_count@1.0.0` (derive `_rows=1` → aggregate per key → detect `_rows > 1`, `check_form: conditions`; output shaped like a decision: `check_id = finding`). Generator: a read row whose Bước condition carries `double`/`trùng` (config `duplicates`) gets the part after its table source | INC-16.1: RSA (4.1, `pl_pl1_payment`) + BCQ (4.2, `pl_1_payment`); INC-16.2: return lines (`pl_pl1_tra_hang`). New mock mode `rsa-by-project.get_order: __double_line__`; golden `inc16a_rsa_double_line_pl1_payment` (the cartesian join used to "match") | `test_s1e_compare.py` |
| **TD-1973** guided filter | `_compose_filter_predicate` builds ONE structured condition and calls `operations/_conditions.compose_one` for every form (col_ref, empty-cell rule, ordering 0, `contains/startswith/in` as `ci:false`). `filter_complement_check._canon_value`: only `null` is null (text `None`/`nan` literal); ordering with no value canonicalises to `0` | — | `test_s1e_filter_rules.py` (16) |
| **TD-1974** date guard | `_derive_dates._MOMENT_ARGS`: moment positions/keywords per `dt_*` primitive (offsets/clocks/formats are not dates; nested `dt_*` in a moment slot applies its own signature); unknown `dt_*` keeps the fail-closed "every arg" default; table pinned == `SAFE_FUNCTIONS dt_*` | W1-02-style `dt_add(col['Tạo lúc'], hours=col['SLA giờ'])` works | `test_s1e_derive_dates.py` (12) |
| **TD-1975** rule table | `rule_table_decision@1.1.0` (`check_form: conditions`, contract case incl. predicate refusal), `library-rules` 1.3.0. W3's 7 usages move via the generator (newest version wins). **Per-version deprecation** `skills.lifecycle.deprecate_version` (audit event `skill.version_deprecated`, read like `deprecated_at`): refused for the current version and while any non-archived workflow's CURRENT version pins it (verified by SQL on `skill_refs`); `resolve_step` reports a deprecated version ⇒ the loader refuses NEW use. CLI `maintainer_cli deprecate-version` | Pins verified: no finished pack / draft pins `rule_table_decision@1.0.0` or `rule_check_summary@1.0.0` | `test_s1e_rule_table.py` (5) |
| **TD-1976** Portal admin (+ re-publish action, see Close-out) | `GET /admin/pack-tables`, `GET /admin/pack-tables/{name}`, `POST /admin/pack-tables/{name}/versions` (`admin_flags.manage`, mounted via `routes_admin_flags`). Edit = next patch version (same pack owner), one table rule, audit `pack_table.version_created`; stale `base_version` / no change ⇒ 409 `RESOURCE_CONFLICT`, refused rows ⇒ 422; workflows whose current version binds an older version ⇒ `upgrade_proposals` (`dep_kind = pack_table`). Re-install of an UNCHANGED workflow version keeps the table version it was bound to (`pack_tables.pinned_versions`); a new workflow version binds the newest; re-seeding an identical older table version is idempotent. UI: `/admin/reference-tables` "Bảng tra cứu" in `ADMIN_SECTIONS` (Quản trị hệ thống bar, no sidebar item) | — | `test_s1e_pack_tables_admin.py` (8), `PackTables.test.tsx` (5), `e2e/reference-tables.spec.ts` (written, NOT run) |
| **TD-1977** labels + PL code | Pack-table column type `array` (≤ 20 texts, person check per item; schema + `make contracts-gen`). Generator: team table `<team>_conclusions` from the template "Kết quả cuối có thể có" + sheet "Masterdata PL" (`_pack_from_template_conclusions.py`): `{use_case, project, conclusion (pl_<slug>/label_<slug>), pl (masterdata code of any of the use case's projects, else the template text — never guessed; `aliases` config = the only reviewed mapping, empty), in_masterdata, labels[]}`; a hand-back of a concluding use case gets a `table_lookup` part first | Every W3 hand-back carries `pl` + `labels` (INC-05.1 Data ⇒ `["Data_Bravo","Data_Platform"]`, INC-13.1 ⇒ `["Payment"]`, INC-16.1 ⇒ `PL1 : Payment` text, not a rule id) | `test_s1e_conclusions.py` (14) |

**Found while doing TD-1977 (fixed, generic):** `refs.walk_path` did not index a table that crossed the activity
boundary as a frame ENVELOPE (`perf.table_transport.frame_to_inline` emits one as soon as a frame carries column
lineage — e.g. after `aggregate`). `${s.decisions.0.check_id}` silently resolved to None and a `|| 'default'` won
(INC-05.1 always handed back Data). Now an envelope indexes its `records` like the list form, gated on the same
`index_lists` (`ref-list-index-v1`, unreleased on this branch ⇒ replay-safe). Also: `aggregate` gets the declared
columns for an EMPTY input (same rule as `reconcile`; a frame with rows still fails loud).

## Close-out (orchestrator request): "Phát hành lại với bảng mới nhất"
- `POST /workflows/{wf_id}/republish-latest-tables` (`routes_admin_pack_tables.py`, mounted via admin flags) → `runtime/workforce_seed/pack_tables_republish.republish`: locks the workflow row (`FOR UPDATE`), rebinds every `config.tables` entry to the newest version (input values equal to the bound rows ⇒ newest rows; unreadable bound version fails loud), then `publish_version` + `set_published` (source `pack_table_republish`) in ONE transaction; open `pack_table` proposals ⇒ `accepted`.
- Permission = the publish route's gates: `workflow.publish`, caller's own tenant (else 404), `workflow.publish_wide` for department-or-wider scope (else 403), owner stamped.
- Gate refusal (`PublishRefused`, e.g. `mcp_binding`) ⇒ 409 with reason + resolution; whole move rolled back (status/bound version/proposal unchanged); audited `pack_table.republish_refused`. Success audited `workflow.republished_latest_tables` (version + tables moved). Idempotent: nothing to move ⇒ `{status: "unchanged"}`, no version, no audit row; FE button disabled while pending.
- FE: stale rows of "Quy trình dùng bảng" get **Phát hành lại với bảng mới nhất** (`packTablesApi.republish`); result / refusal reason shown. Guides VN/EN updated.
- Tests: `test_s1e_pack_tables_admin.py` now 12 (+4: new version binds latest + proposal accepted + double click once; gate refusal surfaced + nothing changed; other tenant 404; publish_wide 403); `PackTables.test.tsx` 8 (+3). Red-on-revert: rebind off → 1 failed · idempotency check off → 1 failed · publish_wide check off → 1 failed · FE button off → 2 failed.
- Rerun: backend (`test_s1e_*`, factory suites, endpoint auth/lifecycle/openapi/permission) **`1085 passed, 1 skipped`**; `check:fe` rc 0; FE **`161 files, 1414 passed`**.

## Contracts / shapes
- `keyed_totals_reconcile`: params `keys[]`, `value_field`, `tolerance`; inputs `left`, `right` → `reconciled` (`<keys>`, `<value_field>_left/_right`, `_match`).
- `table_union`: inputs `first`, `second` → `rows` (concat, union of columns).
- `key_duplicate_count`: params `keys[]`, `finding`, `reason?` (default "Khoá xuất hiện nhiều hơn một dòng") ; input `rows` → `duplicates` (`<keys>`, `_rows`, `check_id`, `reason`, `severity`) — empty when no key repeats.
- `lifecycle.deprecate_version(store, tenant, skill_row_id, *, version, reason, actor_sub, is_admin=False)` → `{status, skill_id, version, replaced_by_version, already}`.
- `POST /admin/pack-tables/{name}/versions` body `{tenant_id, base_version, rows[1..500]}` → view `{tenant_id, name, version, pack_id, description, columns[], rows[], content_hash, versions[{version, content_hash, installed_at}], bound_workflows[{workflow_id, workflow_name, workflow_status, bound_version, stale}], flagged[upgrade_proposals rows]}`. FE `lib/adminPackTablesApi.ts` mirrors it field by field.
- Generated step ids changed (W3): hand-backs are now `s0Xc_handoff` behind `s0Xb_conclusion`; INC-16.x row 1 = `s01a_get_*` + `s01b_duplicates`; INC-05.1 row 2 adds `s02e_compare`, `s02f_union`. Goldens renamed accordingly.

## Gates (real output)
- `test_s1e_*` → **`67 passed, 1 warning in 15.10s`** (rule_table 5 · compare 12 · conclusions 14 · derive_dates 12 · filter_rules 16 · pack_tables_admin 8); with `test_s1_w3_golden` + `test_s1_w3_pack` → `89 passed`; `482 passed` together with API/auth/mock suites (`test_endpoint_auth`, `test_card_language_admin`, `test_kb_openapi_route_coverage`, `test_permission_shims`, `test_skills_lifecycle`, error-contract, `test_mcp_mock_contract/catalog`).
- Factory regression (`test_s1_*`, `test_s1c_*`, `test_s1d_*`, `test_s1e_*`, `test_dwf_*`, `test_workflow_golden*`, `test_workforce_seed*`, `test_seed_worker*`) → `975 passed, 1 skipped` + 3 reds fixed by minimal edits (new ids / 9 generator files / N-way ids) → `87 passed` on rerun.
- Broader regression (276 files touching aggregate/refs/filters/derive/lifecycle/library/loader/pack tables/admin/reconcile/resolve/contracts, 4 chunks): `1335 passed, 2 failed` · `1742 passed` · `1877 passed, 1 failed` · `991 passed, 1 failed`. The 4 reds are **pre-existing** — red identically on a clean detached worktree at HEAD `20427fd3` (removed): `test_er2_operation_provenance::test_concat_join_and_reconcile_union_all_contributing_sources`, `test_filter_complement_check::TestActivateBlocks::test_activate_succeeds_on_correct_complement`, `test_spec_workflow::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output`, `test_v2_setup_recording_contracts::test_v2_columns_and_params_exact_envelopes`.
- Goldens (shared fake engine): W3 5 workflows rc 0 (incl. the 2 new cases), the 5 broken cases exit 1.
- `pack_from_template.py --finish --check` → **rc 0**. `pack_lint.py --json`: W3 `[]`; W1, W6, W7 only `rai`.
- FE: `npm run check:fe` rc 0 (eslint, tokens 0 violations, tsc, e2e tsc); `npm run test` → **`161 files, 1411 passed`**.
- ruff clean; `secret-scan.sh` all touched files `BLOCK=0 WARN=0` (1 INFO = pre-existing TECHDEBT row TD-0434); `error_contract_inventory --check-baseline` passed. `make contracts-check` reports only the regenerated (uncommitted) `contracts/generated/*` — passes once committed with the schema.

## Red-on-revert (probe applied, run, restored — scratch `revert_probe.py`)
TD-1973 both modules → `11 failed` · TD-1974 typed guard → `7 failed` · 1975 deprecated-version hook → 1 failed · 1975 pin check → 1 failed · 1971 N-way plan → 2 failed · 1971 aggregate empty input → 2 failed · 1972 duplicates rule → 1 failed · 1977 array type → 6 failed · 1977 envelope index → 3 failed · 1977 conclusion part → 1 failed · 1976 flagging → 1 failed · 1976 pinned re-install → 1 failed · 1976 idempotent table re-seed → 1 failed. Pilot-level: `test_without_the_third_source_inc05_misses_the_bravo_difference` (old 2-way shape ⇒ golden rc 1).

## Files outside my list (minimal, please review)
- `services/runtime/refs.py` (+12, envelope index) · `operations/aggregate.py` (+11, empty input) · `skills/dependents.py` (`DEP_KINDS += pack_table`) · `workforce_seed/skill_library.py` (`resolve_step(..., table_versions)`, version-deprecation status) · `workforce_seed/loader.py` (2 lines, pinned table versions; 495 LOC) · `workforce_seed/pack_tables.py` (array type, `pinned_versions`, idempotent identical older version) · `api/routes_admin_flags.py` (mount, 4 lines) · `contracts/schemas/worker-pack.schema.json` + generated · `tools/mcp_mock/fixtures/{bravo,rsa-by-project}.json` (modes `__amount_differs__`, `__double_line__`, text insertion) · `ui-v2/playwright.config.ts` (project `reference-tables`).
- Tests minimally edited: `test_dwf_library_defs.py` (scope to the T-0c 1.0.0 rows; current = newest shipped), `test_dwf_pack_from_template.py` (9 generator files), `test_s1d_gen.py` (N-way ids), `test_s1_w3_pack.py` (new INC-13.1 ids), `test_filter_complement_check.py` (`"None"` is literal).

## Integration requests
1. `scripts/e2e-local.sh`: lane `reference_tables` → `pw_run reference-tables` (+ `LANES_ALL`/`LANES_QUICK`, label "Playwright · Bảng tra cứu: sửa ô → phiên bản mới + kiểm toán"). Spec needs a tenant with an installed pack table (W3 `ams_conclusions` on long_chau).
2. CI after W3 is re-published on 1.1.0: `python -m services.runtime.skills.maintainer_cli deprecate-version --pack library-rules --skill rule_table_decision --version 1.0.0 --reason "superseded by conditions-only 1.1.0" --maintainer-sub <maintainer>` (same for `rule_check_summary 1.0.0`) — refuses while any current workflow version still pins it.
3. Re-seed order on CI: library-rules 1.3.0, library-reconcile 1.1.0, library-table 1.1.0 (owner → trial → maintainer) before the W3 pack (its workflows reference the new definitions and the `ams_conclusions` table).

## Autonomous decisions
- **Composition, not a multi-source op** (TD-1971): N-1 pairwise totals + unions reuse `reconcile`/`aggregate`/`merge` (no new op kind, schema, lineage rule); per-key totals because RSA lines, BCQ lines and Bravo vouchers have different grains (Bravo has no `method`). 2-source phases keep `keyed_reconcile` (per line).
- Duplicates output = decision shape (`check_id`) so a hand-back chain `${dup.duplicates.0.check_id || …}` picks it; Bước 4.1 wins over 4.2.
- Version deprecation stored as an audit event (no migration; same SoT as `deprecated_at`); pins = CURRENT version of any non-archived workflow (a tested one would publish the pin later).
- Portal permission = `admin_flags.manage` (platform config family; no new permission row); unknown table = 422 (no generic 404 code in the registry).
- Conclusion PL never guessed: `aliases` empty; template text kept when not a masterdata code (e.g. VADS has no `Data`, `'PL1 : Payment'` is not a code) — W1-02 flags it for AMS (degrade-to-resolvable). Label-only conclusions have `pl: null` ⇒ the hand-back falls back to the conclusion id.
- INC-05.1 hand-back guard on the Bravo voucher removed: Bravo is now compared, so a missing voucher concludes PL1.

## Open questions / new debt (orchestrator to ledger)
- **OQ (AMS)**: masterdata codes for `'PL1 : Payment'`, `'1 Payment'`, `'PL1 : Trả hàng'`, VADS `Data` (template note: "PL1.1 – Payment?") → config `conclusions.aliases`.
- **P2** `apply_params` does not refuse a MISSING required parameter (a usage without `finding` leaves the literal `${finding}`); lint catches unbound params, the binder does not.
- **P2** `walk_path` envelope indexing rides the unreleased `ref-list-index-v1` gate; if that patch ships before this change, give envelopes their own `workflow.patched` id.
- **P3** `keyed_totals_reconcile` sums one value field; a multi-field totals comparison would need a list of aggregations param.
- **P3** e2e spec creates two table versions per run (restore = a new version); history grows on the local cluster.
- **P3** W2/W4 drafts gained `_conclusion` parts + `ams_conclusions` rows (TODO_AUTHOR) — their authors bind them.

## Versions
No new dependency (pandas 2.3.3, jsonschema, psycopg, temporalio, React/TanStack as pinned); Context7 not used (no new library API) — `unverified`.
