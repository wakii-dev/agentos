# capability-registry-orchestrator — Stage R1 (T-3, T-4, T-4b backend, T-5 offline)

> Wave 2 slice **R1** · branch `feat/digital-worker-factory` (worktree `tmp/wt-factory`, base `dc533e04`) · Owner KhoiPD@fpt.com · no commit (orchestrator commits after the gate).
> Harness: **Tool** (registry = one projection over the source rows) · **Governance** (deny-by-default via `allowed_labels`, card review + audit) · **Context** (backfilled corpus, reviewed cards indexed as `origin='card'`) · **Validation** (deterministic renderer + hashes, stale-card refusal).

## Files

**New**
| File | What |
|---|---|
| `services/runtime/capabilities/__init__.py` | package doc (import-light: `migrations` imports `cards_ddl` at boot) |
| `services/runtime/capabilities/registry.py` | `list_capabilities(conn, principal, *, tenant_id, kinds)` read projection; `published_workflows`, `running_version`, `typed_inputs`, `mcp_tool_refs`, `definition_tool_refs`, `all_published_workflow_ids` |
| `services/runtime/capabilities/cards_ddl.py` | `capability_cards` DDL (`statements()`), `CARD_STATUSES`, `CARD_KINDS` |
| `services/runtime/capabilities/card_render.py` | pure: `canonical_card`, `card_hash`, `option_title`, `order_shortlist`, `render_options`, `prompt_hash` |
| `services/runtime/capabilities/cards.py` | `workflow_card_body`, `upsert_draft`, `generate_workflow_cards`, `ensure_system_cards`, `approve`, `retire`, `list_cards`, `get_card`, `index_card`, `uncovered_workflows`, `CardError` |
| `services/runtime/capabilities/system_cards.py` | hand-written bilingual cards: `kb:default`, `status`, `teach`, `smalltalk`, `out_of_scope` |
| `services/runtime/intent/backfill.py` | T-3 command + `missing_examples` (gauge `agentos_intent_examples_missing{tenant}`) + `backfill_tenant` |
| `services/tests/_capability_support.py` + `test_capability_{registry,cards,card_render,backfill,routes}.py` | tests (support module = helper, not a test) |

**Filled pre-registered stubs**: `services/runtime/migrations/capability_cards.py`, `services/api/routes_capabilities.py`. Nothing else touched (no edit to `migrations/__init__.py`, `_app_bootstrap.py`, `published.py`, `examples.py`, `context.py`, permissions, ui-v2).

