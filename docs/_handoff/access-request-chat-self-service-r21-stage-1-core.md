# access-request-chat-self-service R-21 — Stage 1 · core (T-23)

> Spec R-21 / T-23 · GitLab #1832 · branch `feat/1832-access-request-chat-self-service` · not committed.

## Files changed

| File | Change |
|---|---|
| `services/runtime/intent/slot_derive_spec.py` | **new** (205 LOC). The `x-agentos-derive` grammar was moved here out of `slot_derive.py` so that file stays under the 500 LOC budget: `DERIVE_KEY`, `SLOT_PREFIX`, `DeriveSpecError`, `ToolStep`, `FromSlot`, `Derive` (+ `sources`, `all_steps`), `parse`, `slot_based`, `check_slot_sources` (seed-time check). Pure, no I/O. |
| `services/runtime/intent/slot_derive.py` | 405 → 481 LOC. Re-exports the grammar, so every existing import still works (`slot_derive.parse`, `DeriveSpecError`, `DERIVE_KEY`). New: `TurnReads` (one call per (tool,args) per turn, worker looked up once, declarations loaded once; shared by both passes), `run_steps` (the step loop, now used by both passes), `SOURCE_SLOT = "slot"`, `DERIVED_FROM_KEY = "slot_derived_from"`, `FromSlots` (`settle`, `context_refs`), `prepare_from_slots(specs, filled, *, reads)`. `Derived` now carries `reads`. The link pass skips declarations that have no `from_url`. |
| `services/runtime/intent/gateway.py` | 496 → 499 LOC. After `slots.fill`: `from_slots = slot_derive.prepare_from_slots(fields, filled, reads=derived.reads)`; `filled = from_slots.settle(filled)`; `context_refs=from_slots.context_refs(derived.context_refs(filled, option_refs))`. The first pass is unchanged. |
| `services/runtime/ai/chat_cards.py` | `"slot"` added to `AUTO_FILLED_SOURCES`. Generic suffix `AUTO_FILLED_SUFFIXES["slot"]` = " (em suy ra từ ô khác — anh chị kiểm lại)". New `FROM_SLOT_SUFFIX` = " (em suy ra từ «{label}» — anh chị kiểm lại)". `auto_filled_suffix(source, from_label=None)`. `confirm_from_plan` reads `context_refs["slot_derived_from"]` and uses the definition label of the source input. |
| `services/runtime/workforce_seed/pack_checks.py` | `check_derive_declarations` now checks the tools of `derive.all_steps` (link steps + slot steps) and then runs `check_slot_sources(inputs)`. This is the same seed path (`loader.py:161`); no second path was added. |
| `services/tests/test_intent_slot_derive.py` | +18 R-21 tests (no PG needed). |
| `services/tests/test_r3_gateway_slots.py` | +1 gateway test (needs PG). |

Not edited: `intent_admin_settings.py`. A slot-only declaration has `hosts_config == ""`, and `is_derive_hosts_name("")` is already False (regex `[a-z0-9][a-z0-9_-]{0,63}`), so no empty host row appears. `scripts/_pack_from_template_finish.py::authored_reads` was not edited either: it reads the raw `from_tool` list, so a `from_tool` without `from_url` is already collected.

## Final contract (data on a `definition.inputs` item)

```json
"x-agentos-derive": {
  "from_url":  {"hosts_config": "...", "path": [...], "query": "..."},
  "from_slot": {"slot": "issue_key", "pattern": "^(?P<value>[A-Z][A-Z0-9_]*)-"},
  "from_tool": [{"server": "...", "tool": "jira_get_issue",
                 "args": {"issue_key": "{slot.issue_key}"}, "take": "/issuetype", "verify": false}]
}
```

All three keys are optional, but at least one way to get a value must be declared.

Parse rules (each failure raises `DeriveSpecError`):

- `from_url`, if present, needs `hosts_config` and must give a value through a path, `query`, or a link step.
- `from_slot.slot` is a name (`[A-Za-z_][A-Za-z0-9_]*`). `pattern` must compile and must have a named group `value`.
- Each `from_tool` step is classified by its placeholders:
  - a step that names `{slot.x}` is a **slot step**. It may also name `{value}`. It may not name a link part (`{name}`, `{query.x}`).
  - a step that names a link part is a **link step**, and needs `from_url`.
  - a step that names only `{value}`, or nothing, is a link step when there is only `from_url`, and a slot step when there is only `from_slot`. When both are declared it is refused as ambiguous.
  - any other name (for example `{principal.username}`) is refused.
