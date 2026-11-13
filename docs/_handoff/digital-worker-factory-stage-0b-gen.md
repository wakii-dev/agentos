# digital-worker-factory — Stage 0B slice B-gen (factory T-2) — 2026-10-24

Harness component: **Tool** (the skill library is the registry; the generator maps template rows onto it, R-21) + **Governance** (approval rows stay human, every MCP usage needs an owner credential binding).

## Files (all new)
| File | Role |
|---|---|
| `scripts/pack_from_template.py` | CLI: `--template <team>=<xlsx>` (repeat per configured team), `--library-dir`, `--check` (exit 1 on drift). Exit 2 = template/library cannot be mapped. |
| `scripts/_pack_from_template_source.py` | Reads the xlsx through `gen-dwf-inventory.read_book` / `definition_keys` + `dwf_catalog` (`SYSTEM_MAP`, `SERVERS`, `bind`, `check_coverage`, `check_approvals`) — imported via importlib, not copied. |
| `scripts/_pack_from_template_build.py` | Pure builder: library index, mapping rule, pack v2 assembly, deterministic dump. |
| `scripts/_pack_from_template_report.py` | Markdown mapping report. |
| `scripts/_pack_from_template_config.json` | DATA (rules §3.2): per team, the sheet/column for tenants and triggers, the Jira project code → tenant table, and the English slug of each worker. No use-case value lives in the `.py` files; the R-3 grep is pinned by a test. |
| `services/runtime/workforce_seed/packs/drafts/*.json` | 15 generated drafts (7 AMS, 8 HR). |
| `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` | Generated mapping report. |
| `services/tests/test_dwf_pack_from_template.py` | 52 tests. |

Regenerate: `.venv/bin/python scripts/pack_from_template.py --template ams=tmp/ams/AMS-Top20-usecase-v02-template.xlsx --template hr=tmp/hr/HR-Workflow-AI-v02-template.xlsx`. **The orchestrator must re-run this after B-defs finishes.** The mapping reads `packs/library-*.json` as they are on disk, and `test_checked_in_drafts_match_a_fresh_run` turns red on any drift.

## Exit gate (real numbers)
- 15 packs, 68 workflows, **305 steps = 305 skill rows (AMS 220, HR 85)**. The spec text says "206 + 84"; the current templates have 220 + 85.
- Mapping against the library on disk (17 keyed definitions, B-defs in progress): mapped **55** · partial **51** · cần skill mới **156** · approval **37** · human-done **6**.
- All 15 are valid against `worker-pack.schema.json` and pass `loader.load_pack` offline.
- `--check` after a re-run exits 0, so the output is byte-identical.
- `52 passed in 9.18s` (PG :5434, under the mutex). ruff clean.
- **Red-on-revert:** I reverted "MCP servers come from the referenced definition" (an RSA family definition sits on `rsa-by-project`). `test_rsa_family_definition_brings_its_own_server_into_the_pack` then failed: `assert {'rsa-vaccine…'} == {'rsa-by-proj…'}`. I restored the change afterwards.

## Contracts / shapes
- **Pack:** `schema: 2`, `pack_version 0.1.0`.
  - `pack_id` = `<team>-<code>-<slug>` (the file name).
  - Tenants: `deployment` is `ho_shared` + `tenants` when a worker's workflows span both tenants; otherwise it is `{kind: tenant}` + `tenant_id`. AMS tenants come from Use case.Project (FADS → fptshop; TADS/VADS/LADS/ADS247 → long_chau); coordination workflows fall back to the worker's tenant cell. HR is fixed to both tenants. Only W5 ends up single-tenant (long_chau).
  - `intent_labels` = one per workflow.
  - `requested_by` / `owner_sub` = `TODO_AUTHOR`.
- **mcp_servers:** `{server_key, display_name, token_strategy: "skill_owner_secret", delegation_level (max of the tools), allow_tools}`. It has **no `base_url` and no `tools`**. The tool list is the set of tools the steps really call: the referenced definition's server and tools, plus the reviewed binding for uncovered or new keys.
- **Workflow:** `id` = `wf_<team>_<snake(id)>` (`wf_ams_inc_03_1`, `wf_ams_w1_01`, `wf_hr_01`).
  - `status: tested`, `triggers: [{kind: chat}]`.
  - `source_ref` = `<label>!Worker-Workflow-Skill:<WF>`.
  - `data_purpose` = `TODO_AUTHOR…`, `data_classes: []`.
  - The template's tenant and trigger text go into `description`.
- **Step:** one step per row, `depends_on` = the previous row by TT, `source_ref` = `…#<TT>`. The id is `s<TT:02>_<tool | approval | human_task | skill_type>`.
  - Mapped: `skill_ref` = the definition's `{skill_id, version}`; `params` = its required parameters set to `TODO_AUTHOR`.
  - Partial: as mapped, plus `params.TODO_AUTHOR` listing the uncovered keys.
  - New: `skill_ref` = `todo_new_skill@0.0.0`; `params.TODO_NEW_SKILL` = `{definition_keys, proposed_skill_id, skill_type, mcp{server:[tools]}, credential, token_strategy?}`.
  - Approval rows: `type: approval`, `approver_role: TODO_AUTHOR`, `payload{summary, approver_hint}`.
  - "Người (agent chuẩn bị)…" rows: approval + `guard: TODO_AUTHOR` + `degrade_when_skipped`.
- **Library matching:** a definition answers to `spec.provenance.library_key(s)`. Without that, an MCP definition answers to `mcp:<family>.<tool>` for each of its tools. A row is mapped on an exact key set and partial on the largest proper subset. A definition that would call a tool the reviewed binding did not approve is never matched.

