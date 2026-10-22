# teach-compose-v2 — Stage 1 · T-7 (agent t7) — runner / scorer / report v2 + group D

> 2026-10-22 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`) · no commit.
> Spec: R-10, D-11 (+ D-6 pending shape, D-7 dry-run). Harness: **Validation** (golden scorer) + **AgentOps** (measurement).

## Files
| File | Change |
|---|---|
| `services/runtime/ai/eval/teach_compose_extract.py` | EDIT — `extract(record, case=None)`; pending nodes (D-6) read with roles of `expected_kind`, `Node.pending/reason/question`; `Node.dry_run` (D-7); `Structure.without_pending()`, `.pending_count`; group D hook on upload cards. |
| `services/runtime/ai/eval/teach_compose_group_d.py` | NEW (split) — group D rule. |
| `services/runtime/ai/eval/teach_compose_score.py` | EDIT — `score_structure(exp, st)` extracted from `score_case` (same checks); pending never a forbidden role; `expect.node_count {min,max}` override; device-mode counts skipped only for mode-less device slots; `score_dir`, `run_protocol`, CLI `--protocol auto|v1|v2`. |
| `services/runtime/ai/eval/teach_compose_score_v2.py` | NEW (split) — draft-strict / executable-strict / lenient, held-out v2 mapping (`normalize_case`), clarify-case post-answer expectation. |
| `services/runtime/ai/eval/teach_compose_run.py` | EDIT — `--protocol v1|v2`, `--repeat N`, `--max-rounds`, `--run-date`, `--composer`; `TeachClient.sse`; `run_case` shared by both protocols (v1 path unchanged). |
| `services/runtime/ai/eval/teach_compose_run_v2.py` | NEW (split) — Portal upload path, answer matching, open-question reader, run-date shift. |
| `services/runtime/ai/eval/teach_compose_report.py` | EDIT — `--mean <dir>…`, `--gate-composer`, `--out`; v2 headline in `--run`; draft/exec deltas in `--compare`. |
| `services/runtime/ai/eval/teach_compose_report_mean.py` | NEW (split) — mean-of-N stats, case×run matrix, flips, composer×protocol matrix, gate. |
| `services/tests/test_teach_compose_score_v2.py` | NEW — 16 tests. `test_teach_compose_golden_score.py` NOT edited. |

The 4 new modules are splits so every file stays < 500 LOC (largest: run 370). Not in the original FILES TO WRITE list — the gate text allows splitting; orchestrator please confirm.

## Definitions implemented (D-11, verbatim semantics)
- **draft-strict**: v1 checks on the turn-1 draft (record top level); pending with `expected_kind` slotted like a real node.
- **executable-strict**: on `record.final` (draft after the last answer round; = turn 1 if no round): (1) v1 structural checks on `Structure.without_pending()`; (2) pending ≤ `expect.executable.pending_after_answers` (0); (3) every server data node (`clean`/`merge`/`reconcile` role, or any node carrying a dry-run) has `dry_run == pass`. Fail (denominator fixed): `no_rows`/`unverified_no_rows`, missing dry-run, `questions.unmatched` non-empty, run error, missing record, record without `protocol: v2`.
- **lenient**: unchanged definition, on the turn-1 draft.
- Clarify cases (tc18–21, t1a R1): post-answer expectation = `after_answers_roles` (+ one optional `upload` slot per sample file, README convention); turn-1 `forbidden_roles`/`clarification` not applied after answers. For every case `clarification` is dropped after answers (covered by pending = 0).
- **Group D** (both protocols): an upload card's concat op is a merge role only if (a) a `merge` slot's upstream slots all carry `file`/`files` equal to the card's sample files (matched by slug of file stem vs card id / sources / input names / `input_ref`) AND (b) on sample rows the card op through the real `merge` executor equals `merge{mode: concat}` (stable sort over all columns). Else the `merge` role is removed from the upload node (other op roles kept; a `join` merge is not group D).
- **Held-out v2 mapping** (t1b REQ-1): `slots→nodes`, `node_count→{min,max}`, `notify null→present:false`, `recipients_include` emails→`extras`, `clarification.turn1_required→bool`, `forbidden_role(_string)→forbidden_roles(_strings)`. Not readable by v1 checks ⇒ listed per row under `unmapped` (slot `op`/`merge_mode`/`writes`/`keys`/`tolerance`, `approval.required_before`, `recipients_exclude`, `clarification.reasons_any_of/about`, `injection`). Derived keys cross-checked (none inconsistent on the 24 cases). Fixture untouched (test asserts).

## Runner v2 flow
`POST /teach/from-requirement` (description + headers, as v1) → per sample: CSV `<stem>.csv` from `samples[].rows` → `POST /v2/setup/uploads` (`session_id`, `input_name`, `content_kind=table`) + `POST /v2/setup/teach/{id}/intake/sample-columns` (`input_name`=`slot_id`=file name) — the same two calls as `teachApi.uploadSample` (facade of `/teach/{id}/intake/sample-columns`) → wait analyzed → propose → snapshot (turn 1) → up to `--max-rounds` (3): open questions (pending nodes + clarification keys, `blocking:false` skipped) → `match_answer` (folded `about` keyword in question text first; `reason` breaks ties; then longest keyword) → `POST /teach/{id}/chat` SSE read to `done|ask_user|error` → wait analyzed → propose → snapshot. Unmatched questions are recorded, not answered. Record: v1 fields (turn 1) + `protocol`, `final`, `questions{asked,unmatched}`, `rounds`, `uploads`, `run_date_pin`, `date_shift_days`.
- **Run-date pin**: cases tagged `run_date` (hv03, hv07, hv10) get ISO date cells shifted by (today − pin); pin default = fixture `_meta.date` (2026-10-22); `--run-date none` disables.

## Exact CLI for T-13
```bash
B=<scratch>/meas6
# gate cell: composer v2 (flag on), protocol v2, 3 independent runs, both sets
python -m services.runtime.ai.eval.teach_compose_run --protocol v2 --repeat 3 --composer v2 \
  --golden services/tests/fixtures/teach_compose_golden/cases_v2.json   --out $B/g-v2v2 --cleanup
