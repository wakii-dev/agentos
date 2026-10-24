# digital-worker-factory — Stage 1 slice S1-W1 (T-10, W1 "Điều phối ticket AMS") — 2026-10-25

> Worktree `tmp/wt-factory-s1`, branch `feat/digital-worker-factory-s1` @ `78d3366c`. Nothing committed. No kind.
> Harness: **Context** (masterdata PL/Assignee + use-case catalog as DATA in the pack) · **Validation** (missing-info rule table,
> masterdata lookup with `_join_status`, golden) · **Governance** (AMS approval before every Jira write, handoff allowlist) ·
> **Orchestration** (ticket trigger, schedule, handoff to use-case workflows).

## Files (all new, only my slice)
| File | What |
|---|---|
| `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` | finished pack (promoted from the draft; draft + generator untouched) |
| `services/tests/fixtures/workflow_golden/wf_ams_w1_0{1..4}.jsonl` + `…_broken.jsonl` | golden 5 / 3 / 1 / 2 cases + 1 broken case each, `synthetic: true` |
| `services/tests/test_s1_w1_pack.py` (235) | lint, structure = draft, masterdata no-PII, author params on the real binder+interpreter, golden offline |
| `services/tests/test_s1_w1_seed.py` (140) | PG: seed CLI install both tenants, idempotent, publish refused → bind → published |
| `services/tests/test_s1_w1_fakes.py` (217) | pack-driven fake ingress for the B-golden runner (no tests) |

## What was filled (only `TODO_AUTHOR` + author values; structure test pins ids/order/skill_refs = draft)
- `requested_by` = KhoiPD@fpt.com; `worker.owner_sub` = `khoipd` (R-18 pilot, **OQ-W1-1**); every `approver_role` = `platform.admin` (**OQ-W1-2**: realm has no `ams.*` role; spec names `ams.lead`).
- `data_purpose` / `data_classes`, intent 8–10 vi examples + 4 negatives per workflow (from Use case keywords + sibling workflows), `golden` paths, triggers.
- **WF-W1-01**: input `ticket` (object = one `jira_search` item, what `ticket_poll` hands in) + `use_case_catalog` (json default: 8 pilot use cases → workflow id, projects, keywords, required info — Use case sheet). Ticket trigger `jira-confluence.jira_search`, `project in (FADS, TADS, VADS, LADS, ADS247) AND statusCategory = "To Do"`, 180 s. Extraction `fields` (10, from "Thông tin đầu vào cần có"); `checks` (10 missing-info rules per use case, rule_check_summary predicate form); comment / title / handoff params; guards: ask-back only when `blocked > 0`, handoff only when `blocked == 0` (degrade reason). `allowed_targets` = `wf_ams_inc_01_1, wf_ams_inc_05_1, wf_ams_inc_16_1, wf_ams_inc_16_2` (W3), `wf_ams_sr_06_1, wf_ams_sr_07_1, wf_ams_sr_08_1` (W7), `wf_ams_sr_09_1` (W6). INC-13.1 excluded (starts from the monitor mail, not a ticket — template). `handoff_inputs = {issue_key: ${ticket.key}}`.
- **WF-W1-02**: inputs `issue_key, project_key (enum 5 projects), issue_type, pl, labels, transition_name` + `pl_masterdata` (27 rows, project→tenant) + `assignee_masterdata` (28 rows, **role/group column only**, test-pinned). Lookups on `[project_key, pl]`.
- **WF-W1-03**: schedule `0 8-17 * * 1-6` Asia/Ho_Chi_Minh (**autonomous**, template has no time); JQL `duedate <= "4h"` (spec example `due < now+4h`).
- **WF-W1-04**: input `issue_key`; draft instruction; comment = approved draft.

## Contracts / shapes
- Handoff W1-01 → use-case workflow: `inputs = {"issue_key": string}`. **Every target must declare `issue_key` (string, required)** in `definition.inputs` (W3/W6/W7 authors) — else `HandoffInputInvalid`.
- Use-case → W1-02: `{issue_key, project_key, issue_type, pl, labels[], transition_name}`; → W1-04: `{issue_key}`.
- Golden: `workflow_id = wf_ams_w1_0N.long_chau`, users `finance.lead` / `admin.platform` (realm-export demo users), mock `jira-confluence` default modes only.

