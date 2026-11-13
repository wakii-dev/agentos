# digital-worker-factory — Stage 0A · slice A-lib

> Deliverables: factory **T-0a**, **T-0b**, **T-1 (loader)** · registry **T-1**, **T-2**.
> Harness: Tool (skill library), Validation (usage binds only reviewed definitions; params never change the op-chain), Governance (one publish door + pluggable pre-publish gate), Context (intent corpus on publish).
> Owner: KhoiPD@fpt.com · no commit (orchestrator commits after the gate).

## Files changed

**New**
| File | What |
|---|---|
| `services/runtime/workflow_versions/published.py` | `set_published` (ONE writer of `workflows.status='published'`), `register_pre_publish_hook` / `unregister_pre_publish_hook`, `PublishContext`, `Published`, `refresh_published_examples` (post-commit half) |
| `services/runtime/workforce_seed/pack_v2.py` | pure pack v2 reads: kind, `workflows[]` (v1 `workflow` = 1-item list), intent/trigger shape, `intent_labels` check, `deployment` tenants |
| `services/runtime/workforce_seed/skill_library.py` | library entries validate/seed/publish; `resolve_step` (skill_ref → embedded skill_spec + `skill_refs` entry); `apply_params`; `library_row_id` |
| `services/runtime/workforce_seed/pack_intent.py` | authored pack examples → `intent.events.upsert_example` (origin `seed`, source_ref `pack:<pack_id>`), replace-on-reseed, degrade-to-resolvable |
| `services/runtime/workforce_seed/writers.py` | worker/server/tool/manager writers moved out of loader (§6.2 budget) + `workers.owner_sub` |
| `services/tests/_dwf_lib_support.py` + `test_dwf_lib_{pack_v2,skill_refs,set_published,skill_review,intent_origins,shared_instances}.py` | tests (support module is a helper, not a test) |

**Modified (owned)**: `workforce_seed/loader.py` (v2 loop, library packs, tested→set_published, post-commit corpus), `workflow_versions/{__init__,publish,seed}.py` (`derive_skill_refs` at every publish; template seed via the door), `intent/schema_ddl.py` (origins + guarded CHECK re-create), `skills/lifecycle.py` (library review, deprecate → proposals).

**Callers re-routed to `set_published`** (minimal edits, outside my dirs):
| File | Was | Now |
|---|---|---|
| `services/api/routes_workflows.py` `POST /{id}/publish` | `UPDATE … status='published'` | `set_published(cur, …, source="route_publish")` + `refresh_published_examples` after commit |
| `services/api/_workflows_lifecycle_routes.py` restore | same | `source="restore"` + refresh |
| `services/api/_workflows_lifecycle_state.py` unarchive | `UPDATE status=%s` (published) | door when target=published, else draft UPDATE; refresh (file kept at 499 ≤ 500) |
| `services/runtime/ai/activate_flow.py` teach activation | INSERT `'published'` | INSERT `'tested'` + `set_published(conn.cursor(), …, source="teach_activation")` (669 ≤ ceiling 675) |
| `services/api/routes_teach.py` | own `refresh_workflow_examples_safely` call | `refresh_published_examples(Published(...))` — the door's post-commit half |
| `services/runtime/cross_domain/enterprise_service.py` | INSERT/ON CONFLICT `status='published'` | INSERT `'tested'` + door (`source="cross_domain"`) |
| `services/runtime/workflow_versions/seed.py` (+ `ai/builtin_usecase_teams` via `seed_one_template`) | INSERT `'published'` | INSERT `'tested'` + door; `created_unpublished` when a hook refuses; refresh for created templates |

**Skills review wiring**: `services/api/_skill_permissions.py` (+`skill.library.publish`, roles `platform.admin`, admin floor), `services/api/routes_skills_lifecycle.py` (passes `is_library_maintainer`).
**Tests adjusted for the new door/permission** (not mine, minimal): `test_activate_flow.py` (double gets `cursor()`; +1 test), `test_group_key_reconcile.py` (same double), `test_intent_chat_kinds.py` (accepts `refresh_published_examples`), `test_skills_routes.py` + `test_rbac_matrix.py` (catalog lists `skill.library.publish`), `test_workforce_seed_pack.py` (+v2 seed-twice).

