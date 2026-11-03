# Platform feedback — fix pass 4 (#1809, BE + FE)

Fixes all 5 findings of `docs/_handoff/platform-feedback-review-pass-4.md`. Not committed.

## Reproduce (G4.3.1)

Script run before the fix with `PYTHONPATH=. .venv/bin/python`: a context of 32 console entries × 1950 chars, padded to exactly 65 536 compact bytes.

| Case | Before | After |
|---|---|---|
| `parse_context(compact raw)` | ok | ok |
| `store.validate_context(same ctx)` | `FeedbackValidationError: context vượt quá 65536 byte` | ok |
| `validate_context({"url": "a\ud83d"})` | `UnicodeEncodeError` (route ⇒ 500) | `FeedbackValidationError` (422 `FEEDBACK_INVALID`) |

## Root cause and fix (one layer each)

| # | Root (layer, file) | Fix |
|---|---|---|
| 1 P2 | `store.validate_context` re-measured with Python's default `", "` / `": "`, which is a different measure from the client's `JSON.stringify` and from `parse_context`. | Measure compact JSON: `json.dumps(..., ensure_ascii=False, separators=(",", ":"))`. Contract `FeedbackCreateForm.context` now says the limit is 65536 UTF-8 bytes of the compact JSON. **Kept `maxLength: 65536`.** Every character is ≥ 1 UTF-8 byte, so the byte cap implies the character bound and the two cannot contradict. The description says it is only the implied upper bound. `make contracts-gen` was run and the generated TS and Python carry the new text. |
| 2 P3 | FE `clip()` (`diagnostics.ts`) sliced by UTF-16 unit. Server: a bare `.encode("utf-8")` raised `UnicodeEncodeError`, which is not a `FeedbackError`. | FE: `clip()` (now exported) drops a high surrogate just before the cut. It is the only clip site in the feedback modules: `redact.ts` does not clip, and `feedbackFiles.ts` `slice` is an extension lookup. Server: one helper `feedback.utf8_bytes(text, field)` maps `UnicodeEncodeError` to `FeedbackValidationError`. It is used by both `_feedback_forms.parse_context` (raw lone surrogate) and `store.validate_context` (escaped `\ud83d`, which `json.loads` decodes). |
| 3 P3 | FE `FeedbackContext` and server `CONTEXT_FIELDS` / `CONSOLE_ENTRY_FIELDS` were hand-maintained separately. The pytest sample was a literal. | Shared fixture `services/ui-v2/src/components/feedback/__fixtures__/feedback-context.sample.json`: all 8 keys, 2 console entries, no PII (example domain, generic messages). Vitest checks that the keys of `collectContext()`, of `viewport` and of each console entry equal the fixture's. Pytest loads the file by repo-relative path and replaces the literal `CLIENT_CONTEXT`. It asserts `set(fixture) == CONTEXT_FIELDS`, that console keys equal `CONSOLE_ENTRY_FIELDS`, that `validate_context` passes, and that redaction leaves it unchanged. |
| 4 P3 | Stale comments. | `permissions.py` (feedback block) and `test_rbac_matrix.py` (feedback rows) now say "admin-class humans; service principals refused in phase 1 (AD-5)". |
| 5 P3 | Spec lag. | `docs/specs/platform-feedback.html`: Changelog row, R-7 acceptance (closed schema + fixture, exact cap, surrogate), T-13, §Verification (now "tới fix pass 4": pytest 88, FE 153/10 files, guardrails re-run in fix passes 3–4, revert tables incl. pass 4), Reviewer Log "Pass 5 — 2026-11-03". HTML parse: 0 mismatched or unclosed tags. |

## Files changed

