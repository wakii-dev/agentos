# digital-worker-factory — Stage 0A · slice A-port (mcp-enabler T-3, T-8)

> Owner: KhoiPD@fpt.com · 2026-10-24 · branch `feat/digital-worker-factory` (worktree `tmp/wt-factory`) · not committed.

## Result

AgentOS's own MCP server `jira-confluence` (type 2, `connectors/agentos-mcps-template/servers/jira-confluence/`): 13 tools = `SERVERS["jira-confluence"]` of `docs/specs/_tools/dwf_catalog.py` (9 ported, 4 new). Code is ported/copied from AI Context Engine. Nothing calls AI Context Engine at run time: no URL, target, header or key of it exists in the server. The two `ai-context-engine` grep hits are attribution text in docstrings.

| Gate | Result |
|---|---|
| `python -m pytest servers/jira-confluence -q` | **43 passed in 5.61s** (+ `servers/example-hr` 14 passed after the SDK change) |
| Conformance checker `--strict`, mock + real (fake upstream) | PASS (`test_conformance.py`, 0 non-PASS checks, all 13 tools sampled) |
| `grep -rn "ai-context-engine\|ai-dlc" servers/jira-confluence` | 1 line, in the `server.py` docstring (attribution only) |
| ruff on changed `.py` | clean (E501 too; the remaining `sdk/contract.py:36` is from before this slice) |
| `scripts/secret-scan.sh` on the new files | CLEAN (0/0/0) |

⚠ **Interpreter.** The exit-gate command names `/Users/koi/Documents/workspaces/agentos/.venv/bin/python`. That interpreter has no `mcp` (TD-0042: mcp conflicts with the services starlette pin), so the tests fail at collection there (`ModuleNotFoundError: mcp`). Every run above used a scratch venv instead: `uv venv` + `uv pip install --offline -r servers/jira-confluence/requirements-dev.txt`, built from the local uv cache with no network. It is the same procedure the template used in `mcp-enablement-s2-*` and gives mcp 2.3.0, httpx2 2.15.1, jsonschema 4.26.0, uvicorn 0.54.0 and pytest 9.1.1. The CI job `test:jira-confluence` installs the same requirements.

## Files changed

| File | What |
|---|---|
| `servers/jira-confluence/catalog.json` | **new**. The tool contract: 13 tools, closed input schemas, synthetic fixtures, `effects` / `delegation_level` / `idempotency` |
| `tools/mcp_mock/fixtures/jira-confluence.json` | **new**. Byte copy of `catalog.json` (pinned by test) |
| `servers/jira-confluence/server.py` | **new**. `create_app` / CLI (`--mock`, `--jira-url`, `--confluence-url`, `--artifact-url`, `--allowed-hosts`). No env reads, no default URL, no service token |
| `servers/jira-confluence/jira_handlers.py` | **new**. 9 Jira tools (incl. `add_attachment`) |
| `servers/jira-confluence/confluence_handlers.py` | **new**. `get_confluence_page`, `update_page`, `get_user_access`, `grant_user_access` |
| `servers/jira-confluence/credentials.py` | **new**. `owner_token()`: per-call PAT from `X-Jira-Token` / `X-Confluence-Token`, fail-closed |
| `servers/jira-confluence/egress.py` | **new**. R-12 guard: base-URL rules at start-up, `same_origin_path` |
| `servers/jira-confluence/{Dockerfile,requirements.txt,requirements-dev.txt,deploy/gateway-target.yaml}` | **new**. Copied from example-hr and adapted |
| `servers/jira-confluence/tests/{conftest,fake_atlassian,test_conformance,test_tools,test_egress,test_catalog_fixture}.py` | **new** |
| ⚠ `sdk/agentos_mcp_sdk/server.py` | **outside my list, minimal + additive.** `CallContext.headers` (lower-case request headers, default `{}`) passed to handlers. Without it a handler cannot read the PAT header. Generic tier: every future `skill_owner_secret` server needs it |
| ⚠ `sdk/agentos_mcp_sdk/upstream.py` | **outside my list.** `request()` body moved into `_send()` with unchanged behaviour. Added `files=` (multipart), `request_bytes()` (file download, `max_bytes`), and `token=None`, which sends no Authorization and is used only for a presigned artifact GET. A caller-supplied `Authorization` header is always dropped. example-hr is still green |
| ⚠ `.gitlab-ci.yml`, `CODEOWNERS` | **outside my list.** README step 7: `test:/build:jira-confluence` jobs and `/servers/jira-confluence/ @agentos/connector-jira-confluence` |

