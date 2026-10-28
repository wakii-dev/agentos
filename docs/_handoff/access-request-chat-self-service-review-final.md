# access-request-chat-self-service — FINAL architecture + senior review (Pass 3) — 2026-10-28

> Scope: ALL uncommitted work on `feat/access-request-chat-self-service` vs its fork point
> `git merge-base HEAD origin/ci` = `86ca2793` (= HEAD): 116 tracked files (+7813/−990) + 46 new files.
> Read: `.kiro/steering/rules.md` (§0 §3 §4 §5 §6 §8 §13), spec `docs/specs/access-request-chat-self-service.html`
> (R-1…R-20, Design, T-1…T-22, Changelog, Reviewer Log Pass 1–2), ADR-0099, review Pass 1/2 reports, stage handoffs.
> Judgement formed from the code (every module below was read), not from the summaries.
> Context7 not available in this session ⇒ tech freshness `unverified`; the branch adds **no dependency**
> (no change to `requirements*.txt` / `package.json`).

## VERDICT: CHƯA SẴN SÀNG commit — 0 P0 · 1 P1 code FIXED here · 1 P1 doc open (ADR-0099 text) · 3 P2 · 6 P3

No P0/P1 remains in **code** after this pass. Two things stand between this tree and a commit:

1. **ADR-0099 states something the code does not do** (P1-doc, below) — fix the text before B signs.
2. **My P1 fix is FE (`ui-v2`)** — the owner must `./scripts/deploy-fast.sh ui-v2` and re-test the
   "AMS amends → re-check fails → card re-opened" case on kind before committing (CLAUDE.md: commit only
   after the owner confirmed).

Then sync the spec drift (§F) in the same commit (§1 step 10). Regression: **0 net-new failures** (§D).

## Findings

