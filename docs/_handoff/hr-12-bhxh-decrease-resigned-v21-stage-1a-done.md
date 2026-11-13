# hr-12-bhxh-decrease-resigned v2.1 — Stage 1 Agent A done (T-13 / R-14)

> Orchestrator: `docs/_handoff/hr-12-bhxh-decrease-resigned-v21.md` · Template: commit `e3d2f0c9`
> (lc-inside-service → lc-leave / lc-leave-request). Nothing committed. PG: **not run** (no Postgres on this machine).

## Harness component / decisions

- Component: **Tool** (registry: pack server + library definition + mock contract) and **Orchestration** (s01 wiring).
- **Old tool removed, as `e3d2f0c9` removed `lc-inside-service`.** `inside.list_resigned_employees` had no consumer
  except this pack (`git grep`), so it left: mock tool + `_comment_resigned` (inside.json), catalog row (dwf_catalog),
  library definition `mcp_inside_list_resigned_employees@1.0.0` (library-inside.json), `S2A_DEFS` entry. Its synthetic
  data moved **unchanged** into the new fixture. Rows already installed in a DB are not touched by a seed (no removal
  path in `seed_library_entries`) — retire them with `skills.lifecycle.deprecate_skill` (open issue 3).
- **New library definition** `mcp_lc_inside_hr_get_resigned_employees@1.0.0` (skill_id = `mcp_<server>_<tool>` in snake
  case: `SKILL_ID_RE = ^[a-z][a-z0-9_]{0,80}$` refuses camelCase). Inputs stay `from_date` / `to_date` (workflow
  vocabulary); the operation maps them to `fromDate` / `toDate` — same pattern as `hr-leave-request`
  (`"leaveTypeCode": "${leave_type}"`). So step s01 `params` are unchanged; only `skill_ref` changed.
- **token_strategy = `user`** — what the `e3d2f0c9` pattern implies (lc-leave / lc-leave-request use `user`; aegis
  exchanges the requester's token for lc-sso). Consequence: publish no longer needs an owner credential (the PG test
  was updated accordingly) and **a scheduled run (no person) cannot call aegis = OQ-14**, still open for B + team aegis.
- **Mock input schema = real tools/list + `"additionalProperties": false`**: `contract.validate_fixture` refuses any
  input schema without it (the lc-leave fixtures carry it too). Everything else on the wire (name, description,
  inputSchema properties/required, no annotations, no outputSchema) is the CI probe verbatim; pinned by a test.
- `dwf_catalog.py` was exactly at its 500-LOC budget (staged size gate BLOCKs above it): the old `inside` row (+ its
  comment) was replaced by the new `lc-inside-hr` server (2 lines, trailing comment), net 0 → 500 LOC.
  `PACK_TOOL_USE` not extended (the pack had no entry before either; the doc builders take pack use from the packs).
- `tools/mcp_mock/__init__.py` not touched: a fixture file IS the registration (`server_keys()` globs `fixtures/*.json`);
  `e3d2f0c9` only edited two docstrings there.

## Files changed (mine only)