## Contract (field by field; the source of truth is `catalog.json`)

| Tool | effects / level | Input (closed) | Output | Header |
|---|---|---|---|---|
| `jira_search` | read L0 | `jql` \| `query` (anyOf), `top_k` 1..100 (default 20) | `issues[{key, summary, status, priority?, duedate?, updated?, assignee?, reporter?}]`, `total` | X-Jira-Token |
| `jira_get_issue` | read L0 | `issue_key` `^[A-Z][A-Z0-9_]{0,31}-[1-9]\d{0,9}$` | `key`, `fields{summary, description, status, priority, issue_type, project_key, labels[], duedate, assignee, reporter, created, updated, custom{customfield_N:{name,value}}}`, `comments[{id,author,created,body}]`, `attachments[{id,filename,mime_type,size_bytes}]`, `links[{type,direction,issue_key}]` | Jira |
| `jira_get_attachment` | read L0 | `issue_key`, `attachment_id` (digits) | `attachment_id, filename, mime_type, size_bytes, encoding: text\|base64`, `text`+`truncated` \| `base64` | Jira |
| `jira_add_comment` | write **L2** | `issue_key`, `comment_body` (1..32767, non-blank) | `comment_id`, `created?` | Jira |
| `jira_update_issue` | write L3 | `issue_key`, `fields{summary?, description?, assignee? (username), duedate? (date), labels?[], priority?, custom_fields?{customfield_N: raw Jira value}}` (≥1) | `issue_key`, `updated[]` (Jira field ids) | Jira |
| `jira_transition` | write L3 | `issue_key`, `transition_name` (case-insensitive) | `issue_key`, `status` (target status) | Jira |
| `jira_list_project_fields` | read L0 | `project_key`, `issue_type` | `fields[{id, name, required, schema_type, allowed_values[{id,value}]}]` | Jira |
| `jira_create_issue` | write **L2** | `project_key`, `issue_type`, `summary`, `fields?` (same shape as update) | `issue_key`, `issue_id` | Jira |
| `get_confluence_page` | read L0 | `page_id` \| (`title` + `space`) | `page_id, title, space_key, version, text` | X-Confluence-Token |
| `add_attachment` *(new)* | write **L2** | `issue_key`, `artifact_ref` (presigned GET on `--artifact-url` origin), `filename`, `mime_type` | `attachment_id` | Jira (the artifact GET carries no credential) |
| `get_user_access` *(new)* | read L0 | `username` + exactly one of `project_key` / `space_key` | `system: jira\|confluence`, `account_status: active\|inactive\|unknown`, `first_login_at` (always null, see OQ-4), `groups[]` | per system |
| `grant_user_access` *(new)* | write L3 | `username`, `group` + one of `project_key` / `space_key` | `granted`, `audit_ref` | per system |
| `update_page` *(new)* | write L3 | `page_id`, `body_ref` (presigned GET, UTF-8 storage XHTML) | `page_id`, `version` (+1) | Confluence |

Errors use the template contract codes. A missing or blank PAT header returns `upstream_unauthorized` before any upstream call, with this message: "Chưa có kết nối Jira cho kỹ năng này (thiếu X-Jira-Token) — chủ sở hữu…". An unknown transition returns `conflict`, listing the transitions that exist. An attachment over 10 MB, or one whose link points off-origin, returns `upstream_bad_response`. Writes are never retried.