## Contracts and shapes

### Pack v2 consumed by the loader (validated against A-schema's `worker-pack.schema.json` in `test_the_loader_shapes_validate_against_the_worker_pack_contract`)
```json
{
  "pack_id": "dwf-lib-demo", "pack_version": "2.0.0", "schema": 2, "tenant_id": "fptshop",
  "worker": {"worker_id": "wk_…", "display_name": "An …", "owner_sub": "<keycloak sub>", "…v1 keys": "…"},
  "mcp_servers": [{"server_key": "inside", "base_url": "…", "token_strategy": "user",
                   "allow_tools": ["leave_balance"], "tools": [{"name": "leave_balance", "effects": "read",
                   "delegation_level": "L1", "input_schema": {}, "output_schema": {}}]}],
  "workflows": [{
    "id": "wf_x", "name": "…", "version": "1.0.0", "status": "published",
    "data_purpose": "…", "data_classes": ["employee"],
    "intent": {"examples": ["≥8 …"], "negative_examples": ["≥3 …"]},
    "triggers": [{"kind": "chat"}],
    "definition": {"inputs": [], "steps": [
      {"id": "read", "type": "ai_generated", "depends_on": [],
       "skill_ref": {"skill_id": "sk_demo_read_balance", "version": "1.0.0"},
       "params": {"employee": "${initiator}"}},
      {"id": "approve", "type": "approval", "depends_on": ["read"], "approver_role": "…"},
      {"id": "write", "type": "ai_generated", "depends_on": ["approve"], "guard": "…",
       "skill_ref": {"skill_id": "sk_demo_open_ticket", "version": "1.0.0"}}]}
  }],
  "intent_labels": ["workflow:wf_x"]
}
```
Library pack:
```json
{"pack_id": "library-demo", "pack_version": "1.0.0", "schema": 2,
 "deployment": {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"]},
 "skills": [{"skill_id": "sk_demo_read_balance", "version": "1.0.0", "status": "published",
             "owner": "<maintainer sub>", "mcp_server": "inside", "tools": ["leave_balance"],
             "credential": "required", "parameters": [{"name": "employee"}],
             "spec": {"skill_id": "sk_demo_read_balance", "…SkillSpec": "…"}}]}
```
Loader rules (field by field):
- `workflow` XOR `workflows`; workflow ids unique; `status` ∈ `tested|published` (default `published` = "promote via the door"); `triggers[].kind` ∈ `chat|schedule|ticket|handoff` (`handoff.from` required); `intent` keys only `examples`/`negative_examples`, no text in both; ≥8/≥3 minimum is **lint's** (0B), not the loader's.
- `intent_labels[]`: valid gateway label, `workflow:`/`status:` + a workflow id **of this pack**.
- `deployment`: absent ⇒ `tenant_id` (single instance, ids unchanged); `ho_shared` ⇒ library AND worker packs install into every listed tenant in one call (one transaction per tenant). A `tenant_id` override on a shared pack must be one of its tenants and installs that same instance.
- Library entry: `skill_id` `^[a-z][a-z0-9_]{0,80}$` = `spec.skill_id`; `credential: "required"` iff the spec has an MCP op; `mcp_server`/`tools` must equal the op's server/tools; `parameters[].name` ⊆ `spec.inputs[].name`; `status` `draft|published` (`deprecated` refused — use `deprecate_skill`). Name/description come from `spec.name`/`spec.mission`; owner from `owner` (else `built_by`).
- Usage step: `skill_ref` + optional `params` (keys ⊆ declared inputs; values replace `${<input>}` inside operation `params` only — whole-token keeps the type). `config` + `skill_ref` together ⇒ refused.

