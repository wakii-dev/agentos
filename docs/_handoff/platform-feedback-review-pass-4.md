# Feedback intake, pass-3 fixes: human-only triage and a closed `context` schema (#1809)

Pass 4 checks fix pass 3. The orchestrator changed approach (G4.3.6): service principals are now refused on every triage and viewer route, whatever scopes they carry, and the scope provisioner, runbook and tests are deleted. `context` is now a closed schema that matches `collectContext()`, and anything else returns 422. The FE added the reply-form kill-switch tests. All five pass-3 findings are fixed: 1, 2 and 4 have tests that go red on revert, and 3 and 5 are in the spec. The schema's keys and types match what the real client sends. The size and encoding checks that run before it still reject some real submissions.

Watch for: two cases reject a real report. First, `validate_context` measures the 64 KiB cap on a Python re-encoding that adds a space after every `:` and `,`. A client context the browser trimmed to ≤ 65 536 compact bytes can measure about 200 bytes larger and get a 422 (confirmed, reproduced). Second, the FE clips strings by UTF-16 unit, which can leave a lone surrogate. That makes the same re-encode raise `UnicodeEncodeError`, which returns a 500 (confirmed, reproduced). In both cases the retry sends the same context and fails the same way.

**Verdict**: NEEDS_CHANGES

## High-level view

Triage is now human-only, and the gate tests hold even when `_allowed` is patched to grant every permission. The spec (AD-5, R-12, R-13, the diagram, the RLS paragraph, the API table, OQ-10 and OQ-11) and the contract all describe the same model. Removed-path references remain only in history rows and in two code comments that still say the router admits service principals.

The closed schema sits behind a byte check that measures something different from what the client measured. The client and `parse_context` both measure compact JSON. `store.validate_context` then re-measures with Python's default spaced separators, which adds about 6 bytes per console entry. That gap catches pages with many long console errors, which are exactly the pages users report from. Separately, the FE `clip()` can split an emoji's surrogate pair. The server then crashes on the re-encode before any typed error handling. Nothing ties the FE context type to the server allowlist, so a future FE key would become a silent 422 on every report.

<details>
<summary>Issues (5)</summary>

1. **[P2] Server re-measures context size with spaced JSON ⇒ 422 on real near-cap reports** (confirmed) — `store.validate_context` (`store.py:146-148`) checks `len(json.dumps(context, ensure_ascii=False).encode()) > 65536`. The client trims to compact `JSON.stringify` ≤ 65 536 (`diagnostics.ts:168`). A 32-entry console context at exactly 65 536 compact bytes re-encodes to 65 745 and returns 422 `context vượt quá 65536 byte`. Measure with `separators=(",", ":")`, or rely on the raw-bytes check `parse_context` already performs. Add a pytest that a compact context of exactly `MAX_CONTEXT_BYTES` passes. Also change the contract's `FeedbackCreateForm.context` `maxLength: 65536` (characters) to say the limit is in UTF-8 bytes.
2. **[P3] Lone UTF-16 surrogate in context ⇒ unhandled 500** (confirmed) — `clip()` (`diagnostics.ts:58`) slices by UTF-16 unit, so an emoji at position 2000 of a console message leaves `\ud83d`. The server then raises `UnicodeEncodeError` in `validate_context` (`store.py:147`). That is not a `FeedbackError`, so it becomes a 500 with no `agentos_feedback_rejected_total` count. Clip on a code-point boundary in the FE so the real client never sends one. On the server, map an unencodable context to 422 `FEEDBACK_INVALID`. Add a vitest and a pytest.
3. **[P3] No cross-check between the FE `FeedbackContext` type and the server's closed schema** (likely) — the server allowlist (`redaction.py` `CONTEXT_FIELDS`/`CONSOLE_ENTRY_FIELDS`) and `diagnostics.ts` `FeedbackContext` are maintained by hand. The contract still declares `context` as `type: object, additionalProperties: true`, and the pytest's "real client" sample is a hand-written literal. If the FE later adds a key (for example an error-boundary stack), every report becomes a 422 and no test fails. Either make the contract `context` schema closed so the generated TS type drives `FeedbackContext`, or add a shared JSON fixture asserted by both vitest (`collectContext()` keys ⊆ fixture) and pytest.
4. **[P3] Stale "service principals admitted" comments** (confirmed) — `services/api/permissions.py:338-339` ("triage = the AI team: admin-class + service principals (the router admits `kind=service` itself)") and `services/tests/test_rbac_matrix.py:228` still describe the removed path. Reword both to "admin-class humans; service principals refused in phase 1 (AD-5)".
5. **[P3] Spec status rows lag fix pass 3** (confirmed) — T-13 still says "fix pass 3 đang làm". In §Verification "Đã chạy", the FE row cites "fix pass 1 FE / 140 vitest" (fix pass 3 FE ran 149 tests in 10 files) and the guardrails row says "(fix pass 2)". R-7's acceptance column has no entry for the closed-schema tests (real client sample passes; outside ⇒ 422). Update these rows.