## Gates
| Gate | Result |
|---|---|
| `pack_lint.py <pack> --json` | **9 findings, all platform/A-owned**: 8 × `handoff` (G-4) + 1 × `rai` (L3 effective needs A's checklist). 0 author findings (test pins exactly this set). |
| install via `scripts/seed_worker_pack.py` on :5434 | ✅ both tenants, 4 workflows each `tested`, 21 skill_refs, idempotent re-run |
| publish refused → bound → published | ✅ `PublishRefused(reason=mcp_credential)`; after owner credential + `bind_credential_for_server` → `published`; other tenant stays `tested` (needed `credential_headers` set on the server row — G-5) |
| golden offline (B-golden runner + scorer, fake) | ✅ W1-02/03/04 exit 0, strict 1.0, 0 unapproved writes; **W1-01 exit 1, pinned**: only the 2 hand-off cases fail, on `outputs.s07_action.target_workflow` (G-3); all ask-back cases pass |
| broken case per workflow | ✅ all 4 exit 1, strict 0.0; rogue write-before-approval fails the gate |

Tests (PG :5434, mutex, `-n 0`): `test_s1_w1_pack.py` + `test_s1_w1_seed.py` → **`25 passed in 13.02s`**. Neighbours (workforce_seed_pack, seed CLI, pack_lint, pack_from_template, s1 library, library defs, pack schema, golden score) → **`1 failed, 265 passed`**: `test_dwf_pack_from_template.py::test_drafts_are_not_discovered_by_the_loader` — red **because the promoted pack keeps the draft's stem (as the brief requires)**; it will be red for W3/W6/W7 too (integration request 1). ruff clean; `secret-scan.sh` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

Red-on-revert (reverted, ran, restored → 22 passed): pack = draft → `10 failed, 9 errors`; drop the handoff guard → `1 failed`; lookup keys `pl` only → `1 failed`.

## Platform / generator gaps (report, not hand-edited)
- **G-1 (P1, platform/loader)** A v2 usage cannot feed a `source: skill` input (`facts`, `rows`, `reference`, `document`, `context`): `WorkerPackSkillUsageStep` has no `inputs`, `apply_params` only substitutes `${x}` in op params, the interpreter namespace = step inputs ⇒ every non-MCP library step of W1 (extract, rule check, lookup, derive, draft) fails at run with "unresolved input_ref". Only MCP/handoff steps resolve `${…}` from run vars. Fake binds explicitly (`BINDINGS`). Needs a usage `inputs` map (schema + loader + resolve_step).
- **G-2 (P1, platform)** `${a.list.0.x}` does not resolve (`workflow_resolve._lookup` has no index) and guards with `.0.` do not parse ⇒ attachment read (W1-01#1.2) and per-ticket reminder (W1-03#2) are guarded `False` with a degrade reason. Needs a fan-out (map) step in the generator for list results.
- **G-3 (P1, generator)** W1-01 has no deterministic step "use case → workflow id" between detect and handoff (spec: detect + fixed masterdata mapping). Extraction is quote-grounded so it yields a code, never a workflow id ⇒ the allowlist refuses (fail-loud, no wrong route). Add a `table_lookup` on `use_case_catalog` (data already in the pack).
- **G-4 (P1, lint + runtime)** `check_handoffs` allows only the pack's own workflows ⇒ cross-worker targets (the design) are findings. At run, `allowed_target` returns the canonical id when it is in the list, but a cross-pack HO-shared target exists only as `<id>.<tenant>` (instance_view re-points own-pack ids only) ⇒ `load_target` would not find it. Proposal: lint accepts ids of any pack in `workforce_seed/packs` (or a declared cross-pack allowlist), runtime prefers the tenant instance when it exists.
- **G-5 (P1, contract)** `credential_headers`: pack schema = array of names, seed writer = object `{"Header": "secret"}` — lint passes only the array, the seed refuses it. Pack omits it; test sets the server row.
- **G-6 (P1, schema/R-14)** A ticket trigger query cannot vary by tenant in an `ho_shared` pack ⇒ both instances poll all 5 projects (cross-tenant ticket data in the wrong tenant's runs). **Do not bind `trigger:ticket0` on CI until per-tenant query (e.g. `query_by_tenant`) exists**; same for W1-03's JQL. Related OQ-gen-1.
- **G-gen-1 (generator)** W1-03#2 "comment + FPTChat" maps to `jira_add_comment` only (no `notify_send` part); W1-02#6 orders `list_project_fields` after `update_issue` (field discovery must precede the update); W1-01#6 "chuẩn hoá tiêu đề" (narrative) has no draft step before `update_issue`; use-case workflows end on `rule_table_decision`, not a handoff to WF-W1-02/04 (R-12 return path missing).

## Autonomous decisions
- Due-date rule is "AMS bổ sung" in the template: `column_derive` = pass-through `due_date_proposed = col['duedate']`, `{}` formats — no invented SLA; update writes labels only (assignee needs a username, masterdata has roles only; PL/Epic custom-field ids unknown).
- `transition_name` is a required run input (template names no transition).
- Approvals `platform.admin`, owner `khoipd`, schedule cron, JQL `"4h"` — all B-changeable data.

## Open questions
- **OQ-W1-1** CI Keycloak subject of B for `owner_sub` (runtime treats it as username).
- **OQ-W1-2** add realm roles `ams.lead` (approver) per spec, then replace `platform.admin`.
- **OQ-W1-3** Due-date rule by Priority, Epic values per project (template has only Confluence links), Jira transition name to "team dự án" — AMS to provide.
- **OQ-W1-4** RAI checklist (A) or B waiver ADR for W1 (effective L3).

## Integration requests
1. `test_dwf_pack_from_template.py::test_drafts_are_not_discovered_by_the_loader`: skip stems that were promoted to `packs/<stem>.json` (or assert the draft PATH is never discovered).
2. Mock `jira-confluence` fixture modes for golden variety (e.g. no attachment, overdue list, empty search) — mcp-enabler owner.

## New debt (orchestrator to ledger)
G-1…G-6 and G-gen-1 above (P1); **P3** W1-01 ask-back comment embeds `verdict.by_check` (all counts) — needs a reasons list output from `rule_check_summary` or a draft step.

## Versions
No new dependency; Context7 not used (no new library API) — `unverified` vs latest.
