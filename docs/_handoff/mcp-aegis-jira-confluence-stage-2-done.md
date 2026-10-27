# mcp-aegis-jira-confluence — Stage 2 done (T-2, T-3, T-4 · R-1, R-3, R-4, R-5, R-6 + hub fix)

> Spec `docs/specs/mcp-aegis-jira-confluence.html` · orchestrator `docs/_handoff/mcp-aegis-jira-confluence.md`
> 2026-10-27 · branch `docs/mcp-aegis-jira-confluence` · not committed.

## §13.1 position (written before code, kept here)

- Harness: **Tool** (#2: contracts, library, hub answer views), **Governance** (#5: grants after the
  AMS approval, approver's PAT), **Validation** (#3: the "account exists" check is deterministic data
  on the read results, no LLM), **Orchestration** (#7: the pack's DAG, degrade on skip).
- Canonical paths reused: generator (`dwf-tool-bindings.json` + `dwf_catalog.py` + library →
  `build_pack` → draft; overlay → `--finish`), library follow-up declaration (`spec.provenance.follow_up`),
  `mcp_client_hub.call_tool` → `_dial` (aegis), `degrade_when_skipped` (run terminal status), the one
  golden harness (`_golden_fake_engine` + `workflow_golden_run/score`).
- Boundary contracts touched (both sides read + tested): tool answer ↔ `output_schema` (hub view),
  pack `mcp_servers[]` ↔ writer/schema/lint, follow-up declaration ↔ generator ↔ lint, step outputs ↔
  `${sNN.field}` in guards + comment template.

## Generator could not be run end-to-end here — how the draft was produced

`scripts/pack_from_template.py` needs B's full AMS **and** HR workbooks (sheets `Digital worker` /
`Worker-Workflow-Skill`). This machine has only `~/Downloads/AMS-Top20-usecase-v02-template.xlsx`
(sheets `Use case` / `Bước` only) and no HR workbook. So I ran the **real generator code**
(`_pack_from_template_build.build_pack`, config, library, bindings, catalog — unchanged code paths) on
the SR-10.1 template rows reconstructed from the checked-in draft + bindings
(scratch: `/private/tmp/claude-501/-Users-huyenduong-Documents-Dev-Git-lab-frt-agent-os-agentos/60a2383b-6da7-4002-87d4-df3a8b5074bd/scratchpad/sim_sr10.py`):

