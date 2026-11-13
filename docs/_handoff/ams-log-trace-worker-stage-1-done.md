# ams-log-trace-worker — stage 1 done

## S1-A — T-2b `path_template_lookup@1.0.0` (generic table skill)

**Harness component:** Context (deterministic join step), op kind of skill_type `transform`.
Template used: `table_lookup` (merge join) + `interval_continuity`/`comment_staleness` (own op kind + registration).

### Files changed
- NEW `services/runtime/operations/path_template_lookup.py` — op kind `path_template_lookup` (reuses merge.py helpers: `_with_marker`, `_joined_lineage`, `_keep_integer_columns`, `_free_indicator_name`).
- NEW `services/tests/test_path_template_lookup.py` — 19 pure unit tests.
- Registration (op kind must be known in 4 places, same as `interval_continuity`):
  `services/runtime/operations/__init__.py` (import), `services/runtime/ai/intake_mapper.py` (`_OP_KIND_TO_SKILL_TYPE` → transform),
  `services/runtime/skill_types/__init__.py` (`SKILL_TYPE_OP_FAMILY["transform"]`),
  `services/runtime/specs/schemas/operation_kinds.schema.json` (kind enum + `params_path_template_lookup` + if/then).
- `services/runtime/workforce_seed/packs/library-table.json` — entry `path_template_lookup@1.0.0`, pack_version 1.12.0 → 1.13.0, `_comment` line 1.13.0; `provenance.library_key = "mapping:tra theo mẫu path"`.
- `services/runtime/workforce_seed/packs/trials/library-table.json` — contract case (required: `test_library_packs_trial_green` trials every library entry).
- `services/tests/test_s2b_library_defs.py` (pack_version assert 1.13.0), `services/tests/test_op_family.py` (transform family + new kind).

### Contract
- Op: `kind: path_template_lookup`, `input_ref: [rows, catalog]` (exactly 2 tables).
- Params: `left_method`, `left_path`, `right_method`, `right_template` (required column names), `strip_query` (bool, default true).
- Skill inputs: `rows` (table), `catalog` (table) + the 5 const params; output `rows_mapped` (table).
- Output shape: every input row once, input order, + catalog columns (pandas left merge, colliding names `_x`/`_y` like table_lookup),
  `_join_status` = `both` | `left_only` | `ambiguous` (same column/values as table_lookup + `ambiguous`), `_path_vars` = dict of template vars (matched) else `None`. Name collision ⇒ `_join_status_2` style suffix (merge rule).
- Matching: `{name}` = `[^/]+` (one segment piece), literals re.escape'd, case-sensitive; method case-insensitive, catalog `*` = any; trailing `/` ignored; templates bucketed by segment count; results memoised per (method, path).
- Specificity: rank = (literal segments, exact method over `*`). Autonomous decision: exact method beats `*` at equal literal count (else `* /x` + `GET /x` would always be ambiguous). Tie ⇒ `ambiguous`, no catalog columns.
- Fail-loud `OperationError`: not 2 tables; missing configured column; empty catalog method/template; template > 512 chars; unbalanced braces; var name not `[A-Za-z_][A-Za-z0-9_]{0,63}`; repeated var — all name the catalog row ("bảng mẫu dòng N").

### Verification (run 2026-11-05, local, `--noconftest` — op is pure)
- `ruff check` (7 changed py files): All checks passed. `json.tool` on library-table.json, trials/library-table.json, operation_kinds.schema.json: OK.
- `pytest services/tests/test_path_template_lookup.py -o addopts='' --noconftest`: **19 passed** (default conftest refuses without AGENTOPS_TEST_PG_URL).
- `test_library_packs_trial_green[library-table:path_template_lookup@1.0.0]` + `test_s2b_library_defs` (non-PG tests): pass.
- `test_op_family.py::test_op_family_lookup` RED **pre-existing**: the expected set lacks `actor_readiness` (already in `SKILL_TYPE_OP_FAMILY` on HEAD) — not fixed (out of scope); not proven on clean baseline.
- Chưa kiểm: PG-backed tests (`*_trialled_and_published_*`, pack install) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR (`scripts/test-eks.sh services/tests/test_path_template_lookup.py services/tests/test_s2b_library_defs.py services/tests/test_library_packs_trial_green.py services/tests/test_op_family.py`).

## S1-B — T-1 (AgentOS side) contract of aegis MCP server `ict-log-read`

**Harness component:** Tool (registry contract + mock) + Security (allowlisted output, no body).
Templates: `library-ict-sales.json`, `fixtures/ict-order-read.json`, `mcp-mocks.yaml` ict-order-read block, `test_ict_sales_library_defs.py`.

### Files changed
- NEW `services/runtime/workforce_seed/packs/library-ict-log.json` — pack `library-ict-log` 1.0.0, ho_shared fptshop + long_chau, 4 skills `mcp_ict_log_read_search_{rsa_order,rsa_ecom,einvoice,payment_gateway}_logs@1.0.0` (published, fetch, L0, credential required, `library_key mcp:ict-log-read.<tool>`, arguments `phrase/from/to/size` ← `${phrase}/${from}/${to}/${size}`).
- NEW `tools/mcp_mock/fixtures/ict-log-read.json` — aegis wire (`/mcp/ict-log-read`, no annotations/outputSchema), 4 tools, `fixture_by_argument: phrase`.
- `services/runtime/workforce_seed/packs/sync/manifest.json` — `library-ict-log` appended to `libraries`.
- `infra/eks/mcp-mocks.yaml` — Deployment + Service `mcp-mock-ict-log-read` (copy of ict-order-read, `mcp-transport: aegis`).
- NEW `services/tests/test_ict_log_library_defs.py` — 21 tests.
- Outside the assigned list (needed, else the mock-catalog suite is red — every served fixture tool must be in the factory catalog): `docs/specs/_tools/dwf_catalog.py` (server row `ict-log-read`, 4 read L0 tools), `docs/specs/_tools/dwf_server_notes.py` (note), `services/tests/test_mcp_mock_catalog.py` (aegis-shaped set + `ict-log-read`).

