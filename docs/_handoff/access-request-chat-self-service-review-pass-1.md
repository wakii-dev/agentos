# access-request-chat-self-service — Senior review Pass 1 (Stage 1–2 + T-17) — 2026-10-28

> Spec `docs/specs/access-request-chat-self-service.html` · reads `-stage-1-done.md`, `-stage-2-done.md`.
> Scope: uncommitted backend of T-1…T-7, T-13, T-14, T-16, T-17. T-8 was editing the W6 pack / golden /
> mock / `approval_amendments.py` / `mcp_options.py` / `_approval_options.py` concurrently — not edited here.
> Context7 not available in this session ⇒ tech freshness `unverified`; no new dependency (only stdlib
> `urllib.parse`, existing pydantic `field_validator`, `ConfigDict`); no deprecated API seen.

## VERDICT: CHƯA SẴN SÀNG — 1 P1 open (needs a decision), 0 P0

Patched by the reviewer: 1 P1, 1 P2, 1 P3. Open: **P1-1** (Temporal for_each parent row) blocks R-8
"báo ngay" and R-11 "ngoài danh sách đề xuất" on the real engine; it is a Temporal command-stream change
(new activity + patch id) in the Orchestration component, so it is raised, not self-applied (§8.6).

## Findings

| Sev | file:line | Finding | Action |
|---|---|---|---|
| **P1-1** | `runtime/step_for_each.py:262` (`run_on_temporal`) vs `executor.py::_run_step` / `tests/_golden_fake_engine.py::_run_one` | On **Temporal** a `for_each` step writes NO `run_steps` row for the parent (only children `<id>[i]`); the dev executor and the golden fake engine DO write it. Every rows-based reader therefore misses the gathered result: (a) `ai/chat_run_followup.skip_notice` (`_decidable`, :127) never decides a guard that mentions the parent — T-8's s04a/s04c guards mention `s02e_role_groups` ⇒ the R-8 early notice never appears on kind/CI (proved: same definition ⇒ `None` with Temporal rows, the reason with dev rows); (b) `approval_amendments.suggested_values` (wired in `_approval_options.editable_fields`, concurrent T-8 edit) builds the blackboard from rows ⇒ `${s02e_role_groups.groups}` is empty on Temporal ⇒ the FE R-11 flag never shows. Golden is green (fake records the row) ⇒ false-pass until T-9. | **Open — decision.** Recommended (producer fix, §13.3 rule 4, engine parity): record the parent row in `run_on_temporal` after `collect()` (status succeeded / failed on `ForEachError`, outputs = the collected result incl. `gather`) through one small activity (`step_started` + `step_finished`, UPSERT-idempotent), gated by a NEW `workflow.patched("for-each-parent-row-v1")`; Temporal adapter test (`test_s1c_data_for_each.py` `_Host`) + one env test. Do NOT reconstruct it read-side (consumer-covers-producer). |
| P1-2 ✅ | `workforce_seed/pack_checks.py` (+`loader._validate_workflow`) | Spec Design boundary "Đầu vào workflow ↔ gateway": `pack_checks` must check `x-agentos-derive` syntax (fail-loud at seed). Only `handoff_only` was checked; a bad declaration was found per turn (ERROR + metric) and `from_tool` tools were never checked as declared no-approval reads. It caught a real T-8 gap mid-flight (`confluence.confluence_get_page` not in W6 `allow_tools`; T-8 has since added it — W6 now passes). | **Patched:** `check_derive_declarations(definition, tools)` = `slot_derive.parse` + each `from_tool` declared by the pack + `source_tool_problem` (shared `_read_source_problem`, `check_option_sources` reuses it — DRY); wired in `loader._validate_workflow`. Tests: `test_intent_slot_derive.py::test_the_pack_check_*` (4). |
| P2 ✅ | `intent/slot_derive.py:154` `link_bindings`; `ai/redactor_entities.py:157` `link_spans` | Host match spoofable by a parser differential: `https://evil.test\@reqs.frt.vn/...` — `urlsplit` says host `reqs.frt.vn` (declared), a browser goes to `evil.test`. Derive read the project; the redactor kept a 12-digit id in clear. Plain `user@`, suffix, subdomain were already refused. | **Patched:** a link with userinfo (`@` in netloc) or a `\` is never on a declared host (both places). Red-when-removed proved (5 tests fail with the guard removed). Tests: `test_a_spoofed_host_gives_nothing` (4 forms), redactor spoof list +2. |
| P3 ✅ | `intent/slot_derive.py:262` `_checked` | Second copy of the slot pattern check without `re.error` guard (a bad pack pattern would raise into the turn). | **Patched:** uses `slots._pattern_ok` (same private import `chat_card_form` already uses — carry-over "make public" still open). Test `test_a_malformed_pattern_never_breaks_the_turn`. |
| P2 | `ui-v2/.../ApprovalOptionPicker.tsx:83-85` ↔ `_approval_options.choices` | Server returns `200 {items:[], reason:"Không tải được danh sách: …"}` when the source cannot load (no PAT, >100 items); FE ignores `reason` and shows "Không có lựa chọn nào khớp" — the approver is not told to register a PAT. | FE review: render `reason` (FE out of scope here). |
| P2 | `api/routes_approvals.py:205` + `approval_amendments.record` | Amendments are committed, then `decide_approval` runs in another transaction: two approvers racing ⇒ B's amendments may be read by `approval_is_terminal` although only A's (amendment-free) decision counted; also amendments without any decision when the request dies in between. | Ledger: record amendments and the decision in one transaction, or `record` only while the row is still pending. |
| P2 | `intent/slot_derive.py:346` (and pre-existing `slot_options.prepare`) | The reason shown to the end user quotes the hub's error text (upstream JSON, internal host names) unredacted; `activities/mcp_call` redacts the same text before showing it. | Ledger: fixed sentence by `exc.reason`, or `_redact` like mcp_call. |
| P2 | `tools/mcp_keep_items.py:84` | `where` (the ALLOW-list) may be a `${ref}`; the Temporal generic branch `_resolve`s step inputs against `vars_` (run inputs) ⇒ a future definition leaving `where` as a ref could let run input widen what is kept (minimisation bypass). Current library: literal — no live issue. | Ledger: `where` literal-only (`bound=True` for `where`); `drop` may stay a ref. |
| P2 | `api/_approval_options.py:96` `with_editable_inputs` | `GET /approvals`: 2× `get_run` + pinned-definition load + trail + (now) `list_steps` per pending row (N+1); admin inbox is all tenants. | Ledger (batch / only rows whose step declares `editable_inputs`). |
| P3 | `api/routes_kb_chat.py:69` `KbFormBody.values: dict[str, Any]` | Nested values skip `guard_form_values` (strings only). Not incremental (the full run form is unguarded); same pre-existing in Cowork `FormMessage`. | Ledger: scalar values only (card contract is `string|number|boolean|null`). |
| P3 | `ai/chat_card_form.py:190` `value_problems` | Number / date kinds not checked (amendments on such inputs only fail downstream). | Ledger. |
| P3 | `intent/config.py:216` `all_derive_hosts` | `except Exception: return frozenset()` without log/metric (safe side, silent). | Ledger: `count_error("config","derive_hosts")` + warning. |
| P3 | `workforce_seed/loader.py` TD-2219 branch | When a newer current version is kept, `data_classes` and `_seed_usage_strategies` still come from the older pack definition (mixed state). | Ledger (with the existing "untested branch" note). |
| P3 | `skill_types/__init__.py`, `migrations/__init__.py` | Blank lines / comments squeezed to stay exactly at the 623 ceiling / 500 budget. | Ledger (split when next touched). |
| info | T-8 in-flight | `test_atlassian_aegis_library_defs.py` 2 red (s02c guard ≠ s02b guard; follow-up lint) — caused by the W6 pack being regenerated now, not by Stage 1–2 code. | T-8 to re-pin. |

**§13 answers.** (a) Symptom patch: none in the code reviewed; the R-8/R-11 rows gap must NOT be fixed by a
read-side reconstruction or by T-8 restructuring guards (would hide the producer gap). (b) Drift: P1-2
(spec'd seed check missing) — fixed. (c) Unverified symbols: all called symbols grepped (`authorize`,
`get_roles`, `ADMIN_FLOOR_ROLE`, `_guard_verdict`/`_resolve_value` staticmethods, `CANDIDATES_KEY`,
`egress_candidates`, `strip_authored`, `definition_for_activity`, `walk_path`, `FRAME_ENVELOPE_KIND`) —
exist. (d) Off-pattern: none beyond the DRY item fixed.

**Determinism.** `approval-amendments-v1` is checked first inside `_settle_amendments`, only for a step
with `editable_inputs`, after `_await_terminal` — old histories replay `False` ⇒ no new commands;
`approval_is_terminal` only adds a result key (history-recorded). `for_each` `gather` / skipped-source /
frame-envelope need **no** patch gate: `gather` was refused before (no history has it); the other two
turned a `ForEachError` — a non-retryable `ApplicationError` ⇒ run FAILED, workflow closed — into a
success; there are no `@workflow.query` handlers, so closed histories are never replayed. P1-1's fix DOES
need a new patch id (new activity command).

**Security trace (keep_items).** `call_tool` applies `keep_at_hub` right after the output-contract check
and before `ingest_file_refs`, the return value, and in `mcp_call` before `_redact` → `tool_invocations.
response_redacted`, the `tool.call.succeeded` audit `response`, the activity result (Temporal history) and
the step output; the reuse path returns the stored (minimised) row; a KeepItemsError becomes a schema
McpCallError without answer data. Golden fake applies the same `apply`. Verified by
`test_project_role_groups.py::test_the_hub_drops_the_people_before_the_ledger_and_the_audit` (PG).
Derive `from_tool`: `resolve_tool_policy` + `source_tool_problem` before the call, `compiled_effects="read"`,
the hub (one door, declared server, no link fetch — the pasted link is only parsed, never dialled ⇒ no
SSRF surface). Approvals: `_decidable` (tenant, O-4 assigned approver, TD-0465 not-initiator) runs before
`options` and before amendments; amendments only with `approved` (422 otherwise), only declared non-
`handoff_only` inputs, ≤32, ≤512 chars, `value_problems` + choices re-check as the approver; trail
append-only trigger + declarative RLS (same as sibling side tables, TD-0437); Temporal + dev engine
re-run dependent pre-approval steps and re-check the guard before any write; re-opened card never
auto-approved. Recheck: own run only (initiator + tenant), 409 while active, hash re-proved, key replay.
Portal form: `guard_form_values(surface="kb_chat")` fail-closed + `value_problems` before the gateway.
Routes: no `/api/` prefix. T-17 admin write: one host rule shared with the reader, malformed ⇒ 422,
nothing stored.

## Boundary table

| Boundary | Server | Client | Result |
|---|---|---|---|
| (a) form card | `chat_card_form.form_from_definition` → `{card,form_id,turn_id,plan_hash,title,submit_label,fields[{name,type,label,required,value,source,note?,min?,max?,max_length?,values?}],advanced}`; schema `FIELD_TYPES`/`FIELD_SOURCES` | `kbCardTypes.ts` `KbFormCard`/`KbFormField` (same names, same 8 types, 3 sources); shared fixture `lib/__fixtures__/kb-form-card.json` | ✅ match |
| (b) form submit | `KbFormBody{of_turn≤MAX_ID_CHARS, form_id≤128 (parse_intent_label), values≤32}` extra=forbid | `KbChatRequest.form: KbChatForm{of_turn,form_id,values}` | ✅ match |
| (c) approvals | rows `editable_inputs[field + has_options (+ suggested)]`; `GET …/options/{input}?q&limit≤100` → `{items[{value,label}],has_more,reason}`; decide `amendments: dict[str,str]`; 422 `fields` at root | `approvalAmendments.ts` A1–A4; FE drops `reason` (P2); `suggested` empty on Temporal (P1-1) | ⚠️ |
| (d) follow / recheck / transcript | SSE `card` (run_status, reason nulled) · `done` (`done_payload`, `message_id`) · `error{error,message_vi}`; `POST /kb/chat/recheck{chip_id,conversation_id}` + Idempotency-Key; transcript selects `m.next_step` = `{run_id,kind,phase,cards}` | `useKbChat.follow`, `kbApi.confirmFollow/recheck`, `KbRunNextStep`; key `kb-recheck:<run>` ≤128 = `MAX_IDEMPOTENCY_CHARS` | ✅ match |
| (e) `x-agentos-derive` | accepted schema below; T-8's 3 declarations (`access_request`, `space_key`, `jira_project`) parse and derive as intended (probed: pageId+spaceKey, /display, /spaces, /browse) | T-8 overlay | ✅ |
| (f) `for_each.gather` + `keep_items` | `step_for_each.collect(results, gather)` used by Temporal, dev and golden; `keep_items` resolved like step inputs on Temporal and golden | golden fake mirrors | ✅ values; ⚠️ parent row only on dev/golden (P1-1) |

**Accepted `x-agentos-derive` schema** (`slot_derive.parse`; now also enforced at seed):
`{"from_url": {"hosts_config": "<name: [a-z0-9][a-z0-9_-]{0,63}>" (required), "path": "<tpl>" | ["<tpl>", …]
(optional; each starts with "/"; `{value}` = the slot value, `{name}` binds a part, `{_}` ignored, ≥1 named
part, no duplicate; a template not ending in "/" must be followed by "/", "?", "#" or end; first match
wins), "query": "<param>" (optional; value = ?param= when no template bound it)}, "from_tool": {step} |
[{step}, …] (optional, in order)}` with step = `{"server", "tool", "take": "/json/pointer" (one or more
`*`), "args": {arg: "text with {value} / {pathname} / {query.<param>}"} (optional), "verify": bool}` — at
least one of path / query / from_tool; each `from_tool` tool must be in the pack's tool index and a
no-approval read; links with userinfo or `\` are never read; host = exact `host` or `host:port` from
`intent.derive_hosts.<hosts_config>` (unset ⇒ nothing).

## Scope (unit level; E2E kind is Stage 4)

R-1 ✅ · R-2 ✅ · R-3 ✅ · R-4 ✅ · R-5 ✅ (seed check added) · R-6 ✅ (hub minimisation; over-cap fails the run — carry-over) ·
R-7 data (T-8) · **R-8 ❌ on Temporal** (P1-1; ✅ dev/golden) · R-9 data (T-8) · R-10 ✅ · **R-11 ❌ on Temporal**
(P1-1 suggested; FE reason P2) · R-12 ✅ · R-13 data (T-8) · R-14 ✅ · R-15 ✅ · R-16 data (T-8, 1.9.0 seen) · R-17 FE/T-8 (not
re-verified) · R-18 docs (T-10) · R-19 ⬜ (Stage 4).

## Tests (real output, PG `tmp/test-env.sh`, `PYTEST_XDIST_WORKER=rev1`, `-n 0`)

- Pre-patch, 16 in-scope files: **730 passed, 2 failed** (`test_atlassian_aegis_library_defs` ×2 — T-8 in-flight W6).
- Post-patch: `test_intent_slot_derive, test_redactor_links, test_handoff_only_inputs, test_derive_hosts_config,
  test_card_language_admin` **124 passed**; `test_intent_slot_derive, test_redactor_links, test_s1e_pack_tables_admin,
  test_project_role_groups, test_approval_amendments, test_kb_chat_intent_routes, test_kb_chat_run_followup,
  test_chat_cards_schema, test_surface_cowork_definition, test_mcp_mock_list_tools, test_s2b_library_defs,
  test_s3_w6_pack` **348 passed, 1 skipped**.
- Red-when-removed: guards removed ⇒ 5 new tests fail; restored ⇒ green.
- `ruff check` on every changed/new .py: clean. Sizes: all ≤ budget/ceiling (`redactor.py`, `worker.py`,
  `migrations/__init__.py` = 500; `routes_chat_gateway.py` = 400; `workflow.py` 2149 ≤ 2218; `skill_types` 623 = ceiling).
- `secret-scan.sh` on the reviewer's files: CLEAN (BLOCK=0 WARN=0).

## Files changed by the reviewer

- `services/runtime/workforce_seed/pack_checks.py` (`check_derive_declarations`, `_read_source_problem`)
- `services/runtime/workforce_seed/loader.py` (+1 line: call)
- `services/runtime/intent/slot_derive.py` (`_has_userinfo`; `_checked` → `_pattern_ok`)
- `services/runtime/ai/redactor_entities.py` (userinfo / `\` link never declared)
- `services/tests/test_intent_slot_derive.py` (+9 tests), `services/tests/test_redactor_links.py` (+2 cases)
- `docs/specs/access-request-chat-self-service.html` (Reviewer Log Pass 1, appended)

## Ledger candidates (T-10; not written to TECHDEBT.md)

P2: amendments/decision two transactions (race) · derive/options reasons quote upstream error text unredacted ·
`keep_items.where` literal-only · `GET /approvals` N+1 · FE picker ignores `reason`.
P3: Portal/Cowork form `values` scalars only · `value_problems` number/date · `all_derive_hosts` silent except ·
TD-2219 mixed `data_classes`/usage strategies · ceiling squeezes in `skill_types`/`migrations/__init__` ·
`slots._pattern_ok` still private (2 importers).
