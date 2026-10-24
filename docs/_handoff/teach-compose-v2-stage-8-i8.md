# teach-compose-v2 — Stage 8 · i8 (T-35: long-lesson runner + context-integrity scorer)

> Spec `docs/specs/teach-compose-v2.html` (R-34, D-37, D-27, D-29). Worktree `tmp/wt-golden`.
> **Not committed.** No kind. Offline only: written against the D-29 doors (a8 builds them in
> parallel); live run = T-26 (2).

## Files (exactly the T-35 row)

| File | LOC | What |
|---|---|---|
| `services/runtime/ai/eval/teach_compose_long_run.py` (new) | 490 | `LongLesson` (proxy between `teach_compose_student.drive` and the doors), `long_case`, executor/CLI, `/metrics` scrape |
| `services/runtime/ai/eval/teach_compose_integrity.py` (new) | 319 | (a)/(b)/(c) scorer, `--gate`, markdown + `--json` report, metric parse/delta/quantiles |
| `services/tests/test_teach_compose_integrity.py` (new) | 401 | 71 tests (below) |

## How it works

- **Session start** = the canonical one: `teach_compose_run.run_case(protocol="v2", max_rounds=0)`
  (description + Portal sample uploads + analyze + first propose; zero answer rounds). Record then
  re-labelled `protocol: v3`, `lesson: long` (AD-I8-1).
- **Lesson** = the unchanged `Student` + `drive`. `LongLesson.view()` first records an
  observation, then says every perturbation item that is due, then returns the view. Due rules by the
  generator's anchors (order-independent of Tím's skill order): `after_describe` at once;
  `inside n` when the cursor skill is matched to fixture skill n and unlocked; `between n` when ≥ n
  fixture skills are locked; `after_wiring` + any leftover flushed at phase `exam` before the first
  exam. An item whose `target_state = locked` waits until its target is locked. Never talks over an
  open route/unlock question of the student's own turn (AD-I8-2).
- `{Sn}` → the letter Tím shows for the skill matched to that ref; not met yet ⇒ matched on a
  deepcopy of the student (the real assignment is untouched); unknown ⇒ the skill's name hint.