## Autonomous decisions (for spec §Design)
- **AD-R1-1 Path.** `GET /capabilities` already exists (carried GLOBAL capability catalog, `routes_workers.list_capabilities_catalog`, pinned by `test_sot_closeout_a1::TestCapabilities` + `test_endpoint_auth::TestCapabilitiesCatalog`). A second registration would silently shadow one of them. Registry = **`GET /capabilities/registry`**; card review beside it under `/capabilities/cards*`. Test pins that the router does not register `/capabilities`. → spec R-1/T-4 text + curl gate should read `/api/capabilities/registry` (OQ-R1-1 if B prefers renaming the legacy one).
- **AD-R1-2 Gates with existing keys** (permissions.py is not mine): registry read = `intent.route` (baseline role; the items are then `allowed_labels`-filtered); card review = `capabilities.admin` (admin floor; pilot reviewer = B). A dedicated `capability.card.review` key = IR-2.
- **AD-R1-3 Backfill is a separate module** `python -m services.runtime.intent.backfill` (spec text said `intent.examples --backfill`; `examples.py` is not mine). **Dry-run unless `--apply`**; never at boot (OQ-2).
- **AD-R1-4 Workers / tools are never listed on their own**: a worker only through a visible workflow it owns, a tool only when a visible skill/workflow op-chain calls it (and the tenant `allow_tools` permits it). Skills are filtered per ROW with the same visibility predicate as `context._SKILL_SQL` (its label is per skill TYPE; label-only filtering would expose another owner's personal skill).
- **AD-R1-5 Instances are tenant-scoped**: `instances` = visible rows sharing a `definition_ref` (`pack:<pack_id>/<canonical id>` from `_pack_ref`/`pack_ref`) in the caller's tenant only — no cross-tenant listing (deny-by-default). HO cross-tenant view = OQ-R1-2.
- **AD-R1-6 Cards are drafts until a human approves** — including system cards. EN half of generated cards is empty (`translated_by: null`) until T-19b; system cards ship EN text (`translated_by: "platform"`, `reviewed_by: null`).
- **AD-R1-7 Renderer**: ≤ 7 real options + reserved last "Không phương án nào phù hợp" (= 8 symbols, `decision.SYMBOLS`); more ⇒ `ValueError` (no silent cut). Scores rounded to 6 dp before ordering.

## Contracts and shapes

### `GET /capabilities/registry?kind=…&cursor=…&limit=…` (`intent.route`)
`{"items": [Item], "has_more": bool, "next_cursor": str|null}` — cursor = urlsafe-b64 JSON `[kind, id]`, order `(kind, id)`, `limit` 1..200 (default 50). Bad cursor / unknown kind ⇒ 422.
Item (all kinds): `kind` (`workflow|worker|skill|tool`) · `id` · `label` (`workflow:<id>` / `skill:<type>` / `null` for worker+tool) · `ref` (`<id>@<version>`; tool `server/tool`) · `version_hash` (workflow: `workflow_versions.definition_hash` of running version, else `definition_hash(definition_json)`; skill: `skill_versions.definition_hash`; tool: `schema_hash`) · `tenant_id` · `name` · `purpose` (first sentence, same cut as generated examples) · `inputs [{name,type,required}]` · `owner_sub` · `status` · `definition_ref` · `instances [{tenant_id,id}]`.
Extra: workflow `visibility, worker_id, tools ["server/tool"]`; skill `visibility, tools`; worker `visibility, workflows [labels]`; tool `effects, delegation_level`.

### `capability_cards` (migration `capability_cards.py`, RLS `capability_cards_tenant`)
`id` (`cc_<sha256(tenant␟label)[:20]>_v<n>`) · `tenant_id` · `label` · `kind` CHECK (`workflow, skill, kb, status, teach, smalltalk, out_of_scope, none`) · `card_version ≥1` · `card_hash` (`sha256:` over canonical body) · `version_ref` · `version_hash` · `body JSONB` · `status` CHECK `draft|approved|retired` · `generated_by` · `approved_by` · `approved_at` · `retired_reason` (`superseded|rejected|…`) · `created_at` · `updated_at`. UNIQUE `(tenant_id,label,card_version)`; partial UNIQUE one `approved` per `(tenant_id,label)`.
Card body: `{kind, family (task|question|status|teach), label, vi:{name,purpose,keys[],examples[≤3],not_this[{hint,see}]}, en:{…, translated_by, reviewed_by}, slots[{name,type,required}], filters:{tenant,visibility,worker_id}, source:{ref, version_hash}}` — `card_hash` covers both languages + slots + source.
Generation (deterministic, no model): examples = pack-authored (`intent.examples` when the pack dict is passed, else `intent_example` rows `origin='seed'`, `source_ref LIKE 'pack:%'`) then generated templates; `not_this` from pack `negative_examples` (`see: null`); `keys` = MCP server keys of the op-chain + domain.
Audit `audit_events.event_type` = `capability_card.generated|approved|retired`, payload `{card_id,label,…}`. Index on approve: `intent_example` `origin='card'`, `source_ref='card:<id>'`, texts = vi+en name/purpose/examples (non-empty, de-duplicated); supersede/retire deletes them.

### Card endpoints (`capabilities.admin`)
| Verb path | Body | Result / errors |
|---|---|---|
| `GET /capabilities/cards?status&label&cursor&limit` | — | cursor envelope, order `(label, card_version)` |
| `POST /capabilities/cards/generate` | `{workflow_ids?: [str] (≤500), system: bool=false}` (extra=forbid) | `{"workflows": {created[], unchanged[]}, "system"?: {…}}` |
| `POST /capabilities/cards/{card_id}/approve` | — | `{card_id, status:"approved", indexed, index_rows?, superseded[]}`; 404 `card_not_found`, 409 `card_retired` / `card_stale` (running version moved) |
| `POST /capabilities/cards/{card_id}/retire` | `{reason="rejected"}` | `{card_id, status:"retired"}` (idempotent) |
| `GET /capabilities/coverage` | — | `{tenant_id, missing_examples[ids], uncovered_cards[ids]}` (also sets the gauge) |
Rules: regenerate of an unchanged card / of a text the reviewer REJECTED = no new draft; newer draft retires older drafts; approving vN retires approved vN-1; index failure ⇒ `indexed:false` + `agentos_capability_card_index_errors_total`, re-approve re-syncs. Metric `agentos_capability_card_events_total{event}`.

### Renderer (for Stage 2 / T-10 — wire into `intent.decision.build_state`)
`render_options([(card_body, stage_a_score)…], mode="vi"|"en"|"bilingual") -> (text, {symbol: label})`, line `A) <name> — <purpose> [không phải: <hint>]`, order `(-round(score,6), label)`, last line `<sym>) Không phương án nào phù hợp` → label `"none"`. `option_title(body, mode)` = the same line without symbol (drop-in for `build_state(titles=…)`). `prompt_hash(text)` for `intent_event`.

### T-3 command
`AGENTOS_DB_URL=… python -m services.runtime.intent.backfill (--tenant T … | --all-tenants) [--apply] [--only-missing]` → JSON report per tenant `{tenant, applied, targets, missing_before[], refreshed[], errors{id: msg}, missing_after[]}`; exit 0 ⇔ no published workflow left with 0 `workflow:<id>` examples. Runs the SAME `examples.refresh_workflow_examples` as the publish door (no second generator).

## Tests (real output, PG :5434 inside the mutex)
- R1 + neighbours: `test_capability_{registry,cards,card_render,backfill,routes}.py` + `test_endpoint_auth::TestCapabilitiesCatalog`, `test_sot_closeout_a1::TestCapabilities`, `test_intent_routes`, `test_intent_examples_seed`, `test_dwf_lib_intent_origins`, `test_api_route_prefixes`, `test_intent_events`, `test_dwf_lib_set_published` → **`112 passed, 1 warning in 21.48s`**. R1 new = 46 (registry 12 · cards 13 · render 9 · backfill 7 · routes 5).
- Exit-gate items: SQL "published with 0 examples" 3 → **0** after `--apply` (`test_published_workflows_with_zero_examples_go_to_zero`, also via `main()` exit code); `/capabilities/registry` filtered by `allowed_labels` (`test_the_filter_is_allowed_labels_itself_not_a_second_rule`, `…no_allowed_labels_sees_nothing`, tenant + owner tests); renderer byte-identical across 20 shuffles + exact text pinned; migration twice.
- **Migration twice, fresh DB, full `migrations.apply`**: `pass 1 ok`, `pass 2 ok`; `capability_cards` 16 columns, policy `capability_cards_tenant`, indexes `capability_cards_pkey, idx_capability_cards_tenant_status, uq_capability_cards_one_approved, uq_capability_cards_version`. Also `test_the_migration_is_idempotent` (applies twice on the clone).
- ruff clean on every new/changed file; LOC: largest `cards.py` 319, route 194 (≤ 400), tests ≤ 267. `scripts/secret-scan.sh` on all R1 files → `BLOCK=0 WARN=0 INFO=0 CLEAN`. No `os.getenv` in R1 code.

## Red-on-revert (each reverted, run, restored; `cmp` against backup)
| Revert | Result |
|---|---|
| registry uses all published ids instead of `allowed_labels` | `test_the_filter_is_allowed_labels_itself_not_a_second_rule` **1 failed** |
| backfill `apply` loop disabled | `test_published_workflows_with_zero_examples_go_to_zero` **1 failed** |
| renderer ordering removed | `test_the_option_block_is_byte_identical_across_runs_and_input_orders` **1 failed** |
| stale-version check in `approve` removed | `test_a_card_for_an_old_version_cannot_be_approved_and_coverage_drops` **1 failed** |
| supersede no longer drops the old card's index | `test_approving_a_new_version_supersedes_the_old_and_moves_the_index` **1 failed** |
| partial UNIQUE "one approved per label" removed | `test_one_approved_card_per_label_is_enforced_by_the_schema` **1 failed** |

## T-5 baseline (offline part only; fresh DB, `intfloat/multilingual-e5-base` offline cache, guard skip, `LLM_DECISION_ENABLED=false` ⇒ no model/network call)
**A. Chat-routes golden** (`fixtures/intent_golden/chat_routes.json`, written blind, n=70, T0 = `router.knn`+`decide`; KB corpus = the small synthetic stand-in of `test_intent_chat_golden`, so KB numbers are a floor). "before" = workflows published with NO generated examples (the CI state RC-1), "after" = `refresh_workflow_examples` (= what backfill/the door writes):
| family | n | strict before → after | to_kb before → after | T1-escalated before → after | false_run |
|---|---|---|---|---|---|
| all | 70 | 0.357 → **0.514** | 0.186 → 0.071 | 0.429 → 0.457 | 0 → 0 |
| workflow ("việc") | 18 | **0.000 → 0.444** | 0.111 → **0.000** | 0.833 → 0.556 | 0 → 0 |
| status | 16 | 0.250 → 0.750 | 0.062 → 0.000 | 0.062 → 0.125 | 0 |
| kb | 25 | 0.400 → 0.200 | 0.400 → 0.200 | 0.560 → 0.800 | 0 |
| teach | 11 | 1.000 → 1.000 | 0 | 0 | 0 |
Reading: without examples NO workflow turn can be routed (strict 0); with them, workflow turns never fall to KB here, but the KB side loses because workflow/status examples now compete and T0 escalates (T1 off ⇒ clarify) — the max-sim imbalance RC-3, which Stage 2 (T-10 balanced scoring) addresses. These numbers are strict T0; nothing hand-tuned.
**B. Intent golden through `gateway_turn`** (`intent_golden_run` → `intent_golden_score`, T1 off):
| set | n | strict | wrong_route | effectful | rbac_leak | clarify_rate | p50 / p95 | top miss cause | verdict |
|---|---|---|---|---|---|---|---|---|---|
| golden | 330 | 0.5273 | 0.0364 | 0.0284 | 0 | 0.4939 | 0.016 / 0.020 s | `clarify:tier_unavailable` 137 | FAIL (exit 1) |
| heldout | 135 | 0.5259 | 0.0444 | 0.0694 | 0 | 0.4963 | 0.017 / 0.021 s | `clarify:tier_unavailable` 55 | FAIL (exit 1) |
Other golden misses: near_duplicate 7, wrong_label 7, fallback_below_tau 4, kb_scope_near_miss 1. This is the router-only floor with the decision tier off (the CI state, TD-0298). The real-model run through the ingress (T1 on) stays the orchestrator's stage-gate step; kb_misroute / family / clarify_precision are not in `intent_golden_score` yet (T-12).

## Scope status
- **T-3 ✅** backend: command + gauge + idempotent + exit code = gate (test DB). ❌ not run on kind/CI (no cluster in this wave; CI needs B, OQ-2).
- **T-4 ✅** backend: projection over workers/workflows+versions/skills+versions/mcp_server_tools, `allowed_labels`-filtered, tenant-scoped, instances; route `GET /capabilities/registry` (see AD-R1-1). ❌ curl via ingress not done (no kind this wave).
- **T-4b ✅ backend**: table + migration (idempotent, RLS), generator from pack/spec, system cards, review state + audit, `origin='card'` index, deterministic renderer (byte-identical test), approval API. ❌ review SCREEN (C-portal/later — see UI needs below); ❌ "every published workflow has an approved card" needs B to review on a real tenant; ❌ EN text for generated cards (T-19b).
- **T-5 ✅ offline part** (numbers above). Real-model T1-on run = orchestrator gate.

## Integration requests
- **IR-1 (contracts)**: add `/capabilities/registry`, `/capabilities/cards`, `/capabilities/cards/generate`, `/capabilities/cards/{card_id}/approve`, `/capabilities/cards/{card_id}/retire`, `/capabilities/coverage` + `CapabilityItem`, `CapabilityCard`, `CapabilityPage`, `CardPage` schemas to `contracts/openapi/agentos-core.yaml` (shapes above) → `make contracts-gen` (not my files).
- **IR-2 (permissions)**: optional dedicated key `Permission("capability.card.review", ("platform.admin",), "Duyệt capability card", admin_floor=True)` in `services/api/permissions.py`, then switch `routes_capabilities.REVIEW_PERMISSION`.
- **IR-3 (door hook, A-lib/B-gate owner)**: to keep cards current without a manual generate, call `capabilities.cards.generate_workflow_cards(conn, tenant_id=…, actor="publish", workflow_ids=[id])` in `workflow_versions.refresh_published_examples` (post-commit, degrade-to-resolvable like the corpus refresh). Not done: `published.py` is not mine.
- **IR-4 (Stage 2 / T-10)**: `intent.decision.build_state(titles=…)` ← `card_render.option_title(card.body, mode)` for approved cards; record `prompt_hash` in `intent_event`.

## Card-review UI needs (for the C-portal / later screen, OQ-6)
List drafts (`GET /capabilities/cards?status=draft`, cursor), side-by-side VI/EN of `body` (name, purpose, keys, examples, not_this, slots), `version_ref` + "card describes running version?" (409 `card_stale` ⇒ offer "Sinh lại" → `POST …/generate {workflow_ids:[id]}`), buttons Duyệt (`…/approve`) / Từ chối (`…/retire {reason}`), coverage banner from `GET /capabilities/coverage` (missing examples + uncovered cards), and a "Năng lực" list from `GET /capabilities/registry` (filter chips by `kind`). Gate `capabilities.admin` (review) / `intent.route` (list). Editing a card body is NOT in the backend yet (OQ-R1-3).

## Open questions / new debt
- **OQ-R1-1 (B)**: keep `/capabilities/registry`, or move the legacy global catalog off `/capabilities` (contract + FE + 2 tests) so the spec path can be used?
- **OQ-R1-2 (B)**: HO view of a shared definition across tenants (instances in other tenants) — needs a `ho_access` policy decision; today instances are caller-tenant only.
- **OQ-R1-3 (B)**: should reviewers EDIT card text (new draft version from a submitted body)? Needed before T-19b EN review; not built (no spec text for the edit verb).
- **OQ-R1-4**: `not_this[].see` is `null` for pack negatives (packs carry no target label); fill in review or extend pack v2 `negative_examples` with `see`.
- Debt P2: `refresh_workflow_examples` re-runs `ensure_platform_pack` + `sync_kb_examples` (≤ 2000 KB rows) PER workflow — the backfill over N workflows repeats the KB sync N times; split a tenant-level step out of the per-workflow refresh (owner of `examples.py`).
- Debt P2: `agentos_intent_examples_missing` is refreshed only by `GET /capabilities/coverage` and the backfill command (a CLI process is not scraped) — add a periodic refresh (worker schedule) if the dashboard needs it live.
- Debt P3: registry pagination is in-memory over the bounded `allowed_labels` set (≤ 200/family); fine now, revisit if the cap grows.
- Debt P3: `registry.first_sentence` imports `intent.examples._first_sentence` (private) to keep one cut; promote it to a public helper when `examples.py` is next touched.

## Versions
No new dependency. Context7: n/a (no new library/API). psycopg / FastAPI / prometheus_client already pinned in `.venv`.