| Sev | file:line | Finding | Action |
|---|---|---|---|
| **P1 ✅ fixed** | `services/ui-v2/src/components/approvals/ApprovalDecisionDialog.tsx:170` ↔ `services/runtime/workflow.py:1203` / `services/runtime/approval_amendments.py:356` | **Boundary §8.5 / silent-wrong at the FE.** When an amended value makes the approval guard cleanly false, both engines re-open the card (new approval) with the reason in `payload.amendment_problem` (R-10: "không đạt ⇒ không duyệt, **AMS thấy lý do**"). No FE code read that key (`grep -rn amendment_problem services/ui-v2/src` → 0 hits before the patch): the AMS got a seemingly identical second card with no explanation. Server-side tests (`test_s3_w6_golden.py:370`, `test_approval_amendments.py:420,557`) only proved the producer. | **Patched**: `lib/approvalAmendments.ts` — contract item A5 + `AMENDMENT_PROBLEM_KEY` + `amendmentProblemOf()` (the one FE contract module); dialog renders it (`role="alert"`, `bg-status-warn-bg text-status-warn`) only while pending. Tests: 2 vitest in `ApprovalDecisionDialog.test.tsx` (**red when removed — proved**: neutralising the block ⇒ 1 failed), 1 cross-language pytest pin `test_approval_amendments.py::test_the_reopened_card_reason_key_is_the_one_the_portal_dialog_reads` (TS constant == `am.PROBLEM_KEY`). Guide step added (VN `user-guide.html#approvals-amend`, EN `agentops-user-guide.html#s5-approvals-amend`). Needs `deploy-fast.sh ui-v2`. |
| **P1 (doc, open)** | `docs/roadmap/decisions/0099-access-request-reads-with-owner-credential.md` §Decision bullet 2 ↔ `packs/ams-w6-access-config-admin.json` `mcp_servers[doc-library]` (`token_strategy: skill_owner_secret`, `allow_tools` incl. `grant_user_access`; step `s04d_grant_user_access`) | The ADR says **every** write — listing `grant_user_access` — keeps `approver_pat`. In the pack the Tailieu write runs on the **owner connection** (pre-existing: spec cha R-4 "Tailieu giữ doc-library"; unchanged on this branch, `git show HEAD:` same). Jira/Confluence writes are `approver_pat` ✓ (`jira-admin`, `confluence-admin`); the two owner-credential servers `jira`/`confluence` carry read tools only ✓. B would sign a false statement about a governance invariant. | Orchestrator: correct the bullet — "các bước ghi Jira/Confluence (`jira_add_user_to_group`, `jira_add_user_to_project_role`, `confluence_add_user_to_group`) giữ `approver_pat`; ghi Tailieu (`doc-library.grant_user_access`, chưa lên aegis) giữ kết nối chủ quy trình như spec cha R-4, vẫn chỉ chạy sau phiếu L3" — and list it under residual risk. Not patched (B-owned governance doc). |
| P2 | `services/runtime/ai/kb_run_message.py:116-118` → `surface_cowork.guard_answer` (`surface=SURFACE_COWORK`, `surface_cowork.py:151`) | Portal run messages (R-12; an end-user `kb_chat` surface) are output-guarded under the **Cowork** surface policy, not `kb_chat`'s — guard policy is data per surface × tenant (§4.5). `guard_form_values` got a `surface=` parameter for exactly this; `guard_answer` did not. Fail-closed still holds. | Ledger: `guard_answer(…, surface=)`, `kb_run_message` passes `kb_chat`; test in `test_kb_chat_run_followup.py`. |
| P2 | `services/runtime/approval_amendments.py:252-265` `recheck_problem` | The re-opened card reason quotes the raw guard. SR-10.1's `s03_approval.guard` is ONE top-level `or` ⇒ `conjuncts()` yields the whole ~400-char expression with step ids (`«(((jira_group or jira_project) and s02a_jira_get_user_access.name …»`) for a non-tech AMS — §3.5 friendly-first. | Ledger: the approval declares a human reason as DATA (same shape as `degrade_when_skipped.reason`), expression as fallback. |
| P2 | `services/runtime/workforce_seed/pack_checks.py:263` `_TEMPLATE_KEYS` | `check_result_refs` closes its class for MCP producers read by guard / degrade / `params` / `inputs` / `for_each` / `payload`, but (a) not `editable_inputs[].suggested` — a mistyped `${step.key}` ⇒ `suggested_values` gives `[]` silently ⇒ no suggestions and no "ngoài danh sách đề xuất" flag (a non-`${ref}` `suggested` is ignored, `approval_amendments.py:80-88`); (b) non-MCP producers (library table usages: `s02c_role_id.matched`, `s02d_role_ids.kept`) are not judged. | Ledger: scan `editable_inputs` (+ refuse a non-ref `suggested` at install); judge library-table usages by their declared outputs. |
| P3 | `services/api/_kb_chat_follow.py:54-77` ↔ `services/runtime/ai/kb_run_message.py:125-146` | Race: the run ends between the follow's `get_run` (non-terminal) and its `run_follow` write, while the run-end hook already ran and found no conversation row ⇒ `run_result` never written; the FE poll stops after 30 min. Millisecond window. | Ledger: after writing `run_follow`, re-read the run; terminal ⇒ `post_result`. |
| P3 | `services/runtime/intent/config.py:216`; `intent/slot_derive.py:323-326` | `all_derive_hosts` swallows store errors with no log/metric (safe direction: masks more). An unset `intent.derive_hosts.<name>` makes derive a silent no-op (`_one_slot` returns before counting) — misconfig visible only in the admin panel. | Ledger: log + `count_error`; `INTENT_SLOT_FILL{outcome="no_hosts"}`. |
| P3 | `services/runtime/session_vault.py:355` `runtime_vault` | Builds a new `SessionVault()` (key load) per options/derive call inside the API, where `routes_sessions._get_vault()` caches one. Same class, same construction as `activities/mcp_call` — not a second vault door. | Next touch: reuse the cached instance in API context. |
| P3 | `services/tests/test_pack_workflow_version_bump.py:62` | Asserts `!=`, not `>` (a LOWERED version passes; R-16 says greater); skipped without `origin/ci` (shallow CI clone) ⇒ local-only guard. | Ledger. |
| P3 | `skill_types/__init__.py:371,437,521,543`; `worker.py:347-354`; `migrations/__init__.py:434-437` | Blank-line deletions / comment reflow outside the change, to stay at the size ceiling (623/623, 500/500, 500/500) — §13.2 "không format lại ngoài vùng". | Accept; split these files on next touch. |
| P3 | `services/api/_approval_options.py:125-131` | Server-side search is injected through `load_options(call=…)` — the test seam used in production; `load_options` says "no arguments". | Next touch: `load_options(arguments=…)`. |

