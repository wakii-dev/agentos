# Recipes

`A="python3 <skills dir>/agentos-api/scripts/agentos_api.py"` (any folder; in the AgentOS
repo `<skills dir>` is `.claude/skills`). Body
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

**Cannot do:** change the steps through `PUT /workflows/<wf_id>` (not in the allowlist; the API
answers 409 for a published workflow). The steps of a pack workflow, or of one created from
source, are edited from its source (recipe (f)); a new workflow is created from source (recipe
(g)); anything else still goes through the pack in the repo.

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

## (f) Edit the steps of a published pack workflow

For a workflow that an installed pack ships. You edit its SOURCE, the definition as the pack
author wrote it (`skill_ref` + `params`, `${table.<name>}`), not the compiled definition that
`GET /workflows/<wf_id>` shows. The server compiles and checks the source like a pack install,
so a step can use only what the tenant already has: a published library skill at that version,
an installed table, a server and tool the workflow's pack declares. Anything else answers 422
and still needs a pack change.

```bash
$A GET /workflows/<wf_id>/source --max-bytes 2000000 > /tmp/source.json
#   → {workflow_id, version, source_version, source_origin: "pack"|"api", pack_id, stale, definition}
```

Edit `definition` in a copy (add, change, remove or reorder steps; inputs; `result_steps`), then
preview. A dry run writes nothing:

```bash
python3 - <<'PY'
import json
src = json.load(open("/tmp/source.json"))
definition = src["definition"]
# ... change definition here ...
json.dump({"base_version": src["version"], "definition": definition, "dry_run": True},
          open("/tmp/edit.json", "w"), ensure_ascii=False)
PY
$A POST /workflows/<wf_id>/source-edits --write --data /tmp/edit.json
#   → {status: "dry_run", version: "<next>", stale, tables:[{name, version}],
#      diff:{steps_added, steps_removed, steps_changed:[{step_id, changed_keys}], inputs_added, inputs_removed},
#      credentials_missing:[{usage_id, server_key, reason, message}], credentials_reused:[...]}
```

Show the user the diff. **Write** for real after their yes: the same body with `"dry_run": false`
and a one-line `changelog`. The workflow is published as the next minor version.

- A dry run also needs `--write` (it is a POST) but changes nothing; the user's yes is for the
  real request.
- To copy a step from another workflow, read that workflow's source and copy the step object;
  fix its `id`, `depends_on` and the references to other steps.
- A shared block (`include_blocks` in the repo's authoring files) does not exist on the server.
  Copy its expanded steps (ids `ib_*`) from the source of a workflow that already has the block.
- `stale: true` means the running version is newer than the source (a wording edit, a table
  republish or a Publish came after it). The real request then answers 409 unless the body has
  `"allow_stale_source": true`; the diff of the dry run shows what would be replaced. Wording
  edits made with recipe (e) after the source are lost: apply them again afterwards.
- `credentials_missing` in the dry run lists the new steps that call a system with the
  workflow owner's connection and have none yet; the real request would answer 409 for them.
  Add `"reuse_credentials": {"<new step id>": "<running step id>"}` to the body: the new step
  then uses the connection that running step already has for the same server. Run the dry run
  again until `credentials_missing` is empty. It only reuses a connection the workflow already
  has (it never takes a secret), needs the right to manage connections, and names new steps
  only; a step the running version already has is bound in the Portal as usual.
- Every `${table.<name>}` is bound to the newest version of that table (`tables` in the answer).
- `base_version` must be the running version (409 otherwise: read again). A source that compiles
  to the running version answers 409.
- These keys of `definition` must stay exactly as read (absent stays absent): `_pack_ref`,
  `workflow_id`, `triggers`, `mcp_server_strategies`, `_authorization_grants`. A new or changed
  step cannot embed its own skill (`config.skill_spec`); it uses `skill_ref`. A library skill
  that is deprecated answers 422: point the step at its replacement.
- The source read back already has the pack's install-time values filled in (`${tenant.*}`,
  `${deploy.*}`). Do not write such a reference in an edit (422); write the value itself.