</details>

<details>
<summary>Details</summary>

### Pass-3 findings: status

Leftover-reference grep scope: contracts, the spec, both user guides, `infra/`, `docs/devops-deployment/`, the feedback backend, the FE and i18n. `TRIAGE_SCOPE`, the provisioner and the runbook appear only in Reviewer-Log history, and `git status` is clean under `infra/` and `docs/devops-deployment/`. Finding 2's PII-in-key and PII-as-number repros are now 422 cases in the parametrised test. Re-run here: pure pytest gives 82 passed + 1 deselected, and the only errors are the 84 known `pg_store` ones. Vitest for `components/feedback` + `MyFeedback` gives 131 passed. The PG route tests for service refusal and `note` ⇒ 422 are written but not run (known).

### Real client vs. closed schema

`FeedbackPanel` sends `buildCreateForm({ context })` with the object from `collectContext(pathname)` and nothing else. `buildCreateForm` sends that object as `JSON.stringify(context)`. The keys are exactly `url, route, timestamp, user_agent, viewport{w,h}, locale, app_build, console[{level, message, at}]`. `level` is only `error` or `warn`, `viewport` comes from `innerWidth/innerHeight` (integers), and `app_build` is a hashed entry file name or `"dev"`. So the schema itself rejects nothing the browser produces. The rejections come from the two checks that run before it:

```text
browser:  JSON.stringify(ctx)  ≤ 65 536 B   (console shifted until it fits)
api:      parse_context(raw)   ≤ 65 536 B   ✓ same measure
store:    json.dumps(ctx, ensure_ascii=False)  →  ", " / ": "  →  65 745 B  ✗ 422
          .encode("utf-8") on "\ud83d"        →  UnicodeEncodeError     ✗ 500
```

Reproduction: 32 console entries of ≤ 2000 chars, padded so the compact JSON is exactly 65 536 bytes. `parse_context` accepts it and `validate_context` rejects it. After the client's trim loop, the final size falls anywhere within one entry below the cap. With 2000-character messages, roughly one in ten near-cap reports hits the gap of about 200 bytes. That is likely when the console is full of long errors. `FeedbackButton` collects the context once when the panel opens, so pressing "Gửi" again sends the same bytes. The user keeps getting the generic submit error until they close the panel and something changes the console buffer.

The surrogate case needs a non-BMP character exactly at a clip boundary. The boundaries are `MAX_MESSAGE_CHARS * 2` before redaction and `MAX_MESSAGE_CHARS` after it, plus `MAX_FIELD_CHARS` on `url`, `route`, `user_agent` and `locale`. That is rare, but it surfaces as a 500 rather than a typed error. Even if the server re-encode were removed, PostgreSQL JSONB rejects `\ud83d`, so the FE clip is the place that guarantees the real client never sends one.

The contract's `FeedbackCreateForm.context` `maxLength: 65536` counts characters, while the server limit counts UTF-8 bytes. A Vietnamese-heavy context can therefore be valid per the contract and still get a 422 at the server.

### Schema drift guard

The closed schema turns any future FE addition into a total outage of the intake path for that client version, and no automated check links the two sides. The pass-3 pytest proves only that a literal written today passes. The contract still advertises an open object, so the generated TS types give the FE no signal either.

</details>

<details>
<summary>File map</summary>

Changed by fix pass 3:

- `services/api/routes_feedback.py`: `_is_triager` human-only, `require_viewer` refuses service first, `TRIAGE_SCOPE` removed.
- `services/runtime/feedback/redaction.py`: `validate_context_shape` (closed schema), `CONTEXT_FIELDS`, `CONSOLE_ENTRY_FIELDS`, `CONSOLE_LEVELS`, `MAX_VIEWPORT_PX`.
- `services/runtime/feedback/store.py`: `validate_context` calls the shape check, console count moved out, docstrings.
- `services/tests/test_feedback_store.py`, `test_feedback_api.py`: real-client sample, 29 schema-reject cases, service-refusal gates and routes.
- `services/ui-v2/src/pages/MyFeedback.test.tsx`: reply-form refetch 404/500 cases.
- `contracts/openapi/agentos-core.yaml`, `contracts/generated/{python,ts}`: operation and `context` descriptions.
- `docs/specs/platform-feedback.html`: R-7, R-12, R-13, AD-5, AD-8, OQ-10, OQ-11, diagram, RLS paragraph, API table, Changelog, Reviewer Log, §Verification, T-13.
- Deleted: `infra/keycloak/provision-feedback-triage-scope.py`, `docs/devops-deployment/feedback-triage-scope.md`, `services/tests/test_feedback_triage_scope_provision.py`. Reverted: `infra/keycloak/_optional_scope.py`.

Full diff: `git diff origin/ci` + untracked files in `tmp/wt-1809` (excluding `.venv`).

</details>
