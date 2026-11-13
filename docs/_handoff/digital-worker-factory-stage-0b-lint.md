# digital-worker-factory — Stage 0B · slice B-lint (factory T-3)

> Spec: `docs/specs/digital-worker-factory.html` Design §Bộ công cụ (lint items 1–9), R-3, R-4, R-7, R-8, R-9, R-10, R-11, R-13, R-14, R-19, R-21.
> Harness: **Validation** (deterministic, offline pack gate) + **Governance** (approval rule from the catalog, RAI for L3+) + **Security** (no secret / no base_url in a pack).
> Owner: KhoiPD@fpt.com · no commit.

## Files
| File | Change |
|---|---|
| `scripts/pack_lint.py` | **new** — CLI + `lint_pack(pack, ctx) -> list[Finding]` (133 LOC) |
| `scripts/_pack_lint_context.py` | **new** — loads schema validator, `dwf_catalog`, library packs on disk, tenant seed, template use-case ids |
| `scripts/_pack_lint_checks.py` | **new** — document checks + offline `skill_ref` resolution + step shapes (249) |
| `scripts/_pack_lint_workflow.py` | **new** — tools / approval / guard / intent / golden / RAI on the COMPILED definition (229) |
| `services/tests/test_dwf_pack_lint.py` | **new** — 44 tests |
| `services/tests/fixtures/pack_lint/` | **new** — `worker-good.json` (v2, ho_shared, read → approval → L3 write), `library-good.json` (2 definitions), `golden/good.jsonl`, `rai-checklist.json` (all synthetic) |
| `docs/specs/_tools/dwf_catalog.py` | **minimal edit, not owned**: factored `gated_writes(tools)` + `AFTER_APPROVAL` out of `check_approvals` (same rule, now shared; `check_approvals` calls it). Lint imports it — no fork. |

## Contract
`python scripts/pack_lint.py <pack.json>... [--library <lib.json>]... [--rai-checklist <file>] [--json]`
- Exit `0` clean · `1` any finding · `2` unreadable input.
- `--json`: `{"ok": bool, "packs": [{"pack": path, "pack_id", "ok": bool, "findings": [{"check", "where", "message"}]}]}`; `where` is a JSON path (`$.workflows[0].step[write_summary]`).
- Library = every library pack in `workforce_seed/packs/` + `--library` + the packs being linted.
- `--rai-checklist`: the 10-item dict (`validate_checklist`) or `{"waiver_adr": "docs/adr/<file>"}` (file must exist).