### DB shapes written
- `skills.id` of a library definition = **`<skill_id>.<tenant>`** (`library_row_id`), `visibility='ho'`, status `draft` on install. `skill_versions.spec_json.skill_id` = logical id ⇒ equal `definition_hash` across tenants (tested).
- `workflow_versions.skill_refs` = `[{"skill_id": "<row id>", "version": "x.y.z", "ref": "<skill_id>@x.y.z"}]` (what `skills/dependents.py` joins on). Derived by `publish_version` from `step.config.skill_ref = {skill_id, version, row_id}` when the caller passes none ⇒ route publish/restore record usages too. Malformed `skill_ref` ⇒ `PublishRefused("skill_ref_malformed")`.
- Workflow rows are written `tested`; declared-`published` ones go through `set_published` **in the same transaction** (no window). Summary adds `workflow_ids`, `published`, `unpublished {id: reason}`, `skill_refs` (v1 keys unchanged; `workflow_id` = first).
- `workers.owner_sub` = `COALESCE(pack, existing)`.
- **Shared (ho_shared) worker instances** (orchestrator decision on OQ-1, `pack_v2.instance_view`): `workers.worker_id` = `<worker_id>.<tenant>`, `workflows.id` = `<workflow id>.<tenant>` (versions follow: `workflow_versions.workflow_id` qualified, version ids are uuids already); `tenant_id` columns hold the tenant. No column exists for the canonical id, so it is METADATA: `workflows.definition_json._pack_ref = {pack_id, workflow_id}` (no tenant inside ⇒ identical in every instance) and `workers.config_json.pack_ref = {pack_id, worker_id, tenant_id}` (merged with `||`, `{}` for non-shared ⇒ no-op). Every `workflow:<id>`/`status:<id>` label of the pack (definition chips, `intent_labels`, pack examples) points at the instance. Persona name: `uq_workers_display_name_ci` is GLOBAL, so each instance's `display_name` = canonical `disambiguate_persona_name(name, tenant)` (e.g. "An Phépfptshop") — see OQ-1b. Other tables written are already tenant-keyed (`mcp_servers`/`mcp_server_tools` `(tenant, key)`, `user_manager_override (tenant, user)`, `intent_example`). Single-tenant packs keep their ids (pinned by `test_a_single_tenant_pack_keeps_its_ids`).
- Shared result shape: `{"pack_id", "pack_version", "kind": "worker", "instances": [<single-instance summary>…]}`.
- **Refused publish** (orchestrator contract): the hook runs inside `SAVEPOINT dwf_pre_publish`; on `PublishRefused` → `ROLLBACK TO SAVEPOINT`, row stays `tested`, the pack still installs (no error), reason in `summary["unpublished"][wf_id]` AND an `audit_events` row `workflow.publish_refused` `{workflow_id, status: "tested", pack_id, reason}`.
- `intent_example.origin` CHECK = `seed, generated, confirmed, curated, card` (catalog-guarded DROP/ADD inside `schema_ddl.statements`, applied by the existing `migrations/intent_gateway.py`).

### `set_published` (for B-gate, Stage 0B)
```python
set_published(cur, workflow_id, *, tenant_id, version_id=None, version=None,
              definition=None, actor="", source="", published_at=None) -> Published
register_pre_publish_hook(name, hook)   # hook(cur, PublishContext) raises PublishRefused to refuse
PublishContext(workflow_id, tenant_id, version_id, version, definition, actor, source)
refresh_published_examples(published | [published…], connection_factory)  # after commit
```
No commit inside; hooks run in registration order with the caller's cursor; missing row/tenant mismatch ⇒ `PublishRefused("workflow_missing")`; `published_at` = explicit → existing → NOW(). `definition` is `None` for pack seed/unarchive/teach (hook reads `definition_json`/version row). Sources used: `route_publish, restore, unarchive, teach_activation, template_seed, cross_domain, pack:<pack_id>`.

### Library lifecycle
1. seed library pack → rows `draft`; 2. contract trial (T-0c) → `skills.store.mark_tested(signature)`; 3. `seed_worker_pack(pack, maintainer_sub=…)` (or `lifecycle.publish_skill(..., is_library_maintainer=True)`) → `published`. A pack never carries a gate signature. Same version + other hash ⇒ refused; new version with `infer_bump == major` ⇒ refused ("NEW skill_id"); compatible version ⇒ publish proposes upgrades to pinned workflows. Deprecated ⇒ new usage refused, identical installed usage re-seeds. `deprecate_skill(replaced_by=…)` ⇒ one open proposal per workflow using it (`to_version = "<replacement row>@<current>"`), idempotent.