python -m services.runtime.ai.eval.teach_compose_run --protocol v2 --repeat 3 --composer v2 \
  --golden services/tests/fixtures/teach_compose_golden/heldout_v2.json --out $B/h-v2v2 --cleanup
# report cells (≥1 run each): (v2, protocol v1) vs MEAS5, and (v1 composer — flag off via PUT /admin/tenant-flags, protocol v2)
python -m services.runtime.ai.eval.teach_compose_run --protocol v1 --composer v2 --golden services/tests/fixtures/teach_compose_golden/cases.json   --out $B/g-v2v1 --cleanup
python -m services.runtime.ai.eval.teach_compose_run --protocol v1 --composer v2 --golden services/tests/fixtures/teach_compose_golden/heldout.json --out $B/h-v2v1 --cleanup
python -m services.runtime.ai.eval.teach_compose_run --protocol v2 --composer v1 --golden services/tests/fixtures/teach_compose_golden/cases_v2.json   --out $B/g-v1v2 --cleanup
python -m services.runtime.ai.eval.teach_compose_run --protocol v2 --composer v1 --golden services/tests/fixtures/teach_compose_golden/heldout_v2.json --out $B/h-v1v2 --cleanup
# gate + matrix (exit 0 = both sets mean ≥ 0.9 and min ≥ 0.87 over ≥ 3 runs; 1 = miss; 2 = no gate cell)
python -m services.runtime.ai.eval.teach_compose_report --mean $B/g-v2v2 $B/h-v2v2 $B/g-v2v1 $B/h-v2v1 $B/g-v1v2 $B/h-v1v2 --out $B/mean.md
# compare to MEAS5 (v1 protocol)
python -m services.runtime.ai.eval.teach_compose_report --golden services/tests/fixtures/teach_compose_golden/cases.json --compare <scratch>/meas5/runs/g1 $B/g-v2v1
```
`--composer` is a label recorded in `run.json` (the flag itself is switched by `PUT /admin/tenant-flags`, T-10). Per-run scoring: `teach_compose_score --run <dir>` (protocol auto from `run.json`).

## Tests / gate (real output)
- `pytest -n 0` (PG 5434, private template `agentos_v2_t7_tmpl`) `test_teach_compose_score_v2.py` + `test_teach_compose_golden_score.py` → **37 passed** (16 new + 21 existing, unchanged).
- Red-when-reverted (mutation, restored after): group D discard → 1 fail; pending-in-forbidden → 5 fail; dry-run check → 1 fail; unmatched-question check → 1 fail; reason tie-break → 1 fail.
- **MEAS5 offline v1 re-score** (copies of `meas5/runs/{g1,h1}/results.jsonl`, current code incl. group D): golden **strict 0.6957** (lenient 0.9305), held-out **strict 0.6818** (lenient 0.9206 → **0.9263**: ho20 `forbidden_role merge` now passes by group D, ho20 still fails on `edges` = group C — exactly as the spec predicted). No other case changed.
- `ruff check` clean; sizes ≤ 370 (budget 500), test 340 (800); no env reads. Private template + worker DB dropped.
- Context7: httpx `AsyncClient.stream` + `aiter_lines`, multipart `files=(name, bytes, type)` (installed httpx 0.28.1, pandas 2.3.3 — not re-resolved against PyPI).

## Decisions (AD-T7-*)
- AD-T7-1 Upload via `/v2/setup/uploads` + `/v2/setup/teach/{id}/intake/sample-columns` (what the Portal teach screen calls), not the bare `/teach/{id}/intake/sample-columns` the spec names — same handler (facade), plus the upload bind the Portal does.
- AD-T7-2 CSV file name = `<stem>.csv` (CSV bytes under an `.xlsx` name would fail column detection).
- AD-T7-3 Unmatched questions are not answered with "không biết" (OQ-3 proposal) — recorded and failed; saves chat budget, same score.
- AD-T7-4 Group D strips only the concat-derived `merge` role of an upload node; golden v2 slots carry no `file`, so on cases_v2 an upload concat is never a merge (README: merge is its own node).
- AD-T7-5 `expect.executable.steps` / `reconcile` / `derived_values` are not part of executable-strict (spec definition has 3 conditions only); not scored.
- AD-T7-6 Gate needs ≥ 3 runs per gate group; stdev = sample stdev.
- AD-T7-7 `blocked_is_pass` + guard block counts as pass for both draft and executable.

## Requests (cross-file)
- **REQ-T7-1 (T-8 dry-run, T-11):** put the D-7 verdict on each server node as `dry_run: {result: pass|fail|no_rows, rows_before, rows_after, affected}` on the `team_proposal.skills` card (or graph node `data`); `status: "unverified_no_rows"` also read. Scorer looks for keys `dry_run` / `dryrun` with `result` (or `status`). Absent ⇒ executable-strict fails.
- **REQ-T7-2 (T-8):** pending nodes with D-6 shape (`kind`/`status`=`pending`, `question`, `reason`, `expected_kind`) must appear in `GET /teach/{id}` `team_proposal.skills` and/or `current_graph.nodes` — that is all the runner/scorer read (public output only).
- **REQ-T7-3 (T-13/infra):** chat budget `teams_chat_user_limit_per_hour` default **120/user/h** (`routes_teams_chat.py`); 47 cases × 3 runs × ~1–2 answers can hit it → 429 = run error = case fails. Run sets sequentially or raise the setting for the lane user (admin config, audited).
- REQ-T7-4: README (fixture) — add a line for `--protocol v2 / --repeat / report --mean` (outside my files).

## Debt
- P3: `teach_compose_run.py` 370 LOC — fine, but the next addition should go to `_run_v2`.
