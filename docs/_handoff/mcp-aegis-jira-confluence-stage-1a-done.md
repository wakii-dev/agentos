# mcp-aegis-jira-confluence — Stage 1a done (Agent A: T-1 · R-2, R-7)

> Spec `docs/specs/mcp-aegis-jira-confluence.html` · orchestrator `docs/_handoff/mcp-aegis-jira-confluence.md`
> 2026-10-26 · branch `docs/mcp-aegis-jira-confluence` · not committed.

## Files changed

| File | Change |
|---|---|
| `tools/mcp_mock/fixtures/jira.json` (new) | 8 tools, `credential_headers: ["X-Jira-Token"]`, aegis wire `/mcp/jira` |
| `tools/mcp_mock/fixtures/confluence.json` (new) | 3 tools, `X-Confluence-Token`, `/mcp/confluence` |
| `tools/mcp_mock/fixtures/jira-write.json` (new) | 4 tools, `X-Jira-Token`, `/mcp/jira-write` |
| `tools/mcp_mock/fixtures/jira-admin.json` (new) | 2 tools, `X-Jira-Token`, `/mcp/jira-admin` |
| `tools/mcp_mock/fixtures/confluence-admin.json` (new) | 1 tool, `X-Confluence-Token`, `/mcp/confluence-admin` |
| `tools/mcp_mock/contract.py` | + `GATEWAY_FORBIDDEN_STATUS = 403`, + `gateway_credential_refusal(data, headers)`: a pure rule driven by the fixture (`credential_headers` + `wire.annotations == false`) |
| `tools/mcp_mock/server.py` | `require_bearer_on_mcp(app, server_key, path_prefix)`: after the bearer check (401), it applies `gateway_credential_refusal` and returns HTTP 403 with JSON on every `/mcp…` request (`tools/list` included). Both call sites (`main`, `build_all_app`) pass the key. |
| `tools/mcp_mock/selftest.py` | Passes the key to the wrapper. For a server that has the refusal, it asserts 403 + exact body on `tools/list` AND `tools/call` without the PAT, then lists and calls with a stand-in PAT. Adds a `_credential()` helper (DRY). |
| `infra/kind/mcp-mocks.yaml` | + Deployment/Service `mcp-mock-{jira,confluence,jira-write,jira-admin,confluence-admin}`, a copy of the `mcp-mock-lc-inside-service` entry (1 replica, label `mcp-transport: aegis` for the api egress rule, ClusterIP, no Ingress). Header comment updated. |
| `services/tests/test_mcp_mock_contract.py` | + 7 tests (19 cases), see below |
| `services/tests/test_mcp_mock_catalog.py` | `test_only_the_aegis_shaped_mock(s)_are_outside_the_contract`: the expected set now has the 5 new aegis keys. **Outside the planned file list:** a direct consequence, because the old test pinned `{"lc-inside-service"}`. |

Generator (scratch, not shipped): `/private/tmp/claude-501/-Users-huyenduong-Documents-Dev-Git-lab-frt-agent-os-agentos/60a2383b-6da7-4002-87d4-df3a8b5074bd/scratchpad/gen_aegis_fixtures.py` builds the 5 fixtures from the Nacos extract `aegis-atlassian-tools.json`. Tool descriptions, property descriptions, property names and `required` are copied verbatim. Server descriptions are NOT copied because they contain real hostnames. `display_name` / `_comment` are our own.

## 403 behaviour (R-7)

- `/mcp/<server>` with no bearer → **401** (unchanged).
- With a bearer but none of the fixture's `credential_headers` (or only a blank value) → **403** `{"error":"forbidden","reason":"token exchange failed: client_pat_missing: x-jira-token"}`. The reason names the first declared header in lower case. This applies to `tools/list` and `tools/call`.
- This is generic, driven by the fixture. A server whose wire publishes annotations (agentos-mcps contract, e.g. `jira-confluence`) keeps refusing per `tools/call` as a tool error (`upstream_unauthorized`). A server with no `credential_headers` (`lc-inside-service`) never refuses. The plain `/tools/{tool}` route is unchanged (401 `upstream_unauthorized`).
- The hub maps 401/403 → `reason="auth"` (`mcp_wire.py:261`), so the missing-PAT case reaches the hub as `auth`. That matches R-7's acceptance. The hub side is not tested here; it belongs to Agent B / T-4b.

