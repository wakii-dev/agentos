# ams-inc-08-1-aegis draft 4 — Stage 2 agent F (OQ-12: W1-02 `ticket_note`) — done 2026-11-03

Not committed. Scope: `wf_ams_w1_02` only (generic: any caller may pass the note; nothing INC-08.1-specific).

## Files
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json` | W1-02: + input `ticket_note`; `s02c_transform` row + 2 derivations; `s06a` comment tail; version 1.2.0 → 1.5.0 |
| `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` | the same change spliced into W1-02 (version 1.4.0 → 1.5.0); W1-01/03/04 + pack-level keys untouched |
| `services/tests/fixtures/workflow_golden/wf_ams_w1_02.jsonl` | + case `ticket_note_appended_to_comment` (TADS-9224); `high_tuesday_due_next_train` now pins `ticket_note_block == ""` |
| `services/tests/test_s1_w1_pack.py` | + 3 tests (note appended / absent·empty·blank ⇒ identical comment; cap 4000 + marker; declared optional input accepted by `check_declared_inputs`); `_custom_fields` row + `ticket_note: ""` (mirrors the step binding) |

**Why splice, not re-finish:** the finished W1 pack is ahead of drafts+authoring for W1-01/03/04 (hand-edited since #1745/#1751/#1774/#1789 — e.g. `token_strategy`, `auto_approve_allowed`, W1-01 `target_user`). `_dwf_finish_support._finished()` of the whole pack would revert that merged work. W1-02 was in sync apart from its version, so the overlay was edited AND the finished W1-02 spliced. Checked: the finisher's W1-02 == the shipped W1-02 (canonical JSON). The drift is pre-existing (see gates); it needs a tech-debt issue (re-sync W1 authoring/drafts with the finished pack).

## Input contract (W1-02 `definition.inputs`, new last item)
`{"advanced": true, "label": "Tóm tắt kết quả kiểm tra", "name": "ticket_note", "note": "…tối đa 4000 ký tự…", "required": false, "type": "string"}`
- **Not `handoff_only`** (autonomous decision): in this repo `handoff_only: true` ⇔ a generator-widened input the workflow does NOT use (`test_handoff_only_inputs::test_the_shipped_packs_flag_exactly_the_widened_inputs` enforces it; adding the flag turned that test red). It is optional + advanced, so forms hide it under advanced and chat never requires it.
- The hand-off (`check_declared_inputs`) accepts it as a string. **W2 (agent E) must add `"ticket_note": "${…}"` to its `s03b_handoff.handoff_inputs`**; W1 has no other requirement.
- Not widened: it is optional, so `widen_contracts` does not push it to other dispatcher targets.

## Comment template (`s06a_jira_add_comment.params.comment_body`)
- Before: `…· Trường chưa ghi lên Jira: ${s02c_transform.rows_derived.0.skip_note || 'không'}.`
- After: the same + `${s02c_transform.rows_derived.0.ticket_note_block || ''}`. This is the existing pattern (`${…evidence_text || ''}` in W1-01).
- `s02c_transform` gets the row column `"ticket_note": "${ticket_note || ''}"` and two derivations at the end (after `fields`, which does not read them, so PL/label/Jira fields are unchanged):
  - `note_text` = the note trimmed (`regex_extract(cell_text(…), '^\s*([\s\S]*?)\s*$', 1) or ''`)
  - `ticket_note_block` = `'\n\nTóm tắt kết quả kiểm tra (do quy trình kiểm tra chuyển sang):\n' + note`, cut to 4000 characters plus `' …(đã cắt, xem đầy đủ trong lượt chạy)'`; empty note ⇒ `''`.
- Cap: the tool limit is `comment_body.maxLength` 32767 (`tools/mcp_mock/fixtures/jira-write.json`). 4000 keeps the narrative + proposal + note well below it. Nothing is added to the LLM narrative context, so a run with no note sends the model the same input as before.
- Delegation unchanged (the same `jira_add_comment` write, after the same `s05_approval`).

## Gate outputs
- `pack_lint …/ams-w1-ticket-coordination.json --json`: 41 findings before = 41 after (identical list). All are `handoff` at `$.workflows[0]` (W1-01 → W2/W6 targets lack `jira_project`/`jira_role`), and they are already on origin/ci. **W1-02: 0 findings.** "0 findings for W1" cannot be reached in this scope.
- W1-02 golden (real runner + scorer, shared fake engine): `[score] PASSED wf_ams_w1_02.long_chau`, rc 0, decision_strict 1.0, 14 cases, unapproved_writes 0, pii_hits 0.
- Comment unchanged with no note: the 13 old golden cases were run on origin/ci (`git archive`) and on this worktree with `jira_add_comment` arguments captured. All 13 `comment_body` values are byte-identical (`cmp` clean). The note case equals the no-note comment + block.
- Red on revert: removing the `${…ticket_note_block || ''}` tail turns 2 of the new tests red.
- `pytest --noconftest -o addopts='' -q` on test_s1_w1_pack, test_s1_w1_03_golden, test_ams_w1_access_confirmation, test_s1d_finish, test_handoff_only_inputs, test_s1d_handoff_contract, test_pack_sync_plan, test_workflow_golden_score, test_s1_w1_seed, test_pack_golden_lane: origin/ci 10 failed / 146 passed / 4 errors; worktree 10 failed / **149 passed** / 4 errors. **The failure list is identical** (pre-existing on clean origin/ci: W1 lint, generator structure, W1-01/W1-03 golden, s1d finish/handoff-contract drift). The 4 errors are `test_s1_w1_seed` PG tests, **pending** (no EKS PG here). ruff clean; test file 413 LOC.
- Canonical JSON vs origin/ci: W1-01, W1-03, W1-04 and the pack-level keys are unchanged.
