# kb-faq-admin-restore — Stage 2 · agent `golden` (T-12 → R-1)

> 2026-10-22 · Owner KhoiPD@fpt.com · reads `kb-faq-admin-restore-stage-1-done.md` (commit 304ebeb)
> Status: T-12 code + own tests ✅ · exit gate **blocked on one test file outside my list** (§4).

## 1. Files

| File | LOC | Change |
|---|---|---|
| `services/runtime/ai/eval/kb_release_check_faq.py` | 92 (new) | step `faq-golden`, `FaqContext`, `grade()` |
| `services/runtime/ai/eval/kb_release_check.py` | 486 → 490 | import, `STEP_NAMES` + `_steps()` entry, `--faq-golden-run DIR`, `ctx = FaqContext(…)`, docstring "six steps" |
| `services/tests/test_kb_release_check_faq.py` | new | 18 tests |

`kb_release_check_steps.py` untouched (still 500/500): the run-dir field lives on
`FaqContext(Context)` (frozen dataclass subclass, default `None`) in the new module.

## 2. Contract

- Input: `--faq-golden-run DIR` (default `<evidence dir>/faq-golden`) → `DIR/scores.json` written by
  `kb_faq_golden_score` (stage-1 contract).
- Grading is re-derived: limits from the SHIPPED `thresholds.yaml: kb_faq_golden.gates` applied to
  `scores.overall` through the scorer's own `kb_faq_golden_score.gate_rows` (one rule); extra
  non-PASS rows the scorer recorded (e.g. `documents_scored`) are carried over. A run that its scorer
  called PASS under a looser file still FAILs here.
- PASS only when every row is PASS. FAIL on a miss, on NOT_CHECKABLE, on missing/unreadable
  `scores.json` — never SKIP unless the operator passes `--skip faq-golden`.
- Summary: step row in `summary.json` / `summary.md`; `details` = run, gate rows, embedding model,
  `kb.faq.*` variant values.

## 3. Tests — real output

```
$ AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
  .venv/bin/python -m pytest services/tests/test_kb_release_check_faq.py -n 0 -q
18 passed in 3.72s
$ … -m pytest services/tests/test_kb_release_check*.py -n 0 -q
FAILED services/tests/test_kb_release_check.py::test_main_exits_zero_when_every_step_passes
FAILED services/tests/test_kb_release_check.py::test_main_exits_one_and_names_the_failing_step
FAILED services/tests/test_kb_release_check.py::test_main_skip_does_not_block_the_release
3 failed, 75 passed in 16.67s
$ bash scripts/secret-scan.sh <my 3 files>  → CLEAN ;  ruff → All checks passed!
```
Covered: pass · each of the 7 gates missed ⇒ FAIL · shipped limits beat the scorer's verdict ·
NOT_CHECKABLE (metric absent / null) ⇒ FAIL · scorer's extra NOT_CHECKABLE row carried ·
missing scores ⇒ FAIL with remedy · unreadable scores ⇒ FAIL · registry pinned · release check exit 1
naming `faq-golden` · READY with a passing run at the default location.

## 4. Blocker — needs a 3-line edit in `services/tests/test_kb_release_check.py` (not my file)

The 3 reds are expected, not regressions of behaviour: that file's `_patch_all_steps` stubs only the
five old steps, so in its CLI tests the new (fail-loud) `faq-golden` step runs for real, finds no
scores and FAILs. Fix = stub the new step too; append inside `_patch_all_steps`, after the loop:

```python
    from services.runtime.ai.eval import kb_release_check_faq as faq_step
    monkeypatch.setattr(faq_step, "step_faq_golden", overrides.get(
        "step_faq_golden", lambda _ctx: _passing(faq_step.STEP_NAME)))
```
Verified on a temporary copy of the file (deleted afterwards): **48 passed** (all of
`test_kb_release_check.py`). With it the exit gate is 78/78.
(Alternative — making the step SKIP when no run is given — was rejected: the brief requires
fail-loud.)

## 5. Autonomous decisions

- AD-G9 step grades a pre-scored run instead of running the golden itself (tens of minutes of
  ingest + kb_derive; same split as the gate mode `--run`).
- AD-G10 `FaqContext` subclass instead of a field on `Context` (steps file at 500/500, AD-2).
- AD-G11 re-grade against the shipped thresholds, not the scorer's stored verdict.

## 6. TD / guide

No UI change, no guide text. No new TD.

## 7. Blocker resolved (coordinator approved `test_kb_release_check.py` for this change)

Applied the 3-line `_patch_all_steps` stub from §4 to `services/tests/test_kb_release_check.py`.

```
$ AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
  .venv/bin/python -m pytest services/tests/test_kb_release_check*.py -n 0 -q
78 passed in 17.22s
$ bash scripts/secret-scan.sh services/tests/test_kb_release_check.py → CLEAN ; ruff → All checks passed!
```
Exit gate ✅ (T-12 done).