## Contract per tool

Labels: read = `read / L0 / none`; write = `write / L3 / run_step`.

Input constraints are the platform's and match `jira-confluence.json` where the field means the same thing:
- `issue_key` `^[A-Z][A-Z0-9_]{0,31}-[1-9][0-9]{0,9}$`
- `project_key` `^[A-Z][A-Z0-9_]{0,31}$`
- `username` `^[A-Za-z0-9._@-]{1,128}$`
- `group` 1..255 `^[^/\\?#%]+$`
- `comment_body` 1..32767 `\S`
- `summary`/`issue_type` 1..255, `description` ≤32767
- `jql`/`cql` 1..4000, `max_results`/`limit` 1..100
- `issue_type_id`/`transition_id`/`role_id` `^[1-9][0-9]{0,9}$`, `page_id` `^[1-9][0-9]{0,19}$`
- `fields` = an open object (field ids are free), `maxProperties: 50`

Every input has `additionalProperties: false`.

Output = the platform `output_schema`, derived from the Nacos `responseTemplate` (gjson). A JSON array is written in the hub's normalised `{items:[…]}` form. Scalars are typed `[T, null]`.

| Server.tool | Input (required) | Output schema (hub view) | Label |
|---|---|---|---|
| jira.jira_search | jql, (max_results) | `{total, issues[{key, summary, status, priority, assignee, reporter, updated, duedate}]}` req issues | read |
| jira.jira_get_issue | issue_key | `{key, summary, issuetype, status, priority, assignee, reporter, created, updated, duedate, labels[], description, comments[{author,created,body}], attachments[{id,filename,mime_type,size}], links[{type,inward,outward}]}` req key | read |
| jira.jira_list_issue_types | project_key | `{items[{id,name}]}` | read |
| jira.jira_list_create_fields | project_key, issue_type_id | `{items[{id,name,required:bool}]}` | read |
| jira.jira_get_transitions | issue_key | `{items[{id,name,to}]}` | read |
| jira.jira_get_user_access | username | `{name, display_name, active:bool, groups[]}`, **nothing required** (R-5 not-found = `{}`) | read |
| jira.jira_list_project_roles | project_key | open object `{<role name>: <url string>}` ⚠ T-0 | read |
| jira.jira_get_project_role | project_key, role_id | `{id:int\|string, name, actors[{type,name,display_name}]}` | read |
| confluence.confluence_search | cql, (limit) | `{size, results[{id,title,type,space,url}]}` req results | read |
| confluence.confluence_get_page | page_id | `{id, title, space, version:int, body}` req id | read |
| confluence.confluence_get_user_groups | username | `{items[string]}` (wire: a bare JSON array) | read |
| jira-write.jira_add_comment | issue_key, comment_body | `{id, created}` req id | write |
| jira-write.jira_create_issue | project_key, issue_type, summary, (description) | `{id, key}` req key | write |
| jira-write.jira_update_issue | issue_key, fields | open `{}` ⚠ T-0 | write |
| jira-write.jira_transition | issue_key, transition_id | open `{}` ⚠ T-0 | write |
| jira-admin.jira_add_user_to_project_role | project_key, role_id, username | `{id:int\|string, name, actors[string]}` | write |
| jira-admin.jira_add_user_to_group | group, username | `{name, users:int}` | write |
| confluence-admin.confluence_add_user_to_group | username, group | open `{}` ⚠ T-0 | write |