## A. Architecture integrity (§0 / §3 / §13.1)

**Per-case hunt (BLOCK class) — clean.** `git diff` of `services/runtime services/api services/notifications services/ui-v2/src` (packs, tests excluded) + every new non-test module, grepped for `sr_10|SR-10|TADS|bo-fptshop|bo-longchau|ketoan|jira-administrators|jira-software-users|"s0[0-9]|wf_ams|tailieu|reqs.frt|frt.vn|31184|DatNM|finance.(operator|approver)|jira_|confluence_`: 3 hits, all **docstring examples** (`mcp_options.py` "`jira_list_groups` → `{groups:[…]}`", `approval_amendments.py:13` example declaration, `mcp_keep_items.py:4` rationale). No special-case `if`, no use-case-named production file (`git status` names: only packs/fixtures/tests/docs carry Jira/Confluence/aegis). Group exclusions (`jira-administrators`), role exclusions, hosts, editable inputs, suggestions, keep-items allow-lists, `on_failure`, read/write credentials are all **pack DATA / tenant config**.

**Module → harness component** (all inside the 7; nothing bespoke):

| Module (new/changed) | Component(s) |
|---|---|
| `ai/chat_card_form.py` (split of `chat_cards`, re-exported), `chat_cards.auto_filled_suffix` | Context (form = plan.missing) + Validation (`value_problems`) |
| `api/_intent_chat.py`, `api/routes_kb_chat.py` (`ChatBody.form`), `routes_chat_gateway.py` (`of_turn`), `ai/surface_cowork.py` (`prior_turn_text`, `guard_form_values(surface=)`) | Orchestration + Security (guard on form values) |
| `api/routes_kb_chat_intent.py` (follow, recheck, R-15 hint), `api/_kb_chat_follow.py`, `ai/chat_run_followup.py`, `ai/kb_run_message.py`, `worker.py` run-end hook | Orchestration + AgentOps (`agentos_chat_run_message_total`) + Security (output guard) |
| `runtime/approval_amendments.py`, `migrations/approval_amendments.py` (append-only trigger, RLS), `api/_approval_options.py`, `routes_approvals.py`, `workflow.py._settle_amendments` (`approval-amendments-v1`), `executor_governance.py` | Governance (HITL, SoD, trail) + Validation (contract + re-check before writes) |
| `intent/slot_derive.py`, `slot_values.py` (`url`), `slots.py` (`handoff_only`, `x-agentos-pattern-reason`), `slot_options.workflow_worker`, `gateway.py` | Context (grounded in the link / system of record) + Validation |
| `intent/config.py` (`derive_hosts`), `intent_admin_settings.py`, `routes_admin_intent_settings.py`, `tenant_config_store.list_prefixed` | Governance (config as audited data) |
| `tools/mcp_options.call_read`, `tools/mcp_keep_items.py` + `mcp_client_hub.keep_at_hub` + `ai/mcp_step` `keep_items` + `operation_kinds.schema.json`, `mcp_gate.MCP_RESULT_ENVELOPE`, `session_vault.runtime_vault` | Tool + Security (minimisation at the one door) |
| `ai/redactor.py`, `redactor_entities.py`, `redactor_ner.py` (link rules) | Security |
| `activities/notify_send.py` (`on_failure`), `skill_types` notify/approval config, `notifications/service.py` (doc) | Tool + AgentOps (row/audit/metric) |
| `step_for_each.py` (`gather`, skipped source, frame envelope), `activities/step_row.py` (`for-each-parent-row-v1`), `operations/derive_column.py` (untyped empty) | Orchestration |
| `workforce_seed/pack_checks.py` (`check_input_flags`, `check_derive_declarations`, `check_result_refs`), `loader.py` (TD-2219), `specs/guard_algebra.referenced_names` | Validation (fail-loud at install) + Orchestration |
| `scripts/_pack_from_template_*` (`handoff_only`, `handoff_carried`, `editable_inputs`, `after`, `authored_reads`), `contracts/**` (`gather`) | authoring pipeline / contract (regenerated: `scripts/contracts/gen.sh` output identical to the tree, `__pycache__` aside) |
| ui-v2 `IntentFormCard*`, `IntentRunCards`, `IntentConnectionGuide`, `runResultPoll`, `useKbChat`, `Approval*` | Context + Governance surfaces (HITL), typed client `kbApi` / `approvalAmendments` |