### Contract v1
- Tools (index fixed per tool at aegis, AD-6): `searchRsaOrderLogs` (rsa-v2), `searchRsaEcomLogs` (rsa-ecom), `searchEinvoiceLogs` (einvoice-integration), `searchPaymentGatewayLogs` (payment-gateway); effects read, L0, idempotency none.
- Input: `phrase` string `^[A-Za-z0-9_-]{4,40}$` maxLength 40 · `from`, `to` string date-time · `size` integer 1..100; required phrase/from/to; additionalProperties false.
- Output (all nullable, required [] like ict-order-read): `{hits: [{id, index, ts, method, path, status:int, employee_code, trace_id, request_id}], total:int, truncated:bool}`; no body/header/name/phone (test scans schema + every canned answer).
- Fixtures (synthetic; codes shortened to `00000TEST0000000{1,2,3}` because `00000TEST0000000000000001` trips the long-digit PII scan in `test_mcp_mock_catalog`): default = no hits; …01 = POST /api/v1/order → PUT /api/v1/cart/promotion → POST /api/v1/payments/{code} (payment-gateway) → POST /api/v1/order/{code}/confirm → DELETE /api/v1/cart/promotion → POST /api/v1/e-invoices (einvoice); …02 = confirm 500; …03 = no hits on every source. Employees NV000123 / NV000456.

### Verification (2026-11-05, local, `--noconftest -o addopts=''`; default conftest refuses without AGENTOPS_TEST_PG_URL)
- `json.tool` on the 3 JSON files: OK · `ruff check` test + catalog files: All checks passed · `yaml.safe_load_all(mcp-mocks.yaml)`: 24 docs · `scripts/secret-scan.sh <8 files>`: CLEAN (0/0/0).
- `test_ict_log_library_defs.py`: **21 passed** (incl. contract trial on the mock for all 4). With `test_pack_lint_display_labels`, `test_mcp_mock_catalog`, `test_library_packs_trial_green`, `test_pack_sync_plan`, `test_kind_aegis_egress`, `test_ext_t9_zone_lint`, `test_dwf_pack_lint`, `test_ext_t13_e_contract_catalog`: 528 passed.
- RED not fixed: `test_mcp_tool_contracts_doc::test_build_is_deterministic_and_committed_file_is_current` — `docs/integrations/mcp-tool-contracts.html` is generated from the catalog; it was already stale vs HEAD (diff has unrelated `wf_ams_sr_10_1` rows) and now also lacks ict-log-read ⇒ orchestrator: rerun `.venv/bin/python docs/integrations/_tools/build_mcp_tool_contracts.py` once at the end. Unrelated reds seen (not mine, not proven on baseline): `test_dwf_gate_identity::test_gateway_policy_admits…` (inside `list_resigned_employees`), `test_s3_w4_pack::test_every_tool_is_a_read…` (`jira-requester-read`).
- Chưa kiểm: PG-backed tests (pack install/seed, `test_mcp_catalog_aegis`, `test_mcp_mock_contract` registry rows) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR. No pack `mcp_servers` row for `ict-log-read` yet (belongs to the worker pack, T-3).

### Does AgentOS validate MCP arguments against input_schema before dialling? — Partly; NOT enough for R-5 on an aegis server.
- Yes, a pre-dial gate exists: `services/runtime/tools/mcp_client_hub.py:416-429` (no stored input_schema ⇒ refuse; `render_arguments` then `_validate(arguments, policy.input_schema, …)` → `jsonschema.validate`, `_validate` at :162-178) — before `_resolve_token`/`_dial` (:430+). `activities/mcp_call.py:22` documents the same step. `policy.input_schema` = the STORED row (`mcp_policy.py:160,224`).
- But the stored schema is replaced on catalog refresh by the upstream `tools/list` `inputSchema` (`mcp_catalog_sync.py:135,145` → `_upsert_tool` :171 `refreshed_contract_schema`), which keeps only `x-agentos-*` vendor keys (+ `format` on those properties) — `mcp_contract_keys.py:18-50`. aegis publishes name/type/required only (T-0) ⇒ after a refresh `pattern`/`maxLength`/`minimum`/`maximum`/`additionalProperties` are gone and not enforced.
- `jsonschema.validate` is called without a `FormatChecker` (no `FormatChecker` under `services/runtime/tools/`) ⇒ `format: date-time` is never enforced even in the seeded schema.
- ⇒ R-5 needs a generic fix (T-x, not done here): keep AgentOS-owned value constraints across refresh (e.g. carry them as `x-agentos-*` keys or merge seeded constraint keywords) + format checking, with a test that a refreshed aegis schema still refuses `phrase="a OR b"` / `size=101` before dialling.