Synthetic answers: project `TADS`, issues `TADS-9001/9002`, new issue `TADS-9101`, role `Developers` id 10001, groups `tads-members` / `tads-space-readers`, URLs on `jira.mock.test`. There are no real hosts and no PII. `secret-scan` is CLEAN and the PII-shape test passes.

## Decision: user that does not exist (spec R-5, OQ-3)

The selection is by argument (`fixture_by_argument: "username"` + `fixture_overrides`), the same mechanism `inside.onboarding_update` uses. It works without `/__fixture`, so a golden case only has to use the name `nv.moi01`. The `nv.moi01` answer models aegis applying the `responseTemplate` to Jira's/Confluence's upstream 404 body. The not-found result is therefore **readable data, not a tool error**. This mirrors how `doc-library` / `dsms` model not-found (`__not_found__` = data):

- `jira_get_user_access(nv.moi01)` → `{}` (the 404 body `{"errorMessages":…}` has none of the template paths). `nv.mau01` → full, `active: true`.
- `confluence_get_user_groups(nv.moi01)` → `[]` (hub: `{"items": []}`).
- `jira_add_user_to_project_role(nv.moi01)` → success, and `actors` does NOT contain `nv.moi01`. The aegis description says "Jira trả thành công cả khi username không tồn tại". The write is still recorded.

## Unverified — confirm at T-0

1. **OQ-3**: what aegis returns when the username is unknown. The options are the template over the 404 body (`{}` / `[]` / empty text), `isError`, or an HTTP error. If the result is empty text, the hub raises `reason=schema` (not JSON). T-4 must then adapt.
2. `jira_list_project_roles`: Nacos has no `responseTemplate`. Assumed: Jira's raw body is passed through (`{name: url}`).
3. `jira_update_issue`, `jira_transition`, `confluence_add_user_to_group`: no template, and upstream answers 204 with no body. The mock answers `{}`. If aegis answers empty text, the hub raises `reason=schema` on a successful write. This is a risk for SR-10.1's Confluence grant.
4. The `jira_add_user_to_project_role` shape (`{id,name,actors:actors.#.name}`) and the `id` type (int vs string; the schema allows both).
5. gjson multipath semantics: missing paths assumed to be omitted, and nulls kept.
6. The exact 403 body/text and whether aegis treats a blank PAT as missing. The probe only saw a missing header.

Each open output schema carries `x-agentos-note` ("TODO T-0 …").

## Tests

New in `test_mcp_mock_contract.py`, all of which fail when the fix is removed:
- `test_aegis_atlassian_fixture_is_the_platform_contract[×5]`: names in Nacos order, `required`, closed input, labels, wire, header; loaded through `pack_tools.contract_tools` + `tool_index` (v2 pack).
- `test_aegis_atlassian_canned_answers_meet_the_platform_output_schema[×5]`: every mode and override, run through the hub's `mcp_wire.tool_output`.
- `test_aegis_server_without_its_pat_header_is_refused_403[×5]`: no header, blank header, or the wrong system's header → 403 body; correct header → `None`.
- `test_other_servers_keep_their_credential_behaviour`: `lc-inside-service` / `jira-confluence` are unchanged.
- `test_aegis_list_tool_answers_a_json_array_as_text`
- `test_aegis_unknown_user_is_readable_not_found_data`
- `test_aegis_grants_are_recorded_as_writes`

Mutation check:
- Forcing `gateway_credential_refusal` to always return `None` → 5 failed.
- Removing `jira-admin.json` → 5 failed.

The HTTP 403 on `tools/list` and `tools/call` and the listing with a PAT are proven by the selftest, which needs the SDK. They are also shown in the wire probe below. The SDK is deliberately absent from `.venv`, which `test_the_pure_mock_half_imports_without_the_mcp_sdk` pins.