- The script refuses a body that carries `***`: that is a value it hid when printing (a key
  ending in token, secret, password, key). Put the real value back from the pack file.
- The publish gate runs on the real request only; its 409 names the reason and the workflow
  keeps its version. The dry run does not prove the gate will pass.
- The edit lives in the database. A pack sync keeps it while the pack's version of this
  workflow is not higher; when the pack ships a higher version, the pack replaces it. To keep
  the change, copy the source back into the pack in the repo (ids in a source read from a
  shared pack carry the tenant suffix; the pack file does not).
- `"publish": false` writes a draft instead of publishing: nothing that runs changes. Test it and
  publish it as in recipe (g) steps 3-5. A workflow created from source that was never
  published accepts only `"publish": false`.

## (g) Create a new workflow from source

The API creates a workflow too (`POST /workflows/source-creates`). Write its source as in recipe
(f) (`skill_ref` + `params`, `${table.<name>}`); it is compiled against ONE installed pack
(`pack_id`), so it can use only that pack's servers and tools, published library skills and
installed tables. The first version is a draft: nobody else can run or publish it.

1. Dry run (writes nothing; still needs `--write`, the user's yes is for step 2):

```bash
{"pack_id": "<pack>", "workflow_id": "<new_id>", "name": "<name>", "description": "<what it does>",
 "definition": {"steps": [...]}, "dry_run": true}
$A POST /workflows/source-creates --write --data body.json
#   → {workflow_id, pack_id, worker_id, visibility, status: "dry_run", version: "1.0.0", tables,
#      steps, approval_required_steps, credentials_missing, definition_hash}
```

2. **Write** the draft: the same body without `dry_run` → `{status: "draft", version_id, version:
   "1.0.0+snapshot.<hash>", ...}`. Keep `version_id`.
3. **Write** a test run pinned to the draft (recipe (d), CI profile only):
   `{"workflow_id": "<new_id>", "inputs": {...}, "workflow_version_id": "<version_id>"}`.
4. Read the run (`GET /runs/<run_id>`) until it ends. Publishing needs `status: succeeded` and
   `outcome: completed`, or `rejected` (an approver said no: the steps after the approval did
   not run). To change a step, send `source-edits` with `"publish": false` (recipe
   (f)): that is a new draft, test that one.
5. **Write** the publish: `$A POST /workflows/<new_id>/publish --write --query version_id=<version_id>`
   → `{id, status: "published", version: "1.0.0", version_id, draft_version_id, test_run_ids,
   test_runs_rejected, forced}`. A 409 with `reason: no_passing_test_run` carries `next`
   (`start_test_run` · `decide_approval` · `wait` · `fix_and_rerun`) and `test_runs`
   (`[{run_id, status, outcome}]`): do what `next` says, then publish again.
   Only when no test can run at all, ask the user for a reason and add
   `--query force=true --query reason="<why>"` (kept in the audit). A 409 with
   `stale_draft` means another version was published after the draft was written: read
   `GET /source` again and write a new draft (force does not bypass it).

- `workflow_id`: lowercase letters, digits and `_`, 3-80 characters, starting with a letter. A
  taken id (in the database or in a pack of the image) answers 409.
- `visibility` defaults to `personal`. `department`, `tenant` or `ho`, or any step in
  `approval_required_steps` (an L3+ skill type, e.g. a write to a system), needs the approver
  right (`workflow.publish_wide`); without it the answer is 403.
- `worker_id` may be omitted: it is always the pack's digital worker, and the profile must own or
  manage it.
- `definition` must not carry `triggers`, `mcp_server_strategies`, `_authorization_grants`,
  `_source_pack`, an embedded `config.skill_spec`, `${tenant.*}` or `${deploy.*}` (422).
- `credentials_missing` lists the steps that call a system with the owner's connection and have
  none yet: the owner binds it in the Portal before the publish gate lets them through.
- `"publish": true` in step 2 publishes 1.0.0 at once, with no test run. Use it only when the user
  asks for that.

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

Optional body key: `workflow_version_id` (pin an exact version; unknown id is 404; a draft of a
workflow created from source runs only for its owner or an admin, others get 403
`draft_owner_only`). Do not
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
