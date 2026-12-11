# Recipes

`A="python3 .claude/skills/agentos-api/scripts/agentos_api.py"` (from the repo root). Body
shapes below were read from `services/api/` (2026-12-10); when the API refuses a body, the
printed `detail` / `resolution` is the source of truth. Every command marked **write** needs
the user's explicit yes first (SKILL.md, safety rule 2).

Start with `$A --whoami`. Most admin routes take the target tenant as `tenant_id` (a tenant
slug such as the one in a workflow id suffix `wf_x.<tenant>`); ask the user when unsure.

## (a) Read a workflow, its history, and compare versions

```bash
$A GET /workflows --query q=<text> --query page_size=20      # {items, page, page_size, total}
$A GET /workflows/<wf_id>                                    # current definition: definition_json, inputs, status, version
$A GET /workflows/<wf_id>/versions                           # bare list, newest first: [{id, version, changelog, published_by, published_at, definition, ...}]
$A GET /workflows/<wf_id>/versions/<version_ref>             # one version; <version_ref> = version id (wfv_...) or semver (1.2.0)
$A GET /workflows/<wf_id>/versions/diff --query from=1.1.0 --query to=1.2.0
#   → {workflow_id, from, to, diff: {steps_added, steps_removed, steps_changed[{step_id, changed_keys}], inputs_added, inputs_removed, identical}}
```

`GET /workflows` filters: `q`, `domains` (CSV), `created_after` (ISO), `trigger`
(`manual|scheduled`), `sort` (`name_asc|name_desc`), `page`, `page_size` (max 200).
Definitions are large: pick fields instead of printing all, e.g.
`$A GET /workflows/<wf_id>/versions --max-bytes 2000000 | python3 -c "import json,sys; [print(v['id'], v['version'], v['changelog']) for v in json.load(sys.stdin)]"`.

**Cannot do:** change the steps of a published or scheduled workflow (API answers 409; edit
the pack in the repo instead).

## (b) Edit a pack reference table, then re-publish the workflows bound to it

```bash
$A GET /admin/pack-tables --query tenant_id=<tenant>           # {tenant_id, tables:[{name, version, pack_id, description, row_count}]}
$A GET /admin/pack-tables/<name> --query tenant_id=<tenant>    # {version, columns[{name,type}], rows[...], versions[...], bound_workflows[{workflow_id, bound_version, stale}]}
```

`tenant_id` is required for a platform admin on the list and always on the detail route.

**Write** a new version (never an in-place edit; the version gets a patch bump):

```bash
cat > /tmp/table.json <<'JSON'
{"tenant_id": "<tenant>", "base_version": "<version read just now>", "rows": [ ...ALL rows, edited... ]}
JSON
$A POST /admin/pack-tables/<name>/versions --write --data /tmp/table.json
```

- Send the complete row list (1 to 500 rows), same columns as the current version; no other
  body keys are accepted.
- `base_version` must be the newest version: a stale one, or unchanged rows, answers 409 and
  nothing is saved. Read the table again and redo the edit.
- Cells must match the column type and may hold roles or groups only, no personal names or
  contacts (422 names the cells).
- After a save, workflows bound to an older version show `stale: true` in `bound_workflows`.

**Write**, once per stale workflow, to publish a new workflow version bound to the newest tables:

```bash
$A POST /workflows/<wf_id>/republish-latest-tables --write     # no body
#   → {workflow_id, status: "published", changed:[{name, from_version, to_version}], version, version_id}
#   → {workflow_id, status: "unchanged", changed: []} when nothing had to move
```

Needs the right to publish that workflow in the caller's own tenant. A 409 names the reason
(for example a missing owner credential, which the owner binds in the Portal); the workflow
keeps its previous state.

To undo a table edit: save another version with the previous rows (history is kept in
`versions`), then re-publish again.

## (e) Edit the display wording of a published workflow

Only display fields can change: a step's title, an input's label and note, and the title,
summary and approver hint of an approval card. Logic, columns and check reasons cannot.

```bash
$A GET /workflows/<wf_id>/texts
#   → {workflow_id, version, texts:[{path: "steps.<step_id>.title", text}, {path: "inputs.<name>.label", text}, ...]}
```

**Write** the edits; the workflow is published as the next minor version:

```bash
cat > /tmp/edits.json <<'JSON'
{"base_version": "<version read just now>",
 "edits": [{"path": "steps.<step_id>.title", "text": "<new wording>"}],
 "changelog": "<optional, one line>"}
JSON
$A POST /workflows/<wf_id>/text-edits --write --data /tmp/edits.json
#   → {workflow_id, status: "published", version, version_id, definition_hash, changed:[{path, before, after}]}
```

- Use only paths the read returned. Keep every placeholder (`${...}`, `{{...}}`) exactly as it
  was; a missing, extra or altered one answers 422, which lists every problem. Nothing is saved.
- `base_version` must be the running version; a stale one, or edits that change nothing,
  answers 409. Read again and redo. A draft answers 409: edit it with `PUT /workflows/<wf_id>`.
- Needs the rights to edit and to publish that workflow. A 409 from the publish gate names the
  reason; the workflow keeps its previous version.
- An input's label is also the cue the chat uses to put a spoken value into that input. Keep
  the meaning of a label when rewording it, and try one chat-started run afterwards.