## Tests (real output)
- Exit gate: `pytest test_workforce_seed_pack.py test_dwf_lib_{pack_v2,set_published,intent_origins,skill_review,skill_refs,shared_instances}.py test_de_schedule_and_pack.py test_dwf_worker_pack_schema.py -n 0` → **`108 passed in 20.83s`** (A-lib new: pack_v2 10, skill_refs 17, set_published 9, skill_review 4, intent_origins 2, shared_instances 6; +1 in seed_pack).
- Shared instances (`test_dwf_lib_shared_instances.py`): two tenants from one pack; re-run = same ids, 4 workflows / 4 versions / 2 workers; single-tenant ids unchanged; narrowed run + foreign tenant refused; tenant-filtered isolation of workflows/servers; **RLS**: a NON-owner role with `app.tenant` set sees only its tenant's pack examples (policy `intent_example_tenant`).
- Regression (callers + doubles): `test_de_schedule_and_pack, test_skills_lifecycle, test_dwf_worker_pack_schema, test_intent_chat_kinds, test_activate_flow, test_group_key_reconcile, test_teach_device_steps, test_skills_routes, test_rbac_matrix, test_cross_domain_enterprise, test_usecase_seed_ownership, test_workflow_lifecycle_api, test_routes_teach` → **`340 passed`**; earlier sweep of 46 related files (intent_*, version_pin_*, workflow_lifecycle_*, teach_rec_*, v2_setup_*, tb_*, builder_*, usecase*_seed, phase3_crud, s26a_migrations, mcp_gate, guard_surfaces …) green after the double fixes. No pre-existing red met.
- Migration twice (fresh DB on :5434, full `migrations.apply`): `pass 1 ok`, `pass 2 ok`; CHECK = `… 'seed','generated','confirmed','curated','card'`. Old-CHECK upgrade + idempotency also pinned in `test_dwf_lib_intent_origins`.
- Grep gate: `test_no_second_writer_of_the_published_status` (token-based detector, ignores comments/docstrings; `test_the_detector_catches_the_old_writers` proves it catches both literal and bound-param forms) → 0 offenders outside the exemptions below; `test_every_caller_of_the_door_refreshes_the_corpus` green.
- R-3 grep `\bams\b|\bhr_|lệch quỹ|\bINC-[0-9]|\bSR-[0-9]` on `workforce_seed/*.py` → 0. ruff clean on every changed file. `secret-scan.sh` on changed files → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

Grep exemptions (documented in the test): `intent/dispatch.py` (ephemeral chat-plan rows, never routable), `ai/eval/intent_golden_run.py` (eval fixture), `migrations_phase3.py` (superseded, no caller), `scripts/seed_db.py` (dev script).

## Red-on-revert (each reverted, run, restored)
| Revert | Result |
|---|---|
| hook loop in `set_published` → `[]` | `test_a_refusing_hook_keeps_the_seeded_workflow_tested` **1 failed** |
| `derive_skill_refs` → `[]` + loader stops passing `skill_refs` | `test_publish_records_skill_refs_and_dependents_find_the_usage` **1 failed** |
| maintainer check → `if False` | `test_a_library_definition_needs_the_maintainer_review` **1 failed** |
| `EXAMPLE_ORIGINS` back to 3 | `test_dwf_lib_intent_origins.py` **2 failed** |
| old `UPDATE workflows SET status='published'` put back in the publish route | `test_no_second_writer_of_the_published_status` **1 failed** |
| deprecate proposals disabled | `test_deprecate_offers_one_proposal_per_workflow_that_uses_it` **1 failed** |
| `instance_id` returns the bare pack id (rows move between tenants) | two-tenant + isolation + RLS tests **3 failed** |
| `instance_id` adds a random suffix | `test_a_rerun_gives_the_same_ids_and_no_duplicates` **1 failed** |
| labels not re-pointed to the instance | `test_one_call_installs_one_instance_per_tenant` **1 failed** |
| refusal audit row not written | `test_a_refusal_is_a_state_with_an_audited_reason_not_an_error` **1 failed** |