- `services/runtime/feedback/__init__.py`: `utf8_bytes` + `__all__`.
- `services/runtime/feedback/store.py`: `validate_context` (compact measure, `utf8_bytes`, docstring).
- `services/api/_feedback_forms.py`: `parse_context` uses `utf8_bytes`.
- `services/api/permissions.py`, `services/tests/test_rbac_matrix.py`: comments only.
- `services/tests/test_feedback_store.py`: fixture load, `test_the_shared_fixture_is_the_server_schema`, `test_a_compact_context_of_exactly_the_cap_passes_and_one_byte_more_is_a_422`, `test_a_lone_surrogate_in_the_context_is_a_422_not_a_500` (3 params).
- `services/ui-v2/src/components/feedback/diagnostics.ts`: `clip()`.
- `services/ui-v2/src/components/feedback/diagnostics.test.ts`: 3 clip tests + 1 fixture test.
- `services/ui-v2/src/components/feedback/__fixtures__/feedback-context.sample.json` (new).
- `contracts/openapi/agentos-core.yaml`, `contracts/generated/{ts/openapi.ts,python/openapi_models.py}`: `context` description.
- `docs/specs/platform-feedback.html`, this file.

## Verification (verbatim tails)

| Command | Result |
|---|---|
| `.venv/bin/ruff check` on the 6 changed .py files | `All checks passed!` |
| `PYTHONPATH=. .venv/bin/python -m pytest --noconftest -o addopts='' -q services/tests/test_feedback_store.py services/tests/test_feedback_api.py` | `88 passed, 1 warning, 84 errors in 6.86s`. 0 failed. The 84 errors are the known `pg_store` / PG fixtures. |
| `cd services/ui-v2 && npx vitest run src/components/feedback src/pages/MyFeedback.test.tsx src/lib/feedbackApi.test.ts` | `Test Files  10 passed (10)` · `Tests  153 passed (153)` |
| `npm run check:fe` | exit 0 (`tsc --noEmit`, `tsc -p tsconfig.e2e.json`) |
| `bash scripts/lint-guardrails.sh \| tail -1` | `PASSED WITH WARNINGS: 333 warning(s)` (exit 0) |
| `make contracts-gen`, then `make contracts-check` with `GIT_INDEX_FILE=<copy of real index>` + `git add` yaml and generated files | `[contracts/check] OK — contracts and generated clients are in sync.` Real index md5 is the same before and after. The temp index was deleted. |
| `bash scripts/secret-scan.sh <14 changed files incl. fixture, spec, this file>` | `BLOCK=0  WARN=0  INFO=0` `CLEAN` (exit 0) |

## Revert-red (G4.3.4)

| Revert | Test | Result |
|---|---|---|
| 1: `validate_context` back to `json.dumps(context, ensure_ascii=False)` | `-k exactly_the_cap` | `1 failed` |
| 2a: store back to `encoded.encode("utf-8")` | `-k surrogate` | `3 failed` (`store.py:152: UnicodeEncodeError`) |
| 2b: `parse_context` back to `raw.encode("utf-8")` | `-k surrogate` | `3 failed` (`_feedback_forms.py:57: UnicodeEncodeError`) |
| 2 FE: `clip()` back to plain `slice(0, max)` | `diagnostics.test.ts` | 3 clip tests ×, `Failed Tests 3` |
| 3 BE: fixture gains a key `"stack"` | `-k 'fixture or real_client'` | `2 failed` |
| 3 FE: `collectContext()` gains a key `stack` | `diagnostics.test.ts` | `Tests  2 failed \| 13 passed (15)` (fixture test + existing shape test) |

All restored. After restore: pytest `6 passed` on the targeted set and vitest `15 passed`.

## Not done / open

- PG route tests (`scripts/test-eks.sh`) were not run because the EKS context is unreachable (known). T-12 E2E has not been run.
- ~~Residual: a lone surrogate already present in the *source* string survives `clip()`.~~ **Closed by the orchestrator after this pass**: `clip()` now replaces lone surrogates with U+FFFD (regex `LONE_SURROGATE`) before cutting, so the real client never sends one; the server 422 remains as defence in depth. Vitest count is now 154 / 10 files.