```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_mcp_mock_contract.py -n 0 -q
163 passed in 20.60s

# every other test file that reads the changed files (fixtures / kind manifest / contract):
$ .venv/bin/python -m pytest services/tests/test_mcp_mock_contract.py services/tests/test_mcp_mock_catalog.py \
    services/tests/test_kind_aegis_egress.py services/tests/test_mcp_mock_credentials.py \
    services/tests/test_image_ships_tool_contracts.py services/tests/test_mcp_conformance_checker.py \
    services/tests/test_mcp_mock_records.py -n 0 -q
578 passed in 64.48s
$ .venv/bin/python -m pytest services/tests/test_ext_t5_vendor_data.py services/tests/test_mcp_file_ingest.py \
    services/tests/test_mcp_mock_scan_samples.py services/tests/test_s2b_tenant.py services/tests/test_wl_hr_library_defs.py -n 0 -q
152 passed, 1 skipped   (skip pre-existing: use-case xlsx templates are local-only)

$ .venv/bin/ruff check tools/mcp_mock/{server,contract,selftest}.py services/tests/test_mcp_mock_{contract,catalog}.py
All checks passed!
$ bash scripts/secret-scan.sh <5 fixtures> infra/kind/mcp-mocks.yaml tools/mcp_mock/*.py(changed) services/tests/test_mcp_mock_contract.py
BLOCK=0  WARN=0  INFO=0  CLEAN
```

The selftest cannot run on `.venv/bin/python`: `ModuleNotFoundError: No module named 'mcp'`, which is by design (see `tools/mcp_mock/requirements.txt`). It was run in a scratch venv built from `tools/mcp_mock/requirements.txt` (mcp 2.3.0), which is what the Docker build does:

```
$ <scratch>/mcpvenv/bin/python -m tools.mcp_mock.server --selftest
selftest OK: confluence — 3 tools, 3 seed rows, wire contract verified
selftest OK: confluence-admin — 1 tools, 1 seed rows, wire contract verified
selftest OK: jira — 8 tools, 8 seed rows, wire contract verified
selftest OK: jira-admin — 2 tools, 2 seed rows, wire contract verified
selftest OK: jira-confluence — 13 tools, 13 seed rows, wire contract verified
selftest OK: jira-write — 4 tools, 4 seed rows, wire contract verified
selftest OK: lc-inside-service — 5 tools, 5 seed rows, wire contract verified
selftest OK: all — 50 servers in one process          (all 50 servers OK, no FAIL)
```

Wire probe (real SDK app, same scratch venv):

```
jira tools/list no PAT: 403 {'error': 'forbidden', 'reason': 'token exchange failed: client_pat_missing: x-jira-token'}
jira tools/call no PAT: 403 {'error': 'forbidden', 'reason': 'token exchange failed: client_pat_missing: x-jira-token'}
jira tools/list with PAT: 200 [8 tools] annotations? False outputSchema? False
jira_get_user_access nv.mau01: 200 {"name": "nv.mau01", ..., "active": true, "groups": [...]} structured? False
jira_get_user_access nv.moi01: 200 {} structured? False
all-mode confluence list with WRONG PAT header: 403 {... client_pat_missing: x-confluence-token}
confluence_get_user_groups nv.mau01: 200 ["confluence-users", "tads-space-readers"]
confluence_get_user_groups nv.moi01: 200 []
jira-confluence (contract server) tools/list without PAT: 200 13 tools
```

## Not done here / for later stages

- Kind: the manifest has not been applied and the image has not been rebuilt. That happens in stage 3: `docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev . && kind load … && kubectl apply -f infra/kind/mcp-mocks.yaml`.
- Under `--server all`, the 5 servers are also served at `/<key>/mcp/<key>`, with the same 403 rule. The pack base_url (T-2) should point at the dedicated Services `http://mcp-mock-<key>:8000/mcp/<key>`. `test_kind_aegis_egress` will then check that the egress label matches. The label is already set.
- Context7: no new dependency; mcp SDK 2.3.0 unchanged → `unverified (no new dep)`.
