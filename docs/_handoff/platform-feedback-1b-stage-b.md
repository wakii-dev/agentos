# platform-feedback 1b — Agent B (T-16, R-17 / AD-31)

GitLab #1819. Not committed. Files (only these):

- `services/runtime/feedback/redaction.py` — `SAFE_ID_PREFIXES`, `SAFE_ID`, `PATH_FIELDS`, `_shield_ids` / `_unshield_ids`, used by `redact_context` for `url` / `route`.
- `services/ui-v2/src/components/feedback/redact.ts` — the same rule inside `redactUrl` (exports `SAFE_ID`, `SAFE_ID_PREFIXES`).
- `services/ui-v2/src/components/feedback/redact.test.ts` — new `describe("redactUrl — id hệ thống trong path (R-17)")`.
- `services/tests/test_feedback_redaction_paths.py` — new, pure (no PG).

## G4.3 record

- Reproduce (before fix): `redact_context({"route": "/runs/550e8400-e29b-41d4-a716-446655440000"})` ⇒ `/runs/550e8400-e29b-41d4-a716-«CCCD_1»`. The client masked phone shapes inside hex ids too: `wf_<0[35789]+8 digits>ab` and a UUID group `a<phone>b` matched `PHONE_VN_RE`.
- Root cause: the server redactor's CCCD rule `\b\d{12}\b` treats `-` as a word boundary, and the client's phone rule only looks at the characters next to the digits. Neither knows what a path segment is. Nothing caught this because no test covered real id shapes in `url` / `route`.
- Fix tier: the domain (AD-31). The shared redactor is unchanged.

## Rule

A path segment is kept verbatim only if it fully matches `SAFE_ID`. Matching ignores case. There are two allowed shapes, and both must contain at least one letter `a-f`:

- a UUID, `8-4-4-4-12` hex;
- a known prefix + `_` + 6–64 hex characters. Prefixes: `run wf wfv sess fb fba fbe appr skl wk conv rec`.

I built the prefix list by grepping the id formats the runtime generates (`f"<p>_{uuid4().hex…}"`, `"wk_" + hex`, `conv_` + 12 hex) and checking them against the `:id` params in the ui-v2 routes. Two changes from the brief: `skill` → `skl` (no `skill_` ids are generated), and `wfv` was added.

What is still masked:

- Scheme, host, every other segment, the query and the fragment go through the same policy as before.
- Bare numeric segments (`/runs/<10 digits>`) are masked on purpose: they look exactly like an MST or CCCD.
- The "at least one letter" rule means all-digit ids such as `run_<12 digits>` or `00000000-0000-0000-0000-<12 digits>` are still masked. Today the redactor masks `run_<12 digits>` as PHONE, so keeping it would have been a regression. Cost: about 0.35% of real 12-hex ids that happen to be all digits get masked (fails safe).
- `abc_<phone>` has an unknown prefix, so the whole segment is free text and gets masked (`abc_«PHONE_NUMBER_n»` on the server, `abc_[redacted]` on the client).

How shielding works:

1. Each safe segment is replaced with one private-use character (U+E000+i). I checked that no redactor or regex rule touches these characters.
2. The whole string is redacted in the same single call as before, so cross-segment context is not lost.
3. The placeholders are swapped back.

Why this approach: the id text never reaches the redactor, so it cannot be masked twice, and nothing outside the id is passed through. If the input already contains any private-use character, the string is redacted without shielding (the old behaviour), so nobody can forge a placeholder.

Accepted residual risk: a crafted UUID-shaped segment that contains at least one hex letter and a 12-digit last group is kept. This is what R-17 / OQ-10 asked for. A safe id can only contain hex, `-` and `_`, so it cannot carry an email address or a name.

Path split: I used the RFC 3986 appendix-B regex on both server and client instead of `urllib.parse`. The two tiers then use the same expression, and the server has no `ValueError` path. The client already avoids `URL` parsing so that invalid strings are still masked.

Client note: `redact.ts` does not mask bare 10/12-digit numbers at all; it only masks phone, email, JWT, Bearer and headers. The server is the layer that masks CCCD/MST.

Shared fixture `__fixtures__/feedback-context.sample.json` is unchanged: `wf_0a1b2c3d` is a safe id and was not masked before either.

## Verification (verbatim results)

- `ruff check` on the two .py files: `All checks passed!`
- `PYTHONPATH=. .venv/bin/python -m pytest --noconftest -o addopts='' -q services/tests/test_feedback_redaction_paths.py services/tests/test_feedback_store.py`: `97 passed, 20 errors`. All 20 errors are in `test_feedback_store.py` and are caused by the missing `postgresql` fixture (no PG). 0 failed. The new file alone: `19 passed`.
- `npx vitest run src/components/feedback/redact.test.ts src/components/feedback/diagnostics.test.ts`: `Test Files 2 passed (2) / Tests 47 passed (47)`.
- `npx eslint src/components/feedback/redact.ts` (plus the test file): clean. `npx tsc --noEmit -p tsconfig.json`: clean.
- `bash scripts/secret-scan.sh <4 files>`: `BLOCK=0 WARN=0 INFO=0 CLEAN`. All fake PII in the tests is built by concatenation.
- Red-on-revert check (I temporarily made `_shield_ids` / `shieldIds` return the input unchanged):
  - Server: `5 failed, 14 passed` (UUID route, UUID upper-case, URL with host and query, email-next-to-id, other-fields).
  - Client: `1 failed | 30 passed` (`không che SĐT nằm trong id hex`).
  - Both files were restored afterwards.

Not run: PG-backed store tests, full `npm run test`, `make contracts-check`.