| File | Change |
|---|---|
| `tools/mcp_mock/fixtures/lc-inside-hr.json` | **new** — aegis-shaped (`wire`: `/mcp/lc-inside-hr`, no annotations/outputSchema/structuredContent), one tool `getResignedEmployees` |
| `tools/mcp_mock/fixtures/inside.json` | − tool `list_resigned_employees`, − `_comment_resigned` (13 tools left) |
| `services/runtime/workforce_seed/packs/library-inside.json` | − `mcp_inside_list_resigned_employees`, + `mcp_lc_inside_hr_get_resigned_employees` (same position), + `_comment` line |
| `services/runtime/workforce_seed/packs/hr-bhxh-decrease.json` | `mcp_servers` + step `s01_list_resigned.skill_ref` only |
| `infra/eks/mcp-mocks.yaml` | + Deployment/Service `mcp-mock-lc-inside-hr` (copy of lc-leave-request block; label `mcp-transport: aegis`), header comment |
| `docs/specs/_tools/dwf_catalog.py` | `inside.list_resigned_employees` row → new server `lc-inside-hr` / `getResignedEmployees` |
| `docs/integrations/mcp-tool-contracts.html`, `mcp-requirements.html`, `mcp-requirements.xlsx` | regenerated with their builders (both were byte-fresh before my change) |
| `services/tests/test_mcp_catalog_aegis.py` | + 3 offline tests (lc-inside-hr wire / contract / arguments) |
| `services/tests/test_hr_bhxh_decrease_pack.py` | STEPS s01, `test_one_read_tool_and_nothing_is_submitted` rewritten, + `test_s01_maps_the_run_window_onto_the_aegis_argument_names`, PG test renamed + rewritten, unused imports/`vault` fixture dropped |
| `services/tests/test_mcp_mock_catalog.py` | `lc-inside-hr` in the aegis-shaped "outside the contract" set |
| `services/tests/test_mcp_conformance_checker.py` | `lc-inside-hr` never a contract key |
| `services/tests/test_wf_readiness.py` | HR-12 server `inside` → `HR12_SERVER = "lc-inside-hr"` (gap subject `mcp_endpoints[lc-inside-hr,ci]`) |
| `services/tests/test_s2a_library_defs.py` | `S2A_DEFS["library-inside"]` drops the removed definition; docstring |

## Pack JSON (exact)

```json
"mcp_servers": [
  {
    "server_key": "lc-inside-hr",
    "display_name": "Inside — nhân viên nghỉ việc (aegis lc-inside-hr)",
    "base_url": "http://mcp-mock-lc-inside-hr.agentos.svc.cluster.local:8000/mcp/lc-inside-hr",
    "transport": "aegis",
    "token_strategy": "user",
    "delegation_level": "L0",
    "timeout_s": 30,
    "allow_tools": ["getResignedEmployees"]
  }
]
```

```json
{
  "id": "s01_list_resigned",
  "title": "Lấy người nghỉ việc trong kỳ từ Inside",
  "type": "ai_generated",
  "depends_on": [],
  "skill_ref": {"skill_id": "mcp_lc_inside_hr_get_resigned_employees", "version": "1.0.0"},
  "params": {"from_date": "${from_date}", "to_date": "${to_date}"}
}
```

Library operation: `{"kind": "fetch", "params": {"source": "mcp", "server": "lc-inside-hr", "tool": "getResignedEmployees",
"idempotency": "none", "arguments": {"fromDate": "${from_date}", "toDate": "${to_date}"}}}`; outputs `totalEmployee`
(integer), `data` (array); `credential: required`, L0; `library_key = mcp:lc-inside-hr.getResignedEmployees`.
Compiled s01 (`compiled_definition`): `mcp_call` server `lc-inside-hr`, tool `getResignedEmployees`, effects `read`,
arguments `{"fromDate": "${from_date}", "toDate": "${to_date}"}`.
On CI the seed writes `<AGENTOS_MCP_AEGIS_BASE_URL>/mcp/lc-inside-hr` (= `https://ci-aegis.frt.local/mcp/lc-inside-hr`).

## Mock shape (`lc-inside-hr.json`)

- `tools/list` (wire): `[{name: "getResignedEmployees", description: <CI text verbatim>, inputSchema: {type: object,
  required: [fromDate, toDate], additionalProperties: false, properties: {fromDate: {type: string, description: …},
  toDate: {…}}}}]` — no annotations, no outputSchema.
- Governance (seeded, not on the wire): `effects: read`, `delegation_level: L0`, `idempotency: none`, annotations
  readOnly (same as the old tool) — a hint-less aegis refresh keeps the seeded label (existing rule).