- A schedule pinned to an older version keeps that version and its wording.
- The edit lives in the database. When the pack in the repo later ships a higher version of
  this workflow, the pack's wording replaces it: copy wording worth keeping into the pack
  (`changed` in the answer, and the audit event `workflow.text_edited`, hold before and after).

## (c) Add and check a system connection

```bash
$A GET /admin/mcp/servers --query tenant_id=<tenant>     # {gateway, credential_header_rules, servers:[{server_key, display_name, enabled, base_url, token_strategy, allow_tools, credential_headers, allowed_roles, tools[...]}]}
$A GET /admin/mcp/endpoints                              # {environments, auth_methods, zones, statuses, active_environment, servers:[{server_key, environments:{ci,uat,prod}, active, unresolved}]}
$A GET /tools                                            # {tools:[{name, description, input_schema, delegation_level, ...}], count}
```

The server list is large; filter it, e.g.
`... --max-bytes 5000000 | python3 -c "import json,sys; [print(s['server_key'], s['enabled'], len(s['tools'])) for s in json.load(sys.stdin)['servers']]"`.

All routes below are **write**, need the `mcp.admin` permission, and need a `reason` of 5 to
500 characters (it goes to the audit log):

```bash
# add a connection (201)
{"tenant_id": "<tenant>", "server_key": "<key>", "display_name": "<name>", "base_url": "<url>",
 "token_strategy": "user", "timeout_s": 30, "credential_headers": [], "reason": "<why>"}
$A POST /admin/mcp/servers --write --data body.json
#   token_strategy: user | client_credentials | skill_owner_secret (the last needs >= 1 header NAME in credential_headers)

# edit / enable / disable: send only the fields to change
{"tenant_id": "<tenant>", "enabled": false, "reason": "<why>"}
$A PATCH /admin/mcp/servers/<server_key> --write --data body.json
#   fields: display_name, base_url, token_strategy, timeout_s, enabled, credential_headers, allowed_roles (null or [] = open to everyone)

# pull the tool list from the gateway (runs as the profile's account)
{"tenant_id": "<tenant>", "zone": "internal"}
$A POST /admin/mcp/refresh --write --data body.json       # → {seen, upserted, disabled, skipped}

# narrow the tools a tenant may use (null = not narrowed, [] = none)
{"tenant_id": "<tenant>", "tools": ["<tool_name>"], "reason": "<why>"}
$A PUT /admin/mcp/servers/<server_key>/allow-tools --write --data body.json

# override a tool's read/write label and level ("clear": true removes the override)
{"tenant_id": "<tenant>", "effects": "read", "delegation_level": "L1", "reason": "<why>", "clear": false}
$A PUT /admin/mcp/servers/<server_key>/tools/<tool_name>/label --write --data body.json

# address of a server in one environment (ci | uat | prod); platform-level, no tenant_id
{"base_url": "<url>", "auth_method": "<one of auth_methods>", "status": "ready", "reason": "<why>"}
$A PUT /admin/mcp/endpoints/<server_key>/<environment> --write --data body.json
#   optional fields: credential_headers (header NAMES), gateway_target, test_account, rate_limit, notes,
#   cross_env_of ("" clears), status (planned | ready), zone (internal | external), allowed_hosts

# mark a ready address as verified. This CHANGES the row (status, verified_by) and is audited
{"reason": "<what was checked>"}
$A POST /admin/mcp/endpoints/<server_key>/<environment>/verify --write --data body.json
```

Check the result with the two `GET` calls above (`servers[].tools`, `environments.<env>.status`,
`active`, `unresolved`).

**Cannot do:** enter the secret of a connection. `credential_headers` holds header *names*
only; the value is bound by the owner in the Portal. Never put a secret in any body (the
endpoint registry refuses credential-shaped cells).

## (d) Start a test run and read runs (start: CI profiles only)

```bash
$A GET /workflows/<wf_id> --max-bytes 2000000 | python3 -c "import json,sys; print(json.dumps(json.load(sys.stdin)['inputs'], ensure_ascii=False, indent=1))"
#   → the inputs the run needs: [{name, type, label, required}]
```

**Write**, refused unless the profile has `AGENTOS_TIER=ci`:

```bash
{"workflow_id": "<wf_id>", "inputs": {"<name>": <value>}}
$A POST /runs --write --data body.json                   # → {run_id, workflow_version_id}
```

Optional body key: `workflow_version_id` (pin an exact version; unknown id is 404). Do not
send `rerun_of` or `execution_options` (the API accepts them; they are outside this skill). A run acts
for real on CI systems (it can send mail, write tickets): say so when asking for the yes.

```bash
$A GET /runs/<run_id> --max-bytes 200000                 # status, outcome, error, steps[], artifacts[], audit[], approvals[]
$A GET /runs/<run_id>/artifacts
$A GET /runs --query workflow_id=<wf_id> --query page_size=5
```

`GET /runs` filters: `workflow_id`, `status` (repeatable: `pending`, `running`,
`awaiting_approval`, `awaiting_login`, `degraded`, `succeeded`, `partially_failed`, `failed`,
`cancelled`), `since` (ISO-8601 with timezone), `q`, `mine=true`, `page`, `page_size`. Run
rows carry full inputs and outputs and can be very large: keep `page_size` small and pick
fields. To wait for a run, poll `GET /runs/<run_id>` every few seconds until `status` is no
longer `pending` or `running`; `awaiting_approval` / `awaiting_login` need a person in the Portal.

**Cannot do:** upload input files, cancel or rerun a run, download artifact contents, start a
run on production.