## B-lint over the 15 drafts (`scripts/pack_lint.py drafts/*.json --json`)
**0 of 15 clean**, as expected for skeletons. Findings by check:
- `todo` 407: the markers the author fills in.
- `skill_ref` 207: 156 are `todo_new_skill@0.0.0` (cần skill mới); 51 are partial steps whose `params.TODO_AUTHOR` is not a declared input.
- `intent` 136 and `golden` 68: the author writes these.
- `loader` 35: "calls X which this pack does not declare". The pack v2 server has only `server_key` + `allow_tools`, and the loader still reads `tools[]`. See Integration requests.
- `mcp_tools` 19: argument `TODO_AUTHOR` does not match the tool's input schema.
- `rai` 8: L3 workers need a RAI checklist.

## Integration requests
1. **B-lib2 (loader / writers):** resolve tool declarations for `server_key` + `allow_tools` from the mcp-enabler contract fixture. Today `_tool_index` reads only `tools[]` and `_seed_servers` needs `base_url`, so these are what is behind the 35 `loader` findings.
2. **B-defs:** set `spec.provenance.library_key` on every non-MCP definition (the key strings from `gen-dwf-inventory.definition_keys`, e.g. `notify:fpt-chat`, `form_upload:file`). Without it those definitions cannot be matched. MCP definitions match without it.
3. **Loader discovery:** no change is needed. `available_packs()` globs `packs/*.json` (not recursive), and `pack_path` resolves only `packs/<name>.json`. A test pins this.

## Autonomous decisions
- "HR làm" `form_upload` rows stay skill usages (`form_upload:file`). Only "Người (agent chuẩn bị)" rows become human approval steps, and they add no tool to the pack (R-11).
- A row that needs several definitions (66 rows) stays one step, so the step count equals the row count. It is reported as partial.
- Persona names come from `normalise_persona_name(worker name)`, which yields names like "An Điều Phối TicketAMS". These are valid but should be polished by the author.

## Open questions
- **OQ-gen-1:** a pack has no per-workflow tenant field. For example, `ams-w2` is ho_shared but `INC-03.x` is TADS-only, so every workflow installs in both tenants. Should the schema gain `workflows[].tenants`, or should packs be split?
- **OQ-gen-2:** H8 is installed in both tenants, following the brief ("HR = HO-shared"). The spec says it may be long_chau only.
- **OQ-gen-3:** rows that bind `rsa-vaccine` / `rsa-ict` map to B-defs' `rsa-by-project` family definitions, so they dispatch by the ticket's project and not by the named chain. Is that intended?

## New debt
- P3: the spec's §Tasks T-2 says "206 + 84"; the real count is 220 + 85. The orchestrator should fix it when T-2 is marked done.

## Addendum — 2026-10-24 (orchestrator round 2: `loader` approval findings + library_key regen)
Reproduced with `pack_lint.py drafts/*.json --json`. The 12 findings fall into two groups (§13.3).

**Group B (4): "every approval upstream has no guard".**
- Root: the generator emitted guardless approvals. `mcp_gate.assert_mcp_gate` counts only a GUARDED approval as the gate (pre-TD-1216 auto-approve). The build seam adds `ENFORCED_APPROVAL_GUARD` (`govern_mcp_writes`), but the pack path does not.
- Fix (generator, generic): every approval step gets `guard: mcp_gate.ENFORCED_APPROVAL_GUARD`. Human-task approvals keep `TODO_AUTHOR`.
- Test: `test_every_approval_upstream_of_a_write_is_an_enforced_gate`, ×15 packs. Red on revert: `7 failed, 8 passed`.
- Now 0 findings.

**Group A (8 → still open, NOT a wiring bug).**
- The edges are fine: linear by TT, and every approval row IS an ancestor of the later writes.
- What fails is writes that the template puts before any approval and that the reviewed catalog rates L2 (`jira_add_comment` ×8, `add_attachment` ×9, `jira_create_issue` ×1, `send_employee_message` ×1). That is 19 steps in 16 workflows: wf_ams_inc_03_1/03_2/13_1/20_1, sr_04_1/04_2/11_1/12_1/13_1/15_1/16_1/17_1/18_1/18_2, w1_03, wf_hr_10. `check_approvals` gates only L3/L4, so it passes them.
- Root: the contract fixtures declare these tools `L2` with no `destructive` hint. `mcp_policy.effective_level(destructive=True default)` therefore floors every write to L3, while `dwf_catalog` treats them as L2.
- The fix belongs in the contract, not the generator. Either:
  - (a) A-mock/A-port add `destructive: false` to non-destructive writes (comment, attach, create, message), which keeps L2; or
  - (b) B decides these steps need approval, and the template gains approval rows.

  Adding approvals in the generator would invent process steps the business did not ask for.
- Today lint shows 4 of them. The rest are masked: the loader stops per workflow at the first error.

**Group C (28): new, TODO-class.**
- `rule_table_decision` requires `checks` (an array). The generator fills it with the string `TODO_AUTHOR`, which makes the spec invalid until the author fills it.

**Regen with B-defs `library_key` (18 definitions).**
- Declared `library_key(s)` are now read as alternatives (`rule_table_decision` answers both detect phrases). An undeclared MCP definition stays a composite of its tools.
- Counts: mapped **88** (was 55) · partial **51** · cần skill mới **123** (was 156) · approval 37 · human 6.
- `--check` = 0. `67 passed in 5.54s`. ruff clean.
- pack_lint now: todo 440, skill_ref 174, intent 136, golden 68, loader 32 (28 C + 4 A), mcp_tools 19, rai 8.
