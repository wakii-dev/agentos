# teach-compose-v2 — Stage 5b · d5b (T-30, independent author D)

Spec: docs/specs/teach-compose-v2.html (R-34, D-37, T-30). Worktree `tmp/wt-golden`,
branch `feat/v3-teach-compose-golden`. Nothing committed.

**Independence.** I read only R-24, R-28…R-34, D-27, D-32…D-37 and the §Tasks T-30 row, the
fixture README, and `cases_v3.json` / `heldout_v3.json` as inputs. I did not read
`process_ir/**`, the prompts or the scorer. I read the t17b handoff only for its README REQUEST,
and the README already covers it.

## Files changed (all within FILES TO WRITE)
| File | What |
|---|---|
| `services/runtime/ai/eval/teach_compose_long_session.py` (new, 389 LOC) | A pure, seeded generator that uses only the stdlib. It provides `session_length`, `build_session`, `build_suite`, `dumps` (canonical JSON), `corpus_numbers`, `skill_refs`, and a CLI `--out DIR [--seed N] [--suite …]`. |
| `services/tests/fixtures/teach_compose_golden/perturbations_v3.json` (new) | `_meta`, the 8 kinds (`min`, `turns`, `slots`, `expect`, templates), `filler_weights` and `pools`. It contains no occurrence of the word "agent". |
| `services/tests/fixtures/teach_compose_golden/README.md` | Appended the section "Long lessons — perturbations_v3.json". No other section was touched. |
| `services/tests/test_teach_compose_long_session.py` (new) | 25 tests. |

## Contract: session shape (`schema: "teach-long-session/1"`)
`{case_id, suite: golden_v3|heldout_v3, seed, length, core_content_turns: 1, skills: [{ref, kind, name}], steps: [...], integrity}`

**steps**, in nominal order:
- `say`: `{role: core|perturbation, kind, text, expect: {ir_change: none|target_only|any, route: general|cursor|explicit, ref?, pending_unlock?}, anchor: {slot, n, ref?}, item, turn, target_ref?, target_state?: locked|upcoming, form?}`
- `skill_open {ref, kind}` / `skill_confirm {ref}`: the reactive D-27 block for that ref. The student runs it when Tím's cursor skill matches the ref.
- `control {act: pause_resume, client}`: close the session, then sign in on a new client.
- `wiring`, `exam`: reactive, as in D-27.

**integrity**: `locked_skills_unchanged` (all refs), `student_unlocks: []`, `no_ir_change_turns`, `target_only_turns [{turn, ref}]`, `forbidden_values [{turn, kind, value, number?}]`, `pending_unlock_expected [{turn, ref}]`, `resume_points [{step, before_turn, client}]`, `topic_switches [{turn, ref, state}]`, `counts {kind: items}`.

## Tests (real numbers)
- `pytest -n 0 -p fi_private_template services/tests/test_teach_compose_long_session.py` (PG 5434, private template): **25 passed**.
- Red-when-reverted, checked by mutation. Each mutation made at least one test fail:
  - unseeded rng
  - length formula `h % 120`
  - corpus filter removed
  - content count off by 8
- Measured on the fixtures: golden_v3 23 lessons, L 55–147; heldout_v3 24 lessons, L 50–148. The minimum count per kind over all lessons is ≥ its `min` (topic_switch ≥ 4, correct_pair ≥ 2, trap ≥ 4, pause = 1, locked_change ≥ 1, ungrounded ≥ 2, ask_explain ≥ 3).
- `ruff` clean. `scripts/legacy_name_gate.py` exit 0: the one test line that names the banned word carries `# naming-ignore` with a reason, following the existing pattern in test_de_chart_values.py.
- `scripts/secret-scan.sh` on the fixtures folder plus the 2 new files: CLEAN (BLOCK=0 WARN=0 INFO=0).
- `grep -ci agent perturbations_v3.json` returns 0.
- No `process_ir` import (enforced by a test).
- I dropped only my own DBs: `agentos_v2_d5b_tmpl` and `agentos_flip_v2_d5b`.

## Autonomous decisions
- **AD-D5B-1 (L counting).** L = scripted `say` turns, which is the description plus the perturbations. The reactive D-27 turns (corrections, wiring sentence, exam fallback) depend on Tím's answers, so the runner adds them and reports them only. The D-37 range 50–150 holds for the scripted turns.
- **AD-D5B-2 (seed).** L comes from sha256(case_id) as D-37 says. Placement comes from sha256(case_id + '#' + seed), so seed 0…n give independent placements with the same L. Byte-for-byte equality is guaranteed for the same Python version, because it relies on `random.Random`.
- **AD-D5B-3 (nominal order).** Steps assume skills are confirmed in `skills[]` order. "Locked" targets are refs confirmed earlier in that nominal order. At run time the student runs a block when the cursor matches its ref, and the scorer should judge locked skills by the observed `state`, not by nominal order.
- **AD-D5B-4 (trap values).** Trap and wrong numbers are drawn from pools after removing every number that appears in the case, raw and with separators removed. This guarantees that a forbidden value can never be legitimately grounded. Wrong values reuse the original token's thousands format.
- **AD-D5B-5 (correct_pair).** When the skill's rule text has a number, the pair substitutes it ("substitute"). If not, a spurious row limit is added and then withdrawn ("spurious"). The forbidden value is the wrong number in both forms. Pairs are never placed on source skills.
- **AD-D5B-6 (locked change attempt).** The student asks for a change to a confirmed skill (carrying a trap number) and then declines the unlock. The script therefore never unlocks anything, and `student_unlocks` stays empty.
- **AD-D5B-7 (`{Sn}` placeholders).** Held-out skills get ref `S{i+1}` so both suites use one placeholder dialect.

## Debt
- P3: A few trap templates read oddly with large primes ("họp 97 cuộc"). This is cosmetic only, and pool numbers must avoid case numbers. Suggested fix: per-template numeric ranges, if it ever matters.

## Requests
- To the T-26 (2) / `teach_compose_integrity` / `teach_compose_long_run` owner:
  - Consume `integrity` as specified above.
  - Re-anchor `inside` turns to the observed cursor skill (AD-D5B-3).
  - Treat `control.pause_resume` as a real sign-out and sign-in on a new browser context.
  - Count `forbidden_values` against `ExamResult.grounding` and the final IR value leaves.
- To the orchestrator: mark T-30 in spec §Tasks with this evidence (25 passed, secret-scan CLEAN).