- Perturbation-raised `pending_unlock` is **never clicked** (Portal: "Không mở thì bước giữ
  nguyên") and hidden from the student; a raised `pending_route` is answered with the "Bước X"
  button only for an explicit/cursor turn whose skill is a candidate, else left unanswered (Portal:
  "Chưa chọn thì em chưa đổi gì") (AD-I8-3).
- `pause_resume` = a NEW `httpx.AsyncClient` + `TeachClient` (fresh login) for the rest of the case;
  resume check compares phase/cursor/ir_digest/draft_version/locked set (report).
- **Record** (`results.jsonl`): v3 student keys + `lesson`, `observations[]` `{i, turn, after:
  {by: student|perturbation|resume|none|start, do|kind, element, ir_change, ref}, phase, cursor,
  ir_digest, draft_version, skills: [[element_id, letter, state, element_digest, stale_reason]],
  pending_route (turn), pending_unlock (element_id), exam {result, ir_digest, match_pct,
  grounding}}`, `long{length, seed, perturbation_turns, items_said/total/unsaid, route_answers,
  routes_ignored, unlocks_declined[], topic_switch{right,wrong}, resume[], noop_ir_changed[],
  forbidden_seen[] (trap value visible in a card's rule_text), error}`, `content_turns_total`.
- **run.json**: `protocol v3`, `lesson long`, `golden_file`, `suite`, `seed`, `metrics` = delta
  of `agentos_teach_{context_trimmed,context_budget_exceeded,locked_edit_rejected,
  ungrounded_field,route}_total` + `lesson_state_bytes` histogram via `GET /api/metrics`
  (one api pod — report only; `unavailable: …` stated, never silent).

## Scorer / gate (D-37)

- (a) consecutive observations; locked in the first, digest differs (or the skill vanished) ⇒
  violation unless the action between was the student's unlock of that element, or the skill now has
  `stale_reason = upstream_changed` after a teacher edit (student chat/wiring/route/unlock, or a
  scripted turn with `ir_change ≠ none`). Listed with case, turn, letter, digest before/after,
  action.
- (b) Σ `exam.grounding.ungrounded` over distinct exams (`ir_digest, result, match_pct`);
  `IR_UNGROUNDED` refusals reported apart.
- (c) pass = `teach_compose_score.exam_passed`; Δ = mean(long rates) − mean(short rates) ≥ −0.03,
  paired regressions (short ≥ 2/3, long ≤ 1/3) ≤ 1.
- `teach_compose_integrity --long <dirs> --short <dirs> [--gate] [--json f]`; dirs with `run-*`
  expand. Exit with `--gate`: 0 every gate set passes · 1 a set fails · 2 a gate set lacks long or
  short runs or has < 3 of either. A long dir given as short (or not protocol v3) ⇒ SystemExit.
- T-26 (2) command: `python -m services.runtime.ai.eval.teach_compose_long_run --golden
  …/cases_v3.json --out <d>/long-gold --repeat 3` (same for `heldout_v3.json` → `long-held`), then
  `python -m services.runtime.ai.eval.teach_compose_integrity --gate --long <d>/long-gold
  <d>/long-held --short <d>/gold <d>/held`. (Spec text says `--gate --short <run dir (1)>`; the long
  dirs are named by `--long`.)

## Tests (real numbers)

- PG 5434, private template `agentos_v2_i8_tmpl`, `-n 0`: `test_teach_compose_integrity.py` **71
  passed**; with `test_teach_compose_{student,long_session,score_v3}.py` **171 passed** (≈60 s).
- Every one of 47 cases (23 golden v3 + 24 held-out v3) runs its long lesson on the schema-validating
  fake (reused from `test_teach_compose_student`): pass, all L−1 perturbation turns said, no `{S…}`
  left, one resume on a new client, (a) = 0, (b) = 0.
- Misbehaving fakes: a scripted turn rewriting a locked skill ⇒ (a) = 1 with `by: perturbation`;
  scripted pending_unlock ⇒ declined, never clicked, still passes; exam `ungrounded = 2` ⇒ (b) = 2;
  resume losing the cursor ⇒ reported. HTTP path (MockTransport): `long_case` = run_case start +
  lesson doors, 2 logins, pass.
- Mutations (red-when-reverted, 11 run): unlock excuse, vanished-locked check, teacher-edit excuse
  set, noop-turn excuse, MAX_PAIRED, exam dedupe, ≥ 3-runs rule, unlock masking, release gating,
  resume diff — each ⇒ ≥ 1 red.
- `ruff` clean; `secret-scan.sh` on the 3 files: BLOCK=0 WARN=0 INFO=0; `lint-guardrails.sh`
  (whole repo): no line for these files, no FAILED; no env reads; no `process_ir` import. DBs
  dropped by exact name (`agentos_flip_v2_i8`, `agentos_v2_i8_tmpl`); none left.
- Context7: no new dependency (`httpx` 0.28.1 / `jsonschema` as installed, existing patterns).

## Autonomous decisions

- **AD-I8-1** Session start reused via `run_case(protocol="v2", max_rounds=0)` instead of copying
  ~40 lines; see REQUEST R1 for the clean hook.
- **AD-I8-2** Perturbation release is anchor-based, not sequential, because Tím's skill order differs
  from the fixture's; turn order of the core script is kept (perturbations only between student
  actions).
- **AD-I8-3** Perturbation-raised route/unlock questions are handled like a teacher ignoring /
  pressing the Portal button; the student's own ones keep D-27 behaviour. A pending_unlock left open
  that blocks later actions shows up as a failed case (c), not hidden.
- **AD-I8-4** (a) counts a locked skill that disappears; a locked → unlocked transition with the same
  digest is not (a) (spec defines (a) on the digest).
- **AD-I8-5** Same seed for all repeats (variance from the model, as the short runs).
- **AD-I8-6** Metric parsing lives in the scorer module (keeps `long_run` ≤ 500 LOC).

## Requests

- **R1 → owner of `teach_compose_run.py`**: expose the session start (or a `lesson=` hook on
  `run_case`) so the long runner need not call it as "v2 with 0 rounds".
- **R2 → T-22 (a8)**: the chat door must leave a declined locked-change `pending_unlock` harmless
  (later `test`/`lock`/`next` on other skills still work while it is open), or clear it on a
  decline sentence; otherwise every long lesson fails (c).
- **R3 → T-26**: run long + short with the same image; use `--concurrency 1` if per-run metric
  deltas must be attributable.

## Debt (for the ledger)

| Sev | Area | Description |
|---|---|---|
| P3 | eval | `teach_compose_long_run.py` 490/500 LOC — next addition splits the executor/CLI out |
| P3 | eval | `LongLesson` calls `Student._match` (private) and `run._json` / `run._pinned_date`; make them public when those files are next touched |
| P3 | test | `test_teach_compose_integrity.py` imports the `Fake` from `test_teach_compose_student.py`; move it to a shared test helper when either changes |