- Seed check (`check_slot_sources`, called from `pack_checks`): every `from_slot.slot` and `{slot.x}` must name an input of the same workflow, and that input must not itself be read from another input. This refuses chains and self-reference. Only `definition.inputs` names are accepted, so the login can never be a source (QĐ-1).

Turn-time rules (`prepare_from_slots`):

- It runs after `slots.fill`. It looks only at slots that have a slot-based declaration and whose current value is missing or only a model guess.
- Sources are the values in `filled.params` from before this pass. As a second guard against chains, a source that is itself slot-derived is refused at turn time too (metric `bad_declaration`).
- `from_slot` gives the `value` group, using `pattern.search` on the source value.
- Slot steps run through `run_steps`: the same take / verify / exactly-one-value rules as the link pass. They use the same `TurnReads` cache and the same `call_read_tool` → `mcp_options.call_read` (as the requester). A step whose placeholders are not all bound is skipped, so a missing source means no read.
- The result is checked with `_checked` (the slot's own contract).
- Outcomes:
  - filled: `slot_sources[name] = "slot"` and `slot_derived_from[name] = <source input>`.
  - failure: a reason in `REASONS_KEY`, for example "Em chưa suy ra được «Loại ticket» từ «Mã ticket Jira» (chưa đọc được từ hệ thống: …)". For a source that does not fit `from_slot.pattern`: "(«1234» không có dạng em đọc được)".
- Metric: `INTENT_SLOT_FILL{source="slot", outcome=filled|not_derived|bad_declaration}`.
- Errors: `McpCallError` and `OptionsSourceError` become reasons (the same two the link pass catches).

## Decisions I took (please carry them into the spec's Autonomous Decisions)

1. **Grammar split into `slot_derive_spec.py`, with `prepare_from_slots` kept in `slot_derive.py`.** This follows the spec's Design row ("hàm prepare_from_slots tạo mới trong slot_derive.py") and keeps both files under the 500 LOC budget. I did not create `slot_derive_from_slot.py`: that module would import `slot_derive`, and `slot_derive` needs the grammar, so it would be circular or awkward.
2. **Which values are open to the second pass.** Caller, link and text values win and are never touched. A **model** value is a guess, so it gives way to a derived value, and it is dropped when the pass gives a reason (the slot is then asked with that reason). This mirrors `Derived.settle` for model values only. Text values are kept, because the brief says "typed/given/link values win". A slot left ambiguous by the text is filled when it can be derived, and is removed from `slot_ambiguous`.
3. **Source label on the confirm card.** It is carried as a new `plan.context_refs["slot_derived_from"]` (`{input: source input}`), and `chat_cards` looks up the source's label in the definition. When the definition has no inputs, the generic "ô khác" wording is used. The reason sentence names the first source (`Derive.sources[0]`).
4. **A source that does not match the `from_slot` pattern** gets a reason and no tool call. A source the tool rejects (input schema) fails in the hub and becomes the reason; nothing is pre-validated.
5. **Contracts / FE.** `slot_sources` values are not an enum anywhere. I grepped `contracts/`, `services/ui-v2/src` and `apps/cowork/src`: the only `"link"` hits are next-step `kind`s, which are unrelated. So no contract or TS change was needed.

## Tests (run 2026-11-04, `--noconftest -o addopts='' -p no:cacheprovider`)

- `test_intent_slot_derive.py` + `test_r3_gateway_slots.py`: **66 passed, 1 failed, 7 errors**.
  - The 7 errors are PG-fixture tests (`pg_conn` is not available with `--noconftest`): 3 existing derive gateway tests, 3 existing r3 tests, and the new `test_a_ticket_in_the_sentence_fills_the_project_and_the_type`. These must run in the Stage 2 PG Job on EKS. The new gateway test **has not been run yet**.
  - The 1 failure is `test_the_tenant_switches_are_read_per_turn`: it imports `services.api.app`, which needs `AGENTOS_DB_URL` (environment only). It is not touched by this change.
- New no-PG R-21 tests, all green: prefix from a typed ticket (no tool call); project + type + summary from one ticket with exactly 1 `jira_get_issue` call; link → issue_key (first pass) then project + type in the same turn; missing / non-matching source ⇒ no value, no call; non-fitting prefix ⇒ reason naming «Mã ticket Jira»; 404 / forbidden ⇒ reason, slot asked, prefix still filled; typed value wins; model guess dropped on a reason; chain not read at turn time; 6 malformed declarations; slot-only declaration needs no link; pack check accepts the ticket envelope and refuses an undeclared tool; seed check refuses an unknown source, a chain, and a self-reference; confirm card wording (with and without a source label).
- Related suites: `test_chat_cards_schema.py`, `test_intent_slot_options.py`, `test_handoff_only_inputs.py` green. `test_dwf_pack_from_template.py` has 2 red: `test_fifteen_drafts_cover_every_template_row` (`KeyError: 'source_ref'`) and `test_generator_code_names_no_use_case` (13 vs 12 generator files). Both are in generator scripts that the data agent is editing, not in my files.
- All 6 `x-agentos-derive` declarations in the current seed packs still pass `parse` and `check_slot_sources`.
- `ruff check` on all 7 changed/new py files: clean.
- `bash scripts/lint-guardrails.sh` (whole-repo; it has no path mode and nothing is staged): exit 0, "PASSED WITH WARNINGS" (333 warnings repo-wide), none on the changed files.
- `wc -l`: slot_derive 481 · slot_derive_spec 205 · gateway 499 · chat_cards 437 · pack_checks 455 · test_intent_slot_derive 597 · test_r3_gateway_slots 153.

## Review fixes (2026-11-04)

| # | Finding | Change | Test(s) (red on revert) |
|---|---|---|---|
| 1 | [P2] The slot pass could read from a model guess | `prepare_from_slots` reads only from `_TRUSTED_SOURCES` = caller · text · link (`filled.sources`). A model value, or a value this pass derived, gives no value, no read and no reason. | `test_a_model_guess_is_never_a_source` (checked red when the filter is removed) |
| 2 | [P2] "Never raises into the turn" was not true for unexpected faults | Both passes: `McpCallError` / `OptionsSourceError` are kept as before. Any other `Exception` from the read path (vault setup, `workflow_worker` DB, worker bind, the read itself) becomes the slot's reason, is logged with `logger.exception`, and is counted with `outcome="error"`. A fault while loading the declarations (`reads.declarations()`, a DB call) is logged and counted `error`; nothing is derived and the turn continues. | `test_an_unexpected_read_fault_becomes_the_reason`, `test_a_worker_lookup_fault_never_breaks_the_turn`, `test_a_declarations_fault_never_breaks_the_turn`, `test_an_unexpected_fault_of_a_link_read_never_breaks_the_turn` |
| 3 | [P3/UX] The reason showed raw system text | New pure helpers in `slot_derive_spec.py`: `failure_kind(exc)` picks the wording from `McpCallError.reason` (generic, never per tool). `auth` · `not_permitted` · `sso_required` · `no_credential_headers` ⇒ `READ_ACCOUNT`. `schema` ⇒ `READ_LOOKUP`. Anything else ⇒ `READ_LATER`. `ask_reason(kind, source=, title=)` builds the owner's three exact sentences. The raw error goes only to `logger.warning` (reason code + message, which is the hub's own user-facing text). Slot pass: the source is quoted with its value (`«FADS-TEST»`). Link pass: only the read-fault sentence changed, and its source is "link anh chị gửi". The other link sentences (too many links, different values, "không thấy …", wrong format) are unchanged. | `test_a_ticket_that_cannot_be_read_leaves_the_type_asked[FADS-404 / DENY-1 / FADS-TEST]` (exact strings), `test_a_source_that_does_not_fit_the_prefix_is_asked_with_a_reason` (exact), `test_a_failed_read_leaves_the_slot_asked_with_a_reason` (exact link wording) |
| 4 | [P2/UX] The form asked the derived inputs as required when their source was also asked | `chat_card_form.py` (the real form builder that `chat_cards` re-exports): new `derived_from_asked(inputs, asked, params, notes)`. A slot-based `x-agentos-derive` input whose source is asked on the same card, and still empty, is shown `required: false` with the existing `note` field: "Để trống, em tự lấy từ «<source label>».". An input that has a note (its read failed, or its value was refused) is asked as before, so it is required and shows the reason. `slot_derive.prepare` now drops blank `given` values (`None`, `""`, whitespace) through `_blank`. A blank form value is therefore no value: the slot pass fills it, and `plan.missing` keeps listing it until it is filled (`compile_plan` counts only what is in `filled.params`). No contract change was needed: `required` and `note` already exist on the card field, Portal `intentFormModel.ts` (`fieldInput.required`, `fieldNote`) and Cowork `form.ts` (`validateValues` skips a blank non-required field, `note?`) already use them, and Portal drops blank optional fields when it submits. | `test_the_form_lets_the_inputs_read_from_an_asked_ticket_be_left_blank`, `test_a_ticket_sent_from_the_form_fills_the_blank_inputs`, `test_a_ticket_that_cannot_be_read_asks_its_inputs_with_the_reason`, `test_a_blank_form_value_is_no_value_so_it_is_read` (the last 3 checked red when the blank drop is reverted). PG gateway test `test_r3_gateway_slots.py::test_a_form_without_the_ticket_lets_its_inputs_be_left_blank` covers turn 1 (form) and turn 2 (ticket + blanks ⇒ both filled). **Not run yet: needs the PG Job.** |
| 5 | [P3] A malformed declaration was skipped without a trace in the slot pass | The slot pass logs it and counts `INTENT_SLOT_FILL{source="slot", outcome="bad_declaration"}`, unless the link pass already counted it this turn (`TurnReads.refused`, filled by `_one_slot`). So it is counted once per turn. | `test_a_malformed_declaration_is_metered_once_per_turn` |
| 6 | [P3] `parse` accepted a slot step that can never run | `slot_derive_spec._check_slot_value`: a slot step that names `{value}`, or is a `verify` step, needs a value from `from_slot` or from an earlier slot step. Otherwise `DeriveSpecError`. All `x-agentos-derive` declarations in the seed packs (top level + `drafts/`, 80 files) still pass `parse` and `check_slot_sources`. | `test_a_malformed_slot_declaration_is_refused` (+2 cases), `test_a_value_set_by_an_earlier_slot_step_may_be_used` |