**Canonical paths:**
- ONE op→skill — untouched (`_skill_factory.py`, `team_compose.py`, `intake_builder.py`, `spec_generator.py` not in the diff). ✅
- ONE MCP door — `mcp_options.call_read` is a **correct wrapper**, not a second door: it applies the tenant policy (`source_tool_problem`: read + no-approval level), supplies the runtime vault + worker, then calls `mcp_client_hub.call_tool` (`mcp_options.py:150-170`). Both pre-run readers use it (`slot_derive.call_read_tool:203-214`, `slot_options._load` via `load_options`, `_approval_options._tool_choices`). Only wart: the search argument rides the `call=` seam (P3). ✅
- ONE form builder — `chat_card_form.form_from_definition` (re-exported by `chat_cards`); Portal `_intent_chat._missing_inputs` and Cowork `surface_cowork.run_turn` both call `missing_form`; `_approval_options.editable_fields` reuses `_build_field` (private import, same shape). ✅
- ONE value check — `chat_card_form.value_problems` (Portal form, Cowork form, `approval_amendments.amendment_problems`); `slot_derive._checked` reuses `slots._pattern_ok`. ✅
- ONE vault accessor — `runtime_vault()` is `SessionVault()` (same class/constructor as `activities/mcp_call`, `dispatch.start_run`); per-call construction P3. ✅
- ONE redactor — `Redactor` + `RedactionPolicy.link_hosts`; no parallel masker. ✅
- ONE notification path — `notify_send` (FPT Chat); the chat result is a transcript row through `kb_answer_store.insert_message`, not a notification. ✅
- Approval amendments inside the governance path — `decide` → `_decidable` (tenant, O-4 assigned approver, not initiator) → `take_amendments` → `decide_approval`; both engines re-run dependents + re-check the guard before any write; SoD intact. ✅

## B. Silent-wrong hunt

Session-found 4 (Temporal for_each parent row — T-18; stale catalog contract `found` — T-20 + TD-2221; picker typed value dropped — T-22; api egress — TD-2220): re-checked closed in code/ledger.

New class closures verified:
- `check_result_refs` — closes "a step reads `<mcp step>.<key>` the result never has" for guard, degrade `unless`/`when`/`reason`, `params`, `inputs`, `for_each`, approval `payload` (test_pack_result_refs: 5 parametrised reds + envelope pinned to `mcp_call._result`). Gaps → P2 (`editable_inputs.suggested`, non-MCP producers), contracts without `properties` (documented: not judged).
- `check_derive_declarations` — malformed derive, undeclared tool, write / approval-level tool ⇒ pack refused. Closed.
- `test_pack_workflow_version_bump` — "definition changed, version kept" closed on the branch; `!=` vs `>` and CI skip → P3.