**Levels follow the spec catalog.** The orchestrator decided (pass-2 audit) that `docs/specs/_tools/dwf_catalog.py` is the source of truth. `jira_add_comment`, `jira_create_issue` and `add_attachment` are **L2**: each is a templated notification or a new ticket and changes no existing data. The other writes are L3 and the reads are L0. `test_catalog_fixture.py::test_tools_effects_and_levels_match_the_spec_catalog` compares tool names, effects and delegation_level against `SERVERS[<server_key>]`. Red on revert, one mutation of `jira_add_comment` at a time: level L2→L3, effects write→read, renamed tool. Each turns the test red (2–3 failed per mutation). Restored: 43 passed; conformance 3 passed.

No checker or SDK rule forces every write to ≥L3. The SDK never reads `delegation_level`. `conformance/contract_checks.py:32,73-77` (`label_of`) only *projects* write⇒L3 from the annotations, to validate the descriptor; it does not compare against the catalog level. Note for A-mock/A-cred: when the catalog syncs from the gateway, the platform derives the level itself (`services/runtime/tools/mcp_catalog_sync.py:84 derived_level`: write⇒L3). So the L2 values arrive only through the mock seed (`tools/mcp_mock.seed_rows` reads the fixture's `delegation_level`) or an admin label (R-12). Otherwise a gateway refresh would raise them to L3.

## Ported-from table (AIN `ai-context-engine` @5b8f1c86 → AgentOS)

| AIN path | → our file | What changed |
|---|---|---|
| `app/connectors/jira.py` (REST v2 paths, `get_issue_full`, `search_issues`, `add_comment`, `update_issue`, `create_issue`, `get_transitions`/`do_transition`, createmeta newer + legacy, `list_issue_attachments`/`download_attachment`) | `jira_handlers.py` | `requests` with its own retry and fixed sleeps is replaced by SDK `Upstream` (timeout, jittered retry for reads only, metrics, no redirects, status mapped to contract code). Redis cache and coalescing removed. PAT taken from the header, not from settings or env. The attachment download URL must sit on the configured origin under `/secure/attachment/` (AIN fetched any URL Jira returned) |
| `app/connectors/jira_errors.py` | none (SDK `ToolFailure` codes) | The exception hierarchy is replaced by contract error codes |
| `app/mcp/jira_tools.py` (`jira_search`, `jira_get_issue`, `jira_get_attachment`, `jira_add_comment`, `jira_update_issue`, `jira_transition`, `jira_list_project_fields`, `jira_create_issue`) | `jira_handlers.py` + `catalog.json` | FastMCP v1 tools become plain async handlers on the mcp 2.3.0 SDK. `{"error": …}` dicts become `ToolFailure`. The vector-search branch of `jira_search` is dropped: JQL only, and a bare `query` becomes `text ~ "…"` (AIN's fallback). The AIN-specific custom-field map (tester, lab/vac/lc components) is replaced by a generic `custom{id:{name,value}}` built from `expand=names`. PDF/DOCX/XLSX text extraction is not ported: those files come back as base64 (TD-A below). `jira_get_transitions` is not exposed because it is not in the contract; `jira_transition` uses it internally |
| `app/connectors/confluence.py::get_page`, `update_page` (payload shape) + `app/mcp/context_tools.py::_fetch_confluence_page_from_api` | `confluence_handlers.py` | Same `/rest/api/content/{id}?expand=body.storage,space,version` call. The catalog/S3 freshness cache, `/wiki/rest/api` root probing and Basic-auth retries are removed. `html_to_text` is replaced by a stdlib `HTMLParser`. Lookup by title is added (`/rest/api/content?spaceKey&title`) |
| `app/mcp/byot_middleware.py` | `credentials.py` | The BYOT header pattern is kept (`X-Jira-Token`, `X-Confluence-Token`). It is enforced per tool and per system, as a tool error, instead of as ASGI middleware over all three headers. `X-Member-Id` is dropped because AgentOS audits acting_as on the platform side. AIN's fallback to a system token is removed, so a missing header is refused |
| `app/security/egress_guard.py` | `egress.py` | Kept as a pattern only. The guard is always on, has no flag and no allow-list service, and is checked once at start-up: https, host allow-list, private/loopback/link-local/metadata/IPv4-mapped blocked, no userinfo/query. `same_origin_path` checks upstream-supplied links |
| `app/security/byot_consent.py`, `tool_authorization.py`, `tool_visibility.py`, `ams_tools.py` | — (not copied) | Consent belongs to A-cred (`mcp_credentials`, `consent_text_version`). Risk and confirmation are covered by AgentOS `mcp_gate` + approval. The `ams_*` gates are out of scope (spec §Port/copy) |

`add_attachment`, `get_user_access`, `grant_user_access` and `update_page` are new code. They do not exist in AI Context Engine.

## Red-on-revert proof

| Revert | Red |
|---|---|
| `credentials.owner_token` falls back to the gateway bearer | `test_missing_jira_header_fails_closed_before_any_upstream_call`, `test_jira_pat_does_not_open_confluence` (2 failed, 41 passed) |
| Trust the attachment URL Jira returns | `test_attachment_link_off_the_jira_origin_is_never_fetched` (1 failed) |
| Send the PAT to the artifact store | `test_artifact_fetch_carries_no_credential_and_upload_uses_pat` (1 failed) |
| SDK: no `headers` passed to `CallContext` | 18 failed, 25 passed (real-mode conformance plus every real call) |

All four restored: 43 passed.

## Verified versions

- mcp 2.3.0, httpx2 2.15.1, jsonschema 4.26.0, uvicorn 0.54.0, pytest 9.1.1: installed in the scratch venv from the local uv cache. These are the template's pins (`requirements.txt`, verified 2026-10-21); I did not re-run `pip index` (no network).
- Jira Server/DC REST v2 paths: ported from AIN and used in production there. Two of them are mine and **unverified** against a live Jira: `GET /rest/api/2/user?username&expand=groups` and `POST /rest/api/2/group/user?groupname`.
- Confluence: `/rest/api/content*` is ported. `/rest/api/user` and `/rest/api/user/memberof` are **unverified**. Context7 (`/websites/developer_atlassian_server_confluence`) only documents the deprecated XML-RPC `addUserToGroup`, so `grant_user_access` on a `space_key` **refuses** (`upstream_forbidden`) rather than calling a guessed endpoint.

## Open questions

1. **OQ-1 (A-cred / A-mock): header forwarding.** It is not verified how agentgateway v1.6.0 forwards `X-Jira-Token` / `X-Confluence-Token` to the target (`deploy/gateway-target.yaml` comments this). A-cred's `credential_headers` must list exactly these two names (`credentials.CREDENTIAL_HEADERS`).
2. **OQ-2: `artifact_ref` / `body_ref` = presigned HTTPS GET** on the `--artifact-url` origin. The server holds no object-store credential. Who presigns, and what TTL? Platform side (client hub / `mcp_call`).
3. **OQ-3: Confluence group grant (SR-10).** It needs a verified DC REST endpoint, or stays an admin step.
4. **OQ-4: `first_login_at`.** Jira/Confluence REST does not expose it. It is always `null` until a source is named.
5. **OQ-5: mock mode** (`--mock`, and the platform mock built from the fixture) does not require the PAT header. To test that the client hub inserts the header, A-mock's mock would have to assert it.
6. **L2 survival on gateway refresh:** `mcp_catalog_sync.derived_level` (line 84) sets every write to L3, so the 3 L2 tools need the seed or an admin label to keep L2 (A-mock / A-cred).

## New debt (for the orchestrator to consolidate)

- **TD-A P3:** PDF/DOCX/XLSX text extraction (AIN optional deps) is not ported, so these files come back as base64. Port it if a skill needs text.
- **TD-B P2:** the egress guard does no DNS pinning. It relies on an exact-host allow-list, no redirects, and refusing IP literals. Add resolve-and-pin if an allow-listed name could be re-pointed.
- **TD-C P3:** `sdk/contract.py:36` E501, from before this slice.
- **TD-D P2:** the template's tests need an mcp venv that the agentos `.venv` cannot hold (TD-0042). The exit-gate command in the outline should name that venv, or a `make` target.