## Versions
No new dependency. jsonschema 4.26.0 + referencing (already in `.venv`, used by A-schema's test) for the contract test. Context7: n/a (no new library/API).

## Scope status
- factory T-0a ✅ (skill_ref + params, skill_refs written, dependents, library packs, deprecated ⇒ seed error, param override ⇒ error).
- factory T-0b ✅ backend (review ⇒ 409 `SkillConflict`; deprecate ⇒ 1 proposal per workflow). Keycloak role ❌ — see IR-1.
- factory R-14 (worker ho_shared instances) ✅ ids/metadata/labels/idempotency/RLS tests; persona naming open (OQ-1b).
- factory T-1 (loader) ✅ `workflows[]`, `intent.examples` via `upsert_example`, `owner_sub`, seed-twice v2, tested-until-gate. ❌ **schedule triggers are validated but NOT armed** (needs Temporal client path; arming lives in route code only) and `connections` not consumed (shape undefined) — see OQ-2/OQ-3. `make contracts-check` is A-schema's.
- registry T-1 ✅ (door + hook, all writers routed, routes_teach separate call replaced by the post-commit half, origins migration, "published ⇒ examples" test). registry T-2 ✅ (shared exit gate above).

## Integration requests / open questions
- **IR-1 (role)**: add `skill.library.maintainer` to `services/api/auth.py::VALID_ROLES` + both realm files (`infra/keycloak/realm-export.json`, `agentos-realm.template.json`; drift test asserts equality) and to `skill.library.publish` default roles. Not done here (realm/auth outside A-lib; B holds `platform.admin` in pilot so the gate is usable now).
- **IR-2 (B-gate 0B)**: register `mcp_credential_gate.assert_bindings_ready` with `register_pre_publish_hook("mcp_credential", fn)` at import of the gate module (worker + api both import `workflow_versions`; make sure the gate module is imported at boot). Map `PublishRefused` from activation/unarchive to 409 (today only publish/restore routes map it; activation would surface a 500).
- **OQ-1 — resolved by orchestrator (2026-10-24)**: tenant-qualified ids `<id>.<tenant>` for shared packs (implemented above).
- **OQ-1b (B)**: persona names are globally unique (`uq_workers_display_name_ci`, relied on by `workers/roster_store.py` name lookups and ETL); instances therefore get the canonical disambiguated name ("An Phépfptshop", "An Phéplongchau"). B: accept, add a per-tenant persona name field to the pack, or scope the index per tenant (core migration + roster lookups).
- **OQ-1c**: `workflows`/`workers`/`mcp_servers` have NO RLS policy at all (checked: only KB, guard, intent, edge tables enable RLS); isolation there is the `tenant_id` filter + tenant-qualified rows. Adding policies to core tables is outside A-lib (TD-0437 family).
- **Pre-existing hazard kept**: a single-tenant pack with a `tenant_id` override still MOVES its rows to the other tenant (`test_two_tenants_get_independent_registries` relies on it); shared packs no longer do.
- `triggers[].from` (handoff) still names the canonical workflow id; the 0C handoff code must map it with `instance_id(from, tenant, shared)`.
- **OQ-2**: arming `schedule`/`ticket` triggers from the loader (Stage 0C T-5 owner?) — needs a reusable "create schedule" helper out of `routes_workflows_schedule.create_schedule`.
- **OQ-3**: pack `connections` (T-1 text) has no defined shape; A-cred's binding model decides it.
- **OQ-4**: v2 packs still must declare `mcp_servers[].tools` inline (the MCP gate resolves tools from the pack); reading tool schemas from mcp-enabler fixtures is lint/0B work.

## New debt (orchestrator to ledger)
- P2 `routes_workflows.publish` / restore / unarchive call the corpus refresh (embedding) synchronously inside async routes; move to `asyncio.to_thread` like `routes_teach`.
- P2 `cross_domain/enterprise_service` publishes compiled rows without a corpus refresh (exempted in the gate test) — cover via registry backfill (R1 T-3) or refresh there.
- P2 `builtin_usecase_teams` seeds through `seed_one_template` but does not run the post-commit refresh (templates do) — backfill covers it.
- P3 `upsert_example` ON CONFLICT updates `origin` but not `source_ref`: a pack phrase identical to a generated one keeps `source_ref=workflow:<id>` with `origin='seed'`.
- P3 `skills.store.mark_tested` flips an already-published skill (older current version) to `tested` while the new version waits for review — older pins resolve only after the publish; pre-existing behaviour, visible in the library flow.