- `output_schema` (platform contract the hub validates the text answer against) = the R-1 18-field contract, byte-equal
  to the removed inside tool's. `fixtures.default` + `fixture_overrides` (2026-08-31 / 2026-09-30 / 2026-12-31) moved
  unchanged; `fixture_by_argument: "fromDate"`. All synthetic (`*-MOCK-*`), PII-shape test passes.

## Tests added / changed (ids — must run on EKS with PG, `scripts/test-eks.sh`)

New:
- `services/tests/test_mcp_catalog_aegis.py::test_lc_inside_hr_mock_publishes_the_real_tools_list`
- `services/tests/test_mcp_catalog_aegis.py::test_lc_inside_hr_answers_the_resigned_contract_field_for_field`
- `services/tests/test_mcp_catalog_aegis.py::test_lc_inside_hr_mock_refuses_the_arguments_aegis_refuses` (2 params)
- `services/tests/test_hr_bhxh_decrease_pack.py::test_s01_maps_the_run_window_onto_the_aegis_argument_names` (includes the contract trial of the new definition)

Changed:
- `services/tests/test_hr_bhxh_decrease_pack.py::test_the_steps_and_skill_versions_are_pinned_and_no_step_is_a_model`
- `services/tests/test_hr_bhxh_decrease_pack.py::test_one_read_tool_and_nothing_is_submitted`
- `services/tests/test_hr_bhxh_decrease_pack.py::test_installs_in_both_tenants_and_publishes_without_an_owner_credential` (**PG**; was `…_publishes_only_once_bound`; also asserts the seeded `mcp_servers` row: transport aegis, token_strategy user, mock URL)
- `services/tests/test_mcp_mock_catalog.py::test_only_the_aegis_shaped_mocks_are_outside_the_contract`
- `services/tests/test_mcp_conformance_checker.py::test_contract_keys_select_by_wire_data`
- `services/tests/test_wf_readiness.py::test_wf_hr_12_reports_every_known_stage_2_gap`, `::test_wf_hr_12_verified_inside_closes_only_the_endpoint_gap`
- `services/tests/test_s2a_library_defs.py` (all; PG one: `::test_s2a_definitions_are_trialled_and_published_in_both_tenants`)

Full files to run on EKS: `test_mcp_catalog_aegis.py test_hr_bhxh_decrease_pack.py test_mcp_mock_catalog.py
test_mcp_mock_contract.py test_mcp_conformance_checker.py test_mcp_tool_contracts_doc.py test_mcp_requirements_doc.py
test_wf_readiness.py test_s2a_library_defs.py test_kind_aegis_egress.py test_workflow_golden_run.py
test_dwf_lib2_loader_servers.py test_mcp_mock_multi_server.py`.

## Checks run (output)

```
$ .venv/bin/ruff check docs/specs/_tools/dwf_catalog.py services/tests/test_mcp_catalog_aegis.py \
    services/tests/test_mcp_mock_catalog.py services/tests/test_mcp_conformance_checker.py \
    services/tests/test_hr_bhxh_decrease_pack.py services/tests/test_wf_readiness.py services/tests/test_s2a_library_defs.py
All checks passed!
$ python -m py_compile docs/specs/_tools/dwf_catalog.py            → ok
$ python3 -m json.tool <f> > /dev/null   (library-inside.json, hr-bhxh-decrease.json, lc-inside-hr.json, inside.json) → all ok
$ bash scripts/secret-scan.sh <15 changed files>
BLOCK=0  WARN=0  INFO=1   (pre-existing test_wf_readiness.py:711 fixture DSN, whitelisted)   CLEAN
$ python scripts/pack_lint.py packs/hr-bhxh-decrease.json packs/library-inside.json --gateway-values …/values-local.yaml
  hr-bhxh-decrease: 1 finding [rai] (pre-existing: RAI record A signs) · library-inside: OK · values-local: OK
$ contract.validate_fixture(lc-inside-hr) → valid; contract trial of the new definition on the mock → == gate_signature
$ wc -l docs/specs/_tools/dwf_catalog.py → 500 (budget 500)
```

