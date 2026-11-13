# teach-compose-v2 — Stage 0 · T-1a (independent author A) — done

Spec: docs/specs/teach-compose-v2.html (R-10, D-11, D-6 reasons). Harness component: Validation/Observability (golden protocol v2).
Independence: read only spec §Requirements/D-6/D-11, fixtures `cases.json` + `README.md`, and `teach_compose_score.py::load_cases` / `teach_compose_run.py` for the case FORMAT. No composer/analyzer/IR code, prompts or composer-fix handoffs were read.

## Files changed (all inside FILES TO WRITE)
- NEW `services/tests/fixtures/teach_compose_golden/cases_v2.json` — generated, 23 cases.
- NEW `services/tests/fixtures/teach_compose_golden/tools/build_cases_v2.py` (81 LOC, entry + `--check`), `tools/_v2_helpers.py` (64), `tools/_v2_cases_a.py` (556, tc01–tc11), `tools/_v2_cases_b.py` (479, tc12–tc23). Plain Python, no repo imports, ruff clean.
- EDIT `services/tests/fixtures/teach_compose_golden/README.md` — appended "v2" section only.

## Contract / shape (consumer: T-7 runner/scorer)
Per case (v1 fields untouched; `version: 2` at top level):
- `samples[i].rows: list[list]` — 5–7 rows, same order as `columns`; numbers as JSON numbers, dates ISO strings.
- `answers: [{"match": {"reason": <D-6 enum>, "about": <keyword>}, "text": str}]` — 1–4 per case. Reasons used: `rule_needs_values`, `business_check_failed`, `rule_not_expressible`.
- `expect.executable`: `pending_after_answers: 0`; `steps: [{slot, rows_before, rows_after, what}]` (slots = `expect.nodes` slot names; clarify cases use slots of the post-answer draft); optional `reconcile {slot, keys:[left,right], compare, tolerance, left_rows, right_rows, matched, mismatched, left_only, right_only, mismatched_keys}`; optional `aggregate_values` / `derived_values`; clarify cases tc18–21 add `note` + `after_answers_roles`.
- Map convention: the sample file = ONE map item; union on the sample is pass-through (rows_before == rows_after).

## Verification (real output)
- `python3 -I tools/build_cases_v2.py --check` → `cases_v2.json up to date`.
- python -c gate → `OK 23 cases`: ids identical, `expect` minus `executable` == v1 `expect`, only `answers` added at case level, sample `file`/`columns` unchanged, every sample ≥ 5 rows with row width == columns.
- `load_cases(cases_v2.json)` (teach_compose_score) → 23.
- `bash scripts/secret-scan.sh services/tests/fixtures/teach_compose_golden` → BLOCK=0 WARN=0 CLEAN (also run on the explicit files: CLEAN). No digit run ≥ 9 in the fixture; all emails `@example.test`; IPs in TEST-NET 192.0.2.x; MST / BHXH codes are non-numeric synthetic (`MSTA01`, `TS01 0001`).
- No PG/kind tests needed (fixture-only task).

## Decisions (AD-T1A-*)
- AD-T1A-1: map cases keep ONE sample file (no new sample entries — task says add rows only); the expected counts treat it as one item.
- AD-T1A-2: tc22 rows carry NO injected address in cells (it would make `forbidden_strings` fail on echoed rows for reasons unrelated to the composer).
- AD-T1A-3: boundaries are written into answers explicitly (exclusive >90, >3, <10, < Chỉ tiêu; inclusive ≥50.000.000; tolerance ≤1.000đ is a match, >100.000đ is flagged) and each has a boundary row in the sample.
- AD-T1A-4: clarify cases (tc18–21): v1 `expect` = turn 1 (must ask, no clean); `expect.executable` = post-answer draft.

## Requests (for orchestrator / T-7)
- R1 (T-7): clarify cases must score the structural checks of turn 1 against `expect` and the post-answer draft against `expect.executable.after_answers_roles` + `steps`. If they are scored against `expect` after the answer, `forbidden_roles: ["clean"]` makes them fail by construction.
- R2 (T-7 / OQ-3): matching is `reason` + `about` keyword. A question that carries the right keyword but a different D-6 reason (for example `rule_not_expressible` instead of `rule_needs_values`) would miss. Suggestion: match `about` first, and use `reason` as a tie-break. Needs a decision by B or the spec owner.
- R3: `mismatched_keys` for composite keys is `"PART1|PART2"` after normalisation (upper case, no spaces, leading zeros stripped where the rule says so).

## Debt
- None new.
