# access-request-chat-self-service R-21 — Execution Prompt
> Plan: docs/specs/access-request-chat-self-service.html (R-21, Stage 6; approved 2026-11-04) · Stages: 3 · Deliverables: T-23, T-25, T-26 (T-24 folded into T-26: needs the deployed code)

## TASK
Chat turn with a Jira ticket key (typed, or in a pasted `/browse/KEY` link) fills `project_key` (key prefix) and `issue_type` (`jira_get_issue` → `/issuetype`, read with the REQUESTER's Jira PAT) for every AMS ticket-envelope workflow; not derivable ⇒ asked with the reason.

## WORKING DIR
`agentos/tmp/wt-1832`, branch `feat/1832-access-request-chat-self-service` (from `origin/ci`). GitLab #1832 (claimed).

## CONTEXT
- `services/runtime/intent/slot_derive.py` (405 LOC): `x-agentos-derive` = `from_url` (required today) + `from_tool` (placeholders `{value}`, path `{name}`, `{query.x}`). `prepare()` runs in `intent/gateway.py` BEFORE `slots.fill`.
- aegis `jira_get_issue` output is flat (`issuetype`), input `issue_key` `^[A-Z][A-Z0-9_]{0,31}-[1-9][0-9]{0,9}$` (fixture `tools/mcp_mock/fixtures/jira.json`).
- aegis Jira = `client-pat` (user's own PAT) ⇒ the read server is `token_strategy: runner_pat`; `mcp_options.call_read` already supports it (vault, T-20).
- Generator: `scripts/_pack_from_template_config.json` (`workflow_inputs.ticket_envelope`), `_pack_from_template_flow.py` (`_CONTRACT_KEYS`), `_pack_from_template_finish.py::authored_reads` (adds derive tools to pack servers); `pack_checks` refuses an undeclared derive tool.
- Tests without PG: `.venv/bin/python -m pytest --noconftest -o addopts='' -q -p no:cacheprovider services/tests/<f>` (venv in the main checkout: `../../.venv`).

## OWNER DECISIONS
OQ-14: read with the requester's permission (⇒ `runner_pat`, Autonomous Decision 2026-11-04). OQ-15: `issue_key` comes from a Jira link or the key typed in chat ⇒ `issue_key` gets `from_url` `/browse/{value}` (hosts_config `atlassian`, as SR-10.1). SR-10.1 keeps OQ-7.

## CONSTRAINTS
G0/G4 (generic, data-declared, no per-use-case code), G5 (file ≤ 500 LOC — split `slot_derive.py` if needed), P1, P2.3, QĐ-1 (never read the login). No commit inside a stage. No push.

## STAGES (DAG)
### Stage 1 (parallel, disjoint files)
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| core | T-23 | `services/runtime/intent/slot_derive.py` (+ new `services/runtime/intent/slot_derive_from_slot.py` if size needs), `services/runtime/intent/gateway.py`, `services/runtime/ai/chat_cards.py`, `services/runtime/intent_admin_settings.py` (only if needed), `services/tests/test_intent_slot_derive.py`, `services/tests/test_r3_gateway_slots.py` | existing `from_tool` path in `slot_derive.py` |
| data | T-25 | `scripts/_pack_from_template_config.json`, `scripts/_pack_from_template_flow.py`, `scripts/_pack_from_template_finish.py` (if needed), generated `services/runtime/workforce_seed/packs/**`, generator/pack tests | W6 overlay `x-agentos-derive` on `jira_project` |
- Exit gate: no-PG pytest of `test_intent_slot_derive.py`, `test_r3_gateway_slots.py`, `test_dwf_pack_from_template.py` + W2/W6 pack tests green; ruff; `bash scripts/lint-guardrails.sh` on changed files; generator `--check` clean (or the pre-existing #1808/TD-2232 gap stated with proof).
- Handoff: `docs/_handoff/access-request-chat-self-service-r21-stage-1-done.md`

### Stage 2: senior review (G8) + PG suite on EKS for touched tests
### Stage 3: user tests → security scan → commit → MR (`Closes #1832`) → user merges → T-26 E2E on ci-agentos.frt.vn

## ORCHESTRATOR
Re-read spec R-21 each stage · verify exit gates by command · write handoffs.

## FINAL EXIT
T-23/T-25/T-26 ✅ · review 0 P0–P1 · scan CLEAN · commit after the user confirms.