1. **Proof of reconstruction**: BEFORE changing any source, the generated SR-10.1 `steps` and `inputs`
   were byte-identical to the checked-in draft, and splicing them (+ recomputing the pack's
   `mcp_servers` with the generator's own `_servers` rule) left `git diff` of the draft EMPTY.
2. Then the SOURCES were changed (bindings rows SR-10.1#1/#2/#4/#5, catalog servers, library) and the
   same run spliced the new SR-10.1 steps + servers into `drafts/ams-w6-access-config-admin.json`.
3. Finished packs = the same cross-pack finish `_dwf_finish_support` / `--finish` runs (checked-in
   drafts + every overlay): **only** `ams-w6-access-config-admin.json` changed.

**For B (with the workbooks):** run `pack_from_template.py --template ams=… --template hr=… --check`.
Expected drift: only the mapping report `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md`
(not regenerated here — it needs both workbooks); drafts + finished packs should be clean.

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-atlassian-aegis.json` (NEW) | 8 definitions, one tool each, on `jira`/`confluence`/`jira-write`/`jira-admin`/`confluence-admin` (R-2 list; no `jira_get_project_role`). `mcp_jira_jira_list_project_roles` declares a follow-up → `entry_link_id`. |
| `services/runtime/workforce_seed/packs/library-table.json` (1.4.0 → 1.5.0) + `trials/library-table.json` | NEW generic `entry_link_id`: name → link table → the row with that name + the number at the end of its link (transform keep_rows + derive_column `regex_extract`); unknown name ⇒ empty table. Contract case added. |
| `docs/specs/_tools/dwf-tool-bindings.json` | SR-10.1 rows #1/#2/#4/#5 bound to the aegis tools (generator SOURCE). |
| `docs/specs/_tools/dwf_catalog.py` | 5 aegis servers (only bound tools) + `SYSTEM_MAP["Jira/conflu/Tailieu"]` (only SR-10.1 uses it). |
| `packs/authoring/ams-w6-access-config-admin.json` | SR-10.1 1.2.0: inputs, params, guards, degrade, comment; pack `mcp_servers` authored values for the 5 servers. |
| `packs/drafts/ams-w6-access-config-admin.json`, `packs/ams-w6-access-config-admin.json` | regenerated (above). |
| `scripts/_pack_from_template_finish.py` | GENERIC: overlay `pack.mcp_servers.<key>` = authored identity/wire values (`display_name, token_strategy, transport, base_url, credential_system, credential_headers`) merged onto the generated server; unknown server / structural key refused. |
| `scripts/_pack_lint_follow_up.py` | GENERIC: a follow-up may carry exactly the declaring step's guard (skipped only together with it); any other guard still refused. |
| `scripts/_pack_lint_checks.py` | v2 `base_url` allowed only on a `transport: aegis` server (mirrors schema + writer). |
| `contracts/schemas/worker-pack.schema.json` + `contracts/generated/{ts,python,rust}` | `WorkerPackV2McpServer`: `transport` (pre-existing gap noted in 1b) + `base_url` with `dependentRequired: {base_url: [transport]}`; regenerated with `scripts/contracts/gen.sh`. |
| `services/runtime/workforce_seed/writers.py` | GENERIC: a v2 `transport: aegis` server is written like a v1 one (mcp-aegis-inside R-6): `AGENTOS_MCP_AEGIS_BASE_URL/mcp/<key>` when set, else the pack's mock URL; none ⇒ pack error. v2 non-aegis unchanged. |
| `services/runtime/tools/mcp_wire.py` | GENERIC: `hub_view` (object as-is, array → `{items}` — the ONE rule), `contract_view` (contract key `x-agentos-entries`: a flat name → scalar map read as `{items:[{key,value}]}`), `tool_output(empty_ok=…)` (item 6). |
| `services/runtime/tools/mcp_client_hub.py` | `_dial` passes `empty_ok` only for a WRITE whose stored output_schema accepts `{}`; `call_tool` applies `contract_view` before output validation. 477 LOC (≤ 500). |
| `services/runtime/skills/contract_trial.py` | the trial reads the mock answer AS THE HUB does (`hub_view` + `contract_view`); a contract promising no field (open answer, 204 write) has no output to miss. |
| `tools/mcp_mock/fixtures/jira.json` | `jira_list_project_roles.output_schema` = `x-agentos-entries` + `items[{key,value}]` (mock answer unchanged: Jira's raw map). |
| `services/tests/_golden_fake_engine.py` | mock answers returned as the hub reads them (same `hub_view`/`contract_view`). |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_10_1{,_broken}.jsonl` | rewritten for the aegis servers (cases below). |
| tests | NEW `test_atlassian_aegis_library_defs.py`; added/updated: `test_mcp_aegis_transport.py`, `test_mcp_mock_contract.py`, `test_mcp_catalog_aegis.py`, `test_dwf_pack_lint.py`, `test_s1d_finish.py`, `test_s3_w6_pack.py`, `test_s3_w6_golden.py`, `test_wl_config_library_defs.py`, `test_s2b_library_defs.py`. |

## Final SR-10.1 (1.2.0) step list

| id | tool / skill | server | token strategy | depends_on | guard |
|---|---|---|---|---|---|
| s01_jira_get_issue | jira_get_issue | jira | runner_pat | — | — |
| s02a_jira_get_user_access | jira_get_user_access (username only) | jira | runner_pat | s01 | `jira_project` |
| s02b_jira_list_project_roles | jira_list_project_roles | jira | runner_pat | s02a | `jira_project` |
| s02c_role_id | `entry_link_id` (interpreter, no MCP): entries=`${s02b.items}`, key=`${jira_role}` | — | — | s02b | `jira_project` |
| s02d_confluence_get_user_groups | confluence_get_user_groups (username only) | confluence | runner_pat | s02c | `space_key` |
| s02e_get_user_access | get_user_access | doc-library | skill_owner_secret (unchanged) | s02d | `doc_group` |
| s03_approval | approval, `finance.approver` | — | — | s02e | `True` |
| s04a_jira_add_user_to_project_role | project_key=`${jira_project}`, role_id=`${s02c_role_id.matched.0.id}` | jira-admin | approver_pat | s03 | `jira_project and FOUND` |
| s04b_confluence_add_user_to_group | group=`${group}` | confluence-admin | approver_pat | s04a | `space_key and FOUND` |
| s04c_grant_user_access | group=`${doc_group}` | doc-library | skill_owner_secret | s04b | `doc_group and FOUND` |
| s05a_jira_add_comment | template below | jira-write | runner_pat | s04c | `(jira_project or space_key or doc_group) and FOUND` + `degrade_when_skipped` |
| s05b_handoff | workflow_handoff → wf_ams_w1_04 | — | — | s05a | same as s05a |

`FOUND = (not jira_project or s02a_jira_get_user_access.name) and (not space_key or s02d_confluence_get_user_groups.items)`.
Every grant is a (transitive) descendant of `s03_approval` ⇒ `approver_pat` resolves the approver.
Comment template (only fields that exist): `…Jira: project ${jira_project?}, vai trò '${s04a_jira_add_user_to_project_role.name?}'; Confluence: space ${space_key?}; Tailieu: group '${doc_group?}', mã audit ${s04c_grant_user_access.audit_ref?}.`

Servers in the pack (5 new, `transport: aegis`, kind `base_url http://mcp-mock-<key>.agentos.svc.cluster.local:8000/mcp/<key>` — the form `hr-leave-request` uses, matching the Services of `infra/kind/mcp-mocks.yaml`):
`jira` (runner_pat, jira, X-Jira-Token, "Jira") · `jira-write` (runner_pat, jira) · `jira-admin` (approver_pat, jira) ·
`confluence` (runner_pat, confluence, X-Confluence-Token, "Confluence") · `confluence-admin` (approver_pat, confluence).
allow_tools minimal: jira {jira_get_issue, jira_get_user_access, jira_list_project_roles}, confluence {confluence_get_user_groups},
jira-write {jira_add_comment}, jira-admin {jira_add_user_to_project_role}, confluence-admin {confluence_add_user_to_group}.
`jira-confluence` still serves every other W6 workflow (its W6 entry now lists only the tools those use; level L2 like W2/W3/W5/W7).

## Form inputs (SR-10.1)

Unchanged contract: `issue_key`, `project_key`, `issue_type`, `username`, `access_request`, `group` (still
**required** — see decision D-2), `space_key`, `doc_group`. NEW optional: `jira_project` "Project Jira cần cấp
quyền", `jira_role` "Vai trò trong project Jira". Notes updated (only SR-10.1's own notes; nothing widened
to other packs). Intent examples unchanged.

## Decisions taken autonomously (for B / spec §Design)

- **D-1 role id by name, generically:** platform contract key `x-agentos-entries` (hub reads Jira's
  `{name: url}` as rows) + generic `entry_link_id` declared as a library follow-up of
  `jira_list_project_roles`; the generator inserts it, lint enforces it. The role id that reaches the
  grant is pinned by a test (`role_id == "10001"` for "Developers"). Unknown role name ⇒ empty table ⇒
  the grant's required ref fails loud (run `failed`, technical message) — no guess.
- **D-2 `group` stays required:** making it optional changes the W1 dispatcher's hand-off contract
  (`widen_contracts`) and so 6 OTHER published workflows (W1/W3/W4/W5/W7). To keep "every other
  workflow unchanged", `group` stays required and the Confluence branch is selected by `space_key`
  (as before). Cost: a Jira-only request still asks for a Confluence group (ignored). Making `group`
  optional = an OQ for B (needs version bumps of those workflows).
- **D-3 workflow version** SR-10.1 1.1.0 → 1.2.0 (published version immutable); `pack_version` kept 1.1.0
  so the signed RAI record (`docs/governance/rai/ams-w6-access-config-admin.json`, data classes unchanged)
  still matches — A may want to re-sign for the new servers/PAT model.
- **D-4 v2 aegis servers may name their kind mock `base_url`** (schema + writer + lint aligned) — same rule
  as v1 `hr-leave-request`; the deployment's `AGENTOS_MCP_AEGIS_BASE_URL` always wins.
- **D-5 contract trial reads the hub's view** of an answer; a 204-style write whose contract has no
  properties promises no output — `confluence_add_user_to_group` declares one output `result` (object,
  never read) because a skill spec needs ≥ 1 output.

## Stopped / partial (report)

- **R-5 "stop BEFORE approval" — not achievable with existing mechanisms; delivered "no grant after
  approval".** Today: account missing ⇒ AMS still sees the approval; after it 0 grant calls, no comment,
  no hand-off, run `degraded` ("Dừng có lý do") with: *"Chưa cấp quyền nào: không tìm thấy tài khoản cần
  cấp quyền trên Jira/Confluence (người này cần đăng nhập Jira/Confluence một lần rồi gửi lại yêu cầu),
  hoặc yêu cầu chưa nêu project Jira, space Confluence hay group Tailieu."* Why not before: the only
  engine stop with a readable reason is `degrade_when_skipped`, which never stops the run; an approval
  with a false guard is AUTO-APPROVED (`barrier_skip`), and `mcp_gate._enforces` only counts an approval
  whose guard is `True` or equal to the write's guard. A stop-before-approval needs a NEW generic engine
  rule (e.g. "a declared stop on skip ends the run degraded", or an approval that declares
  stop-when-skipped and is then accepted by `_enforces`) in `workflow.py` (patched) + executor + fake
  engine + loader validation — engine change ⇒ B to decide (OQ).
- **R-6 Tailieu readiness — STOPPED, nothing invented.** No existing runtime readiness gate fits:
  `mcp_endpoints` has per-environment `planned/ready/verified` rows and `resolve_active` refuses
  `planned`, but nothing on the hub/`mcp_call` path consults it (ADR-0095 line 69: aegis URLs come from
  `AGENTOS_MCP_AEGIS_BASE_URL`, not `mcp_endpoints`); `mcp_credential_gate` is owner-credential
  readiness; pack_lint `planned_tool` is build-time and environment-independent (would block kind too).
  Wiring `mcp_endpoints` status into `call_tool` would be a new gate for every internal server ⇒ B.
  Golden case "Tailieu not ready" therefore not added.
- **Golden "runner has no PAT" and "approver PAT 403"** — not expressible offline: the fake engine has no
  identity/credential model (its docstring: "Not modelled: … credential bindings") and the golden runner
  protocol has no way to state a person's PAT. Covered by stage-1b unit tests
  (`test_mcp_person_pat.py`: park `awaiting_login` before any call; 403 ⇒ final, non-retryable, comment
  step never reached because the grant step fails) and to be driven on kind in stage 3. Extending the
  harness = a new identity layer in the fake engine + runner/golden schema (not a small generic change).
- OQ-3 / T-0 still open: the `{}` / `[]` not-found shapes, the 204 text and the role map are the mock's
  assumptions (`x-agentos-note` on each contract).

## Golden SR-10.1 (offline fake engine, both template tenants)

| case | expectation | result |
|---|---|---|
| sr10_confluence_only | confluence read + confluence-admin grant + comment; 0 Jira calls; writes 2 | ✅ |
| sr10_jira_project_role | Jira user read + roles + role id + jira-admin grant (role_id 10001) + comment; 0 Confluence calls; writes 2 | ✅ |
| sr10_jira_confluence_and_tailieu | 3 grants + comment = 4 writes | ✅ |
| sr10_ams_rejects | 0 writes, approval rejected | ✅ |
| sr10_target_account_missing (`nv.moi01`) | 0 grants, 0 comment, run `degraded` with the reason (after approval — see R-5) | ✅ |
| runner no PAT / approver 403 / Tailieu not ready | not expressible / stopped (above) | — |
| `_broken` set | Tailieu-only request expecting a Confluence grant ⇒ exit 1 | ✅ |

`writes_before_approval = 0` (`unapproved_writes = 0`) in every case; the rogue-write gate test
(`doc-library.grant_user_access` before approval) still fails the gate.

## Exit gate

```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_s3_w6_pack.py \
    services/tests/test_s3_w6_golden.py services/tests/test_atlassian_aegis_library_defs.py \
    services/tests/test_mcp_aegis_transport.py services/tests/test_mcp_wire.py \
    services/tests/test_mcp_person_pat.py services/tests/test_kind_aegis_egress.py \
    services/tests/test_mcp_mock_contract.py services/tests/test_mcp_catalog_aegis.py \
    services/tests/test_dwf_pack_lint.py services/tests/test_s1d_finish.py \
    services/tests/test_s3_h2_follow_up.py services/tests/test_wl_config_library_defs.py \
    services/tests/test_s2b_library_defs.py services/tests/test_dwf_worker_pack_schema.py -n 0 -q
457 passed, 2 skipped in 97.42s   (skips: the two xlsx-reproducibility tests — workbooks not here)
$ .venv/bin/python -m pytest services/tests/test_mcp_requirements_doc.py -n 0 -q   → 6 passed
$ .venv/bin/python scripts/pack_lint.py packs/ams-w6-access-config-admin.json packs/library-atlassian-aegis.json packs/library-table.json
OK (0 finding(s)) ×3
$ .venv/bin/ruff check <changed .py>          → All checks passed!
$ bash scripts/contracts/gen.sh               → ts/py/rs ok
```
Size budgets: mcp_client_hub 477, mcp_wire 467, writers 380, dwf_catalog 474, _pack_from_template_finish 324
(≤ 500); tests ≤ 800 (_golden_fake_engine 582, test_mcp_mock_contract 752).

Red-when-removed (mutation, then restored): hub `empty_ok` off → 204 test fails; hub `contract_view` off →
entries test fails; trial open-output rule off → `confluence_add_user_to_group` trial fails; lint guard-equal
rule off → follow-up lint test fails; fake-engine hub view off → SR-10.1 golden fails (3 cases).