Decisions:

- **Form builder file.** The form builder (`missing_form` / `form_from_definition`) is in `services/runtime/ai/chat_card_form.py`; `chat_cards.py` only re-exports it. So I edited `chat_card_form.py` (246 → 289 LOC), which was not on the file list. `chat_cards.py` was not changed in this pass.
- **Wording for "no usable answer".** In the slot pass, these get the `READ_LOOKUP` wording ("Em không tra được «X» …"): the tool answers with no value or with several values, a `verify` miss, or a derived value that the slot's own contract refuses. Like `schema`, trying again would not help.
- **Grammar doc moved.** The `x-agentos-derive` contract docstring moved from `slot_derive.py` to `slot_derive_spec.py`, which keeps `slot_derive.py` at 499/500. The wording helpers are in `slot_derive_spec.py` for the same reason; they are pure.
- `no_credential_headers` is mapped to `policy` by today's call paths (`mcp_credentials_call.py:52`, `mcp_external_call.py:197`). It is in the account set, so a raise site that keeps that reason gets the account wording. With today's mapping it gets the "lúc này" wording.
- Not changed: `slot_options.prepare` still sends a blank value of an `x-agentos-options-from` input to `choice_for` (it existed before this work, and that file is out of scope).

Tests (2026-11-04, `--noconftest -o addopts='' -p no:cacheprovider`): exit-gate suites + `test_chat_card_form_hints.py`: **202 passed, 1 failed, 8 errors**.
- The 8 errors are PG-fixture tests (`pg_conn`): `test_intent_slot_derive.py::{test_the_gateway_reads_the_project_from_the_link_and_asks_the_account, test_the_gateway_asks_the_space_with_the_reason_when_the_read_fails, test_the_redactor_keeps_links_and_account_codes}` and `test_r3_gateway_slots.py::{test_the_gateway_fills_typed_inputs_from_the_turn, test_an_ambiguous_turn_asks_instead_of_guessing, test_the_confirm_card_flags_a_value_read_from_the_chat, test_a_ticket_in_the_sentence_fills_the_project_and_the_type, test_a_form_without_the_ticket_lets_its_inputs_be_left_blank}`.
- The 1 failure is `test_the_tenant_switches_are_read_per_turn`: it needs `AGENTOS_DB_URL` and failed the same way before this pass.

ruff is clean. `wc -l`: slot_derive 499 · slot_derive_spec 284 · gateway 499 (not touched) · chat_card_form 289 · test_intent_slot_derive 744 · test_r3_gateway_slots 199.