| check | rule | scope |
|---|---|---|
| `schema` | `worker-pack.schema.json` (+skill-spec by `$id`); oneOf → closest branch's errors | all |
| `loader` | `loader._validate_document`, then `_validate_workflow` + `published_definition` on the resolved usages (= the seed's own gate, `assert_mcp_gate`) | all |
| `skill_ref` | resolves to a library entry at that exact version, `status: published`; `params` through `skill_library.apply_params` | all |
| `raw_mcp_call` / `embedded_skill` | no `activity: mcp_call` step, no `config.skill_spec` (R-19) | **v2** |
| `duplicate_definition` | embedded spec whose `gate_signature` = a published definition's (R-21) | all |
| `mcp_tools` | tools resolve through the LOADER's `workforce_seed.pack_tools.tool_index(pack)` (offline: v2 → `tools/mcp_mock/fixtures/<server>.json`, v1 → inline; `PackToolsError` ⇒ finding, e.g. v2 inline `tools` / unknown allowed tool); op effect = resolved effect; args ⊆ `input_schema.properties`, required present, literal values validate; resolved level not below the `dwf_catalog` level; ticket trigger polls a read tool of `pack_tools.contract_tools(server)` | all |
| `human_only` | no server whose catalog token says "người làm" (R-11) | all |
| `approval` | levels stay from `dwf_catalog`: catalog L3/L4 writes (`gated_writes`) need an approval ancestor (`mcp_policy.assert_approval_ancestor`) — catches a v1 write the pack relabels as a read; a called tool missing from the catalog ⇒ finding (level unknown) | all |
| `guard` | `activate_flow._invalid_guards` (same static check as activation) | all |
| `intent` | ≥8 distinct positives, ≥3 negatives | **v2** |
| `golden` | declared, repo-relative `*.jsonl`, exists | **v2** |
| `rai` | effective level = max(worker, catalog write levels) ≥ L3 ⇒ checklist passes or ADR waiver | **v2** |
| `secrets` | no credential key (`token`, `password`, `api_key`…), no credential-shaped value; v2: no `mcp_servers[].base_url` | all (base_url: **v2**) |
| `todo` | no `TODO_AUTHOR` / `TODO_NEW_SKILL` | all |
| `tenants` | every install tenant is in the tenant registry seed; shared `tenant_id` ∈ deployment | all |
| `library_ids` | a library `skill_id` contains no template use-case id (ids read from `dwf-tool-bindings.json`, none in code) | library |

`hr-leave-request.json` (v1) and `device-sample.json` are **green with no checklist and no extra library**: base_url, intent, golden, RAI, embedded skill are v2-only (v1 legitimately has base_url + embedded specs + L3 write without a checklist).

## Tests (real output)
`AGENTOPS_TEST_PG_URL=…:5434/agentos_test pytest services/tests/test_dwf_pack_lint.py test_mcp_mock_catalog.py test_dwf_worker_pack_schema.py -n 0 -q` → **`251 passed in 17.26s`** (lint: 44; after the `pack_tools` switch). ruff clean. `secret-scan.sh` on all new files → `BLOCK=0 WARN=0 INFO=1 CLEAN`.

## Red-on-revert (reverted, ran, restored)
| Revert | Result |
|---|---|
| lint stops reading `pack_tools.tool_index` (empty index) | `test_clean_fixtures_are_green[worker-good]`, `test_shipped_v1_packs_are_green[hr-leave-request]`, `test_cli_json_exit_codes` **3 failed**; restored → `251 passed` |
| `dwf_catalog.gated_writes` → `[]` | `test_write_without_approval_red`, `test_catalog_write_disguised_as_a_read_red` **2 failed** |
| `MIN_INTENT_*` → 0 | `test_intent_threshold_red[examples-7]`, `[negative_examples-2]` **2 failed** |
| `check_step_shapes` → `[]` | raw_mcp_call, embedded_skill, v1 duplicate_definition **3 failed** |

## Update 2026-10-24 — tools via `pack_tools` (orchestrator)
Tool existence, effect and input schema now come from `services/runtime/workforce_seed/pack_tools.py::tool_index` (offline, `catalog=None`) — the same function the loader's `_tool_index` calls — so lint and loader cannot drift. `dwf_catalog` is kept for the approval rule, the RAI effective level and the "declared level below catalog" check. The fixture `worker-good.json` dropped inline `tools` (v2 now refuses them); v1-only cases (weaker level, effect mismatch, write relabelled as read) are tested on a copy of `hr-leave-request.json`.

### Drafts: `pack_lint.py services/runtime/workforce_seed/packs/drafts/*.json` → exit 1
15 packs, 0 green, 857 findings. The 9 `library-*.json` packs are green.
| check | count | what |
|---|---|---|
| `todo` | 407 | `TODO_AUTHOR` / `TODO_NEW_SKILL` markers left for the author |
| `skill_ref` | 207 | 156 = generator placeholder `todo_new_skill@0.0.0` ("cần skill mới"); 51 = `params` key `TODO_AUTHOR` not a declared input |
| `intent` | 136 | no authored examples yet (0/8 positive, 0/3 negative) |
| `golden` | 68 | no golden declared |
| `mcp_tools` | 19 | `TODO_AUTHOR` literal arguments fail the contract schema (pattern 14, type 3, enum 2) |
| `loader` | 12 | `ERR_MCP_APPROVAL_REQUIRED`: 8 L3 writes with no approval ancestor, 4 behind a guardless approval |
| `rai` | 8 | effective L3+ workers with no checklist |
No `schema`, `secrets`, `tenants`, `human_only`, `raw_mcp_call`, `duplicate_definition` finding. Every count is author work the generator marks, except the 12 `loader` approval findings (structure — B-gen/builder to fix).

## Versions
No new dependency. jsonschema 4.26.0 + referencing (already used by the schema test). Context7 n/a.

## Open questions / debt (orchestrator to consolidate)
- **OQ-L1 (RAI location)**: the spec does not say where a pack's RAI checklist lives; lint takes `--rai-checklist`. The CI-load command (D) must pass it. Alternative: a checklist record per worker in `docs/governance/`.
- **OQ-L2 (human-only flag)**: R-11 is derived from the catalog token text "người làm" (tool-87333). P3: give `dwf_catalog.SERVERS`/fixtures a structured `human_only` flag.
- **OQ-L3 ("sau duyệt" steps)**: `check_approvals` also gates template rows "Agent sau duyệt"; a pack step has no `who` field, so lint enforces only the tool-level half. If B-gen emits such a marker, add it to `gated_writes`' caller here.
- **Deprecated definitions offline**: a library pack cannot declare `deprecated` (refused by the loader); deprecation lives in the DB, so lint only sees `draft`/`published`. The seed still refuses deprecated for new use (loader).
- **P3 duplication**: `resolve_usages` rebuilds the embedded step like `skill_library.resolve_step`'s tail (DB-free twin). Factor a pure `embed_usage(step, spec)` in `skill_library` (B-lib2 owns it).
- **P3**: `tenant_registry._SEED` read directly (no public offline accessor; `list_tenants()` may hit the DB when `AGENTOS_DB_URL` is set).
- **P3**: lint's credential-value patterns are a small subset; `secret-scan.sh` stays the commit gate.
- **For B-gen (not mine)**: `scripts/pack_from_template.py` currently matches the R-3 grep (`scripts/pack_*.py`) on ~9 lines.
- Hash-drift-between-tenants check (spec "lint báo đỏ khi hash lệch giữa tenant") is not offline-checkable (one source file ⇒ one hash); it is a DB check.