pytest cannot start here (conftest connects to PG at import). Instead the **offline** test functions of 14 modules were
called directly by a scratch runner (no conftest; PG / `db` / `pg_*` tests skipped): **989 PASS, 3 FAIL**:
- 2× `test_hr_bhxh_decrease_pack::test_the_golden_passes_every_r8_gate_in_both_tenants[fptshop|long_chau]` —
  **expected, stage 2 (golden is Agent D's file)**: only `calls.inside.list_resigned_employees` (expected 1, observed 0)
  and the evidence `tools: ["inside.list_resigned_employees"]` fail; every data field (fields_ok 5/6) still passes, i.e.
  the moved fixture data reaches every later step unchanged.
- 1× `test_wl_hr_library_defs::test_the_hr_drafts_need_only_the_declared_new_definitions` — pre-existing, unrelated
  (`tmp/ams/AMS-Top20-usecase-v02-template.xlsx` missing on this machine).
Also passed offline: `test_mcp_tool_contracts_doc` (incl. committed HTML current), `test_mcp_requirements_doc` (6),
`test_kind_aegis_egress` (helm present: the new mock Service/pod is reachable by the api egress rule).
`tools/mcp_mock` selftest (`python -m tools.mcp_mock.server --selftest`) **not run**: needs the `mcp` SDK, which only
the mock's Docker image has (not in `.venv`); it runs in the image build on EKS.

## Open issues / for the next stages

1. **Stage 2 (Agent D) must update the goldens** `wf_hr_bhxh_decrease.jsonl` + `_broken.jsonl`:
   `golden_config.mock_servers` → `{"lc-inside-hr": "http://mcp-mock-lc-inside-hr.agentos.svc.cluster.local:8000"}`
   (own Service, root `/__fixture` etc. as for lc-leave), `calls.inside.list_resigned_employees` →
   `calls.lc-inside-hr.getResignedEmployees`, evidence `tools` → `["lc-inside-hr.getResignedEmployees"]`, and the
   `_comment` text. The mock keys overrides on `fromDate` (same dates as before). Also the pack `_comment[1]`
   ("Inside list_resigned_employees … qua aegis") is stale — left for D (outside my allowed pack region).
2. **OQ-14 (open, B + team aegis):** `token_strategy: user` follows `e3d2f0c9`; the monthly schedule trigger (R-11
   "lượt theo lịch chạy được") has no person, so `_resolve_token` refuses (`reason=auth`) until OQ-14 picks a token for
   unattended aegis runs. Manual/chat runs by an SSO-signed-in HR user work (CI probe with a token: HTTP 200).
3. **Retire installed rows of `mcp_inside_list_resigned_employees@1.0.0`** on CI (operator: `skills.lifecycle.deprecate_skill`)
   — the seed never deletes a definition. Suggest a ledger line (TECHDEBT.md is not in my file list).
4. **Stale names outside my file list** (harmless, not callable any more): `list_resigned_employees` in the inside
   per-tool CEL rule of `infra/helm/agentos-mcp-gateway/values-local.yaml:97` and
   `docs/devops-deployment/ci-factory-config-diffs/mcp-gateway.values-ci.yaml:81`; `docs/integrations/inside-hr-api-requests.md:9`
   still says AgentOS uses `inside.list_resigned_employees`. Orchestrator: drop / reword them (or ledger).
5. Docs (`mcp-tool-contracts.html`, `mcp-requirements.*`) must be **regenerated again after stage 2** if D changes pack
   steps that read s01 fields (`test_mcp_tool_contracts_doc::test_build_is_deterministic_and_committed_file_is_current`).
6. Spec text still to sync by the orchestrator (not my file): §Tasks T-13 status; R-14 "Tool cũ … rời khỏi pack này" is
   now stronger — the tool also left the mock/catalog/library (as e3d2f0c9 did with lc-inside-service).
