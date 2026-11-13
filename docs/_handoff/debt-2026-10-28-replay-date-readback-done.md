# debt-2026-10-28 — replay date read-back (TD-0237) — done

Branch `fix/replay-date-readback` (off `origin/ci`), worktree `tmp/wt-replay-date-readback`. Not committed.

## TD-0237 — verdict: FIXED at the generic replay tier (unit-proven; real-portal proof pending)

**Root cause.** `services/runtime/replay/dates.py:153-155` (`_set_date_value`, pre-fix): after typing
each format candidate it read the field back and returned on `if committed.strip()`. Any non-empty
value counted as committed, so a picker that kept its pre-filled default date (typing rejected or
reverted) "passed". The caller `services/runtime/replay_engine.py:660-680` only fails loud on an
EMPTY read-back, so the step succeeded and Search/Download fetched the wrong date range. Test Run
and runtime both go through the same `replay()` (`browser_worker.py:268`), which is why both lanes
showed the bug.

**Fix (Validation component, `services/runtime/replay/dates.py` only).**
- `_readback_is_date(read_back, requested, typed_fmt)`: parses the read-back and compares it with
  the requested date, ignoring display format. It tries the format that was typed first (this
  settles dd/mm vs mm/dd), then the platform's existing parse order `_DATE_PARSE_FORMATS`
  (dd/mm first). A trailing time (`2026-06-30 00:00`) is ignored. A value that can't be parsed or
  is a different date does not match.
- `_set_date_value`: a candidate counts only if its read-back IS the requested date. On a mismatch
  it moves to the next candidate from the existing `_date_candidates` (prefer_fmt, raw value, ISO,
  dd/mm, dd-mm, yyyy/mm/dd). If every candidate reads back a wrong non-empty value, it clears the
  field and raises the new `DateReadbackMismatch(RuntimeError)`. Its message carries reason code
  `[date_readback_mismatch]`, the requested value and the values read back.
- Propagation: no engine change was needed (`replay_engine.py` is at its 732-LOC ceiling). The
  error is a `RuntimeError`, so the engine's generic step handler (`replay_engine.py:693-705`)
  marks the step failed, captures a screenshot, sets `failed_step_seq` and stops. It is deliberately
  not a `ValueError`, which the engine re-raises out of the loop. A failed `ReplayResult` already
  goes fail-loud in the browser worker (existing `test_browser_worker_replay_failloud.py`, green).
- Unchanged behaviour: an all-empty read-back still returns `("", None)`, and the caller's existing
  "ô vẫn trống" fail-loud handles it. A non-date free-text value on a `date_field` step keeps the
  non-empty rule because there is no date to compare. The `prefer_fmt` cache for range pickers is
  unchanged.

**Tests**: new file `services/tests/test_replay_date_readback.py`, 7 tests. It is a new file
because `test_replay_engine.py` is at 795/800 LOC.
- `test_prefilled_default_date_fails_loud_before_search`: picker keeps its default. The step fails
  at seq 3 with `date_readback_mismatch`, the Search step never runs, a screenshot is captured, and
  all 4 formats were tried.
- `test_requested_date_read_back_in_other_display_format_passes`: typed dd/mm, picker shows ISO, passes.
- `test_mismatch_then_second_format_matches_passes`: the raw value leaves the default; ISO then commits and passes.
- `test_set_date_value_raises_mismatch_and_clears_field`, `test_empty_read_back_keeps_existing_uncommitted_contract`,
  `test_free_text_value_keeps_non_empty_rule`, `test_readback_is_date_semantics`.
- Run (PG :5434 lock): `test_replay_date_readback.py + test_replay_engine.py + test_browser_worker_replay_failloud.py` → **50 passed**.
- **Red when reverted**: with only the semantic check reverted to the old `committed.strip()` rule
  → **3 failed, 4 passed**. The 3 failures are prefilled-default, mismatch-then-second-format and
  raises-mismatch. The other-display-format test and the contract guards pass on old code by
  design: they are no-regression guards. Fix restored, then re-run green.
- `ruff check` clean. Sizes: `dates.py` 233 (budget 500), new test 136 (budget 800); `replay_engine.py` untouched (732 = ceiling).

**Still needs kind browser-worker / CI portal proof** (not done here: no cluster or network allowed):
1. Re-run Test Run and runtime on the FRT portal with `date_from/date_to` that differ from the
   picker default (team session like `ts_a9a000eeb1a3`). Expected: the file contains only the
   requested dates, or the step fails with `[date_readback_mismatch]` and a screenshot. It must
   never silently download the default range.
2. Confirm the real Ant RangePicker read-back (`input_value` of each segment) parses with
   `_DATE_PARSE_FORMATS`. A portal that displays a non-numeric format (e.g. `30 Thg 6, 2026`) will
   now fail loud instead of passing. That is intended (degrade-to-resolvable), but if it happens a
   new display format must be added to `_DATE_PARSE_FORMATS`.
3. Not checked: whether `date_from/date_to` reach the step `value` through `_substitute`. The
   ledger fix text also mentions "bind runtime date params to the right target". This change makes
   any wrong binding fail loud, but it does not prove the binding itself is right. Item 1 covers it.

## Chrome extension replayer (`apps/cowork-extension/src/replay.ts:427-442`)
There is no date-specific logic and no read-back at all. An `input` step does click, then CDP
`Input.insertText`, then a change event, without clearing the field and without reading it back.
On a pre-filled date picker this can append to or keep the default without any signal. **It is a
different, larger defect** (needs CDP read-back plus date semantics in TS), so it was **not fixed**
here. Proposed new ledger row (P1, area cowork-extension): "Replay `input` steps in the extension
neither clear the field nor verify the read-back; date fields with a default can silently keep the
wrong date. Port the TD-0237 rule: clear, type, read back, compare as dates, fail loud."

## Ledger notes for the orchestrator
- **TD-0237** → `Done (<commit>; dates.py semantic read-back + DateReadbackMismatch; 7 unit tests, red-when-reverted 3/7; kind/CI portal proof pending — see TD-0238)`.
  If proof is required before Done: `In-progress (code merged, CI portal re-run pending)`.
- **Ledger error**: TD-0238 (Source + Mô tả + Status) cites `TD-0217`, which is an unrelated Done item; the TD-0237 row itself does not cite it (checked). The
  real blocker for TD-0238 is **TD-0237**. Fix the TD-0238 Source/Status/Fix text, e.g.
  "Deferred — chờ TD-0237 Done + CI re-run".
- TD-0238 stays open until the CI positive From–To E2E is run (item 1 above).