Found this pass: **P1** re-opened card reason dropped at the FE (fixed); P3 follow/hook race; P3 silent no-op when derive hosts unset / store error. Checked and NOT silent: form values with problems are re-asked, not dropped (`_intent_chat._route` `asks`, Cowork `run_turn`); unknown form keys dropped by `compile_plan`, `initiator` stamped after params (`dispatch.start_run:275`); `for_each` over a SKIPPED producer = `count 0` only for `{"skipped": True}`, a missing ref still fails loud; `_settle_amendments` always has `_def_steps` (`workflow.py:1970`, set before either branch); loader `_newer_current` reports `kept: newer version …` in the seed result (R-14 "dừng có báo").

## C. Governance / security

- **Writes with the approver's own PAT** — `jira-admin`, `confluence-admin` = `approver_pat` ✅; `jira-write.jira_add_comment` = `runner_pat` (request ticket only; unchanged); **`doc-library.grant_user_access` = `skill_owner_secret`** (pre-existing; contradicts ADR text → P1-doc).
- **Reads with the owner credential (ADR-0099)** — `jira`, `confluence` = `skill_owner_secret`, allow_tools = read tools only (`jira_get_issue, jira_get_project_role, jira_get_user_access, jira_list_groups, jira_list_project_roles`; `confluence_get_page, confluence_get_user_groups, confluence_list_groups, confluence_list_spaces`) ✅ — no write tool can run on an owner read server.
- **Amendments** — only declared, non-`handoff_only` inputs (`editable_inputs` ∩ `input_specs`); ≤ 32 values, ≤ 512 chars; `value_problems` (pattern / enum / max_length) ⇒ 422 `fields` before anything is recorded; `rejected` + amendments ⇒ 422; re-delivery ignores them; trail append-only (trigger) + `approval.amended` audit with `outside_choices`/`choices_unavailable`; engines re-run dependents and re-check the guard under `approval-amendments-v1` before any write ✅.
- **Options endpoint** — `require_permission("approvals.decide")` + `_decidable` (tenant, assigned approver, not initiator), read tools only via `call_read`, `limit ≤ 100`, query ≤ 100 chars ✅.
- **Recheck** — own run only (`tenant_id` + `initiator == principal.username`), terminal only, request re-proved by `plan_hash` (409 otherwise), `runs.trigger` in `_prepare_confirm`, workflow assignment in `start_run._assert_assigned` ✅.
- **Guard fail-closed on new surfaces** — Portal form submit: `guard_form_values(surface="kb_chat")` blocks on error ✅; run messages: `guard_answer` fail-closed ✅ but on the Cowork surface policy (P2).
- **Redaction before LLM** — gateway `_guard_and_redact` redacts before slot model fill; `link_hosts` keeps only digit ids (CCCD/TAXID/PHONE) wholly inside declared-host links; names never cover a link; e-mail in links still masked ✅ (`test_redactor_links.py`).
- **Person names dropped at the hub before persistence** — `keep_at_hub` runs right after the output contract check, before file ingest, ledger, audit, step output (`mcp_client_hub.py:453`); `where` is an allow-list (unknown actor type dropped); failure = schema error, never the raw answer ✅. (Post-grant read-back `s04e` keeps full actors — library rule from spec cha R-21, unchanged.)
- **SSRF** — no link is fetched; derive only binds placeholders into declared no-approval read tools; userinfo / `\` links never count as a declared host (both parsers); FE `Linkify` http(s) only, `noopener noreferrer` ✅.
- **Secrets** — `git add -A && bash scripts/secret-scan.sh --staged; git reset -q` (twice, before and after the patch): **BLOCK=0 WARN=0 INFO=26 — CLEAN** (INFO = synthetic PII fixtures in `test_redactor_links.py`).

## D. Regression for other workflows (W1–W7, Cowork, KB chat)

147 existing test files (W1–W7 pack + golden, Cowork routes/store/definition/gateway, KB chat intent/disconnect/golden/kinds/guard-surfaces, redactor ×5, MCP ×26, approvals/governance ×13, pack lint/schema/seed/sync, workflow golden runner, handoff, for_each, notify, H-packs), `-n 0`, PG `tmp/test-env.sh`, run on a **clean worktree of `86ca2793`** (`git worktree add --detach tmp/wt-base`, removed after) and on the working tree:

| Tree | Result |
|---|---|
| base `86ca2793` | 32 failed · 2945 passed · 20 skipped (21:49) |
| working tree | 32 failed · 3041 passed · 20 skipped (21:58) |
| **net-new** | **0** (`comm` of failing node ids: identical sets; the reasons of the reds in touched areas compared line by line — `test_run_status_contract`, `test_guard_surfaces[intent]`, `test_intent_router_golden`, `test_dwf_wire_tool_hints`, `test_s1c_route_tenancy`, `test_s1c_fix_approval` — same assertion on both) |

Pre-existing reds (both trees): `test_s1c_data_pilot` ×11, `test_skill_types_registry` ×3 (TD-2241); `test_s1c_route_handoff` ×5, `test_dwf_s1b_gen` ×2, `test_dwf_pack_from_template` ×1 (TD-2199); `test_s1c_fix_approval::test_w1_02` ×1; **not ledgered yet**: `test_s1c_route_tenancy` ×5 (DID NOT RAISE / StopIteration), `test_dwf_wire_tool_hints` ×1 (long_chau library), `test_guard_surfaces::test_input_only_surfaces_make_no_model_call[intent]` (`intent.slot_model` calls LLMService without `check_output`), `test_intent_router_golden::test_the_factory_scenario_is_the_packs_text`, `test_run_status_contract::…published_chat_card_schema…`.

New test files of the branch (11 files) on the working tree: **206 passed**. FE: `npx vitest run` **176 files / 1560 tests passed**; `npm run check:fe` (eslint + tokens + tsc + e2e tsc) **exit 0**. `ruff check` on every changed/new `.py`: clean.

Specific risks reviewed: `handoff_only` + 41 version bumps (version-only overlay diffs; guarded by the bump test); widened `request_reason` (W1 maps `"Theo ticket ${ticket.key}: ${s01a_jira_get_issue.summary}"`, handoff_only on W2–W7, required on SR-10.1) — W1 handoff tests unchanged-red only; Cowork form "only missing" (OQ-10, B-approved; `test_surface_cowork_definition` updated); redactor link rule (redactor suites green); pattern extraction side effect — `username` now `KIND_PATTERN` (`^[A-Za-z0-9._-]{1,64}$`) ⇒ a single-token turn ("31184", or "ok") can fill it — confirm card shows it (HITL), no other pack gains a pattern input; URL spans claimed first in `slot_values.extract` — no published non-`handoff_only` pattern input relies on a token inside a link (checked across all finished packs); loader TD-2219 (`semver.parse` never raises; newer current kept + reported); notify `on_failure` default `fail` unchanged; gateway `link_hosts` only for tenants with derive hosts set.

## E. Code health (§6)

`git add -A && bash scripts/lint-guardrails.sh --staged; git reset -q`: **PASSED WITH WARNINGS (12)** — File Size PASS, config/CORS/SQLite/path/D-1/D-2/db_pool/legacy names PASS; the 12 `except Exception` warnings are pre-existing lines of touched files. New broad excepts: `intent/config.py:216` (silent → P3), `tenant_config_store.list_prefixed` (debug log, falls back to DB), `_kb_chat_follow.py:107,116`, `kb_run_message.py:154` (logged + counted). At ceiling: `worker.py` 500/500, `redactor.py` 500, `migrations/__init__.py` 500, `routes_chat_gateway.py` 400/400, `skill_types/__init__.py` 623/623 (baseline), `workflow.py` 2149 ≤ 2218; near: `mcp_call.py` 499, `surface_cowork.py` 499, `mcp_client_hub.py` 497, `gateway.py` 495 — none exceeds. No `os.getenv` outside config modules. New external calls all go through the hub (`MCP_CALL_*` metrics); new counters: `agentos_chat_run_message_total`, `agentos_notify_send_total{outcome="reported"}`, `INTENT_SLOT_FILL{source="link"}`, `agentos_intent_errors_total{stage="config"}`. DRY: `_read_source_problem` shared by option sources + derive; `derive_host_entries` shared by reader + admin writer.

## F. §13.4 drift

Untraceable code: none (every changed file traces to an R/T or a Changelog decision by intent). Format-only edits made to fit budgets → P3 above. Not in any §Tasks file list although changed: `operations/derive_column.py`, `specs/guard_algebra.py`, `tenant_config_store.py`, `step_for_each.py` gather/skipped/envelope (T-8), `scripts/_pack_from_template_{build,parts,rows}.py`, `contracts/**`, `notifications/service.py`, `tools/mcp_mock/{answers,contract}.py`, `routes_chat_gateway.py`, `ui.tsx`/`TypedRunField.tsx`.

Spec text vs code (to fix in the spec, same commit):
1. **R-2** acceptance still "dán link TADS ⇒ đúng 1 ô (`username`); không dán link ⇒ 2 ô" — with R-20 `request_reason` required it is 2 / 3 (Changelog says "R-2 cập nhật theo"; the row was not).
2. **R-20** row still "form có đúng 2 ô bắt buộc + ô tham chiếu tuỳ chọn" and "mã Jira (`ABC-123`) hoặc URL thành link" — Changelog (T-21) + FE + guides: reference only on the full form, bare keys stay text.
3. **R-6** row: "space suy ra từ link được kiểm … `confluence_list_spaces` … Space không có ⇒ hỏi lại" — superseded by G3 (checked in-run, `s02g_confluence_list_spaces`).
4. **R-13** row: "Người xin, người được cấp và người duyệt nhận tin … 1 lần notify với đúng người nhận" — narrowed to the requester (Changelog, TD-2228).
5. **R-17** row + §Design R-17 + **OQ-4** decision/proposal ("PAT của từng người", `runner_pat`) — superseded by option A / ADR-0099.
6. **OQ table**: OQ-11 / OQ-13 Decision & Date "— —" though the Changelog records B approving OQ-1…OQ-13; OQ-12 closed inside its Question cell with blank Decision/Date; heading "Đề xuất cho Open Questions (chờ B duyệt)" though approved.
7. **§Design "Autonomous Decisions" = "Chưa có"** — T-17, T-19 `on_failure`, the 41 version bumps, `handoff_carried`, `for_each` gather/skipped/envelope, `derive_column` untyped-empty live only in Changelog/docstrings.
8. **§Tasks**: T-10 ⬜ (tracker/TECHDEBT/test guide are being updated now — mark with evidence), T-12 ⬜ (this pass), T-11 post-merge.
9. Changelog order: the "Gợi ý chỉ lấy từ tool aegis MCP" entry sits below "Bản nháp đầu".
10. T-21 hand-edited the generated W6 draft (TD-2232) — against spec cha R-4 "không sửa tay pack sinh ra"; ledgered, re-run the generator with the workbook.

## G. Boundaries (§8.5) — both sides read

| Boundary | Server | FE | Result |
|---|---|---|---|
| form card + fixture | `chat_card_form.form_from_definition` → `validate_card` `{card, form_id, turn_id, plan_hash, title, submit_label, fields[{name,type,label,required,value,source,note?,min?,max?,max_length?,values?}], advanced}` | `kbCardTypes.KbFormCard`/`KbFormField`; `lib/__fixtures__/kb-form-card.json` read by `test_chat_cards_schema.py:774-780` AND `IntentFormCard.test.tsx`, `IntentCards.test.tsx`, `KbChatIntent.test.tsx` | ✅ |
| form submit | `KbFormBody{of_turn ≤ MAX_ID_CHARS, form_id ≤128 → parse_intent_label, values ≤ MAX_FORM_VALUES}` (extra=forbid) | `KbChatForm{of_turn, form_id, values}` via `KbChatRequest.form` | ✅ |
| confirm follow SSE | `follow_stream`: `card` (run_status, `degraded_reason` nulled), `done` (`done_payload`: reply, verdict, tier, intent, turn_id, conversation_id, message_id, cards), `error {error, message_vi}` | `useKbChat.follow` handles `card` (run_status only) / `done` (`KbDone`) / `error` (`message_vi`); pre-stream problem+json ⇒ `ApiError` | ✅ |
| recheck | `KbRecheckBody{chip_id, conversation_id}` + `Idempotency-Key`; 422/404/409 before the stream | `kbApi.recheck` + `recheckIdempotencyKey(chip_id)` | ✅ |
| transcript `next_step` | `kb_run_message.envelope` `{run_id, kind, phase, cards}`; `kb_conversation_page._MESSAGE_COLUMNS` includes `m.next_step` | `KbMessage.next_step?: KbRunNextStep`; `runResultPoll.pendingRunIds` (guards `run_id`) | ✅ |
| approvals list | `with_editable_inputs`: pending rows get `editable_inputs[{_build_field…, has_options, suggested?}]` | `editableInputsOf` (defensive, row or payload) | ✅ |
| options | `GET /approvals/{id}/options/{input}?q&limit` → `{items[{value,label}], has_more, reason}` | `approvalAmendmentsApi.options` → `ApprovalOptionsPage` | ✅ |
| decide + 422 | `ApprovalDecision.amendments: dict[str,str] ≤ 32`; `refused()` → problem `extensions.fields` (top level) | `ApprovalDecisionBody.amendments`; `amendmentFieldErrors` reads `body.fields ?? body.detail.fields` | ✅ |
| T-22 typed values | server accepts off-list on its own contract, flags `outside_choices` / `choices_unavailable` | "Dùng giá trị đã gõ" row; un-picked text blocks approve (`unpickedTermError`) | ✅ |
| **re-opened card reason** | `payload.amendment_problem` (`PROBLEM_KEY`) | **not read** before this pass | ❌ → ✅ patched (P1 above) |

## Patched in this pass (all scoped to the one P1)

- `services/ui-v2/src/lib/approvalAmendments.ts` — A5 contract note, `AMENDMENT_PROBLEM_KEY`, `amendmentProblemOf()`.
- `services/ui-v2/src/components/approvals/ApprovalDecisionDialog.tsx` — renders the reason (pending only).
- `services/ui-v2/src/components/approvals/ApprovalDecisionDialog.test.tsx` — 2 cases (shown when re-opened; hidden when settled).
- `services/tests/test_approval_amendments.py` — cross-language key pin (appended test).
- `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` — one step each ("phiếu được mở lại kèm lý do").
- No pack data / overlay / migration / backend runtime change; no commit, no deploy, no cluster access.

## Ledger candidates (not written to TECHDEBT.md)

P2: `guard_answer` surface for Portal run messages · human-readable re-check reason (data) · `check_result_refs` gaps (`editable_inputs.suggested`, non-MCP producers).
P3: follow/hook race · derive hosts unset / store error silent · `runtime_vault` per-call construction · version-bump test `>` + CI skip · format-only edits at size ceilings (`skill_types`, `worker.py`, `migrations/__init__`) · `load_options(call=…)` search seam.
Pre-existing reds not yet ledgered: `test_s1c_route_tenancy` ×5, `test_dwf_wire_tool_hints` ×1, `test_guard_surfaces[intent]` ×1 (intent slot model call without `check_output` — a guard-contract red on `ci`), `test_intent_router_golden` ×1, `test_run_status_contract` ×1.
