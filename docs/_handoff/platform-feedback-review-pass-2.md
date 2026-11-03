# Feedback intake, pass-1 fixes: contact-only redaction, scoped service triage, list summaries (#1809)

Pass 2 checks the fixes for the 10 pass-1 findings. The backend added a generic `RedactionPolicy.mask_names` switch to the shared redactor and stopped redacting six client-generated context fields. It now requires a `feedback.triage` client scope on service tokens, checks triage before the reporter gate, applies one closed rule to both reply doors, records partial-upload orphans, and returns `FeedbackSummary` (no `context`) from list endpoints. The FE now installs diagnostics only while settings succeed, cancels a late-resolving recording after unmount, and reads `max_reply` from settings. All 10 findings are fixed in code and each has a test. The pure backend tests (43), the redactor regression suites (201) and the feedback vitest suites (140) pass when re-run here. The PG tests for findings 3 and 9, and the PG halves of 1, 2, 4 and 10, have not been run.

Watch for: the system-field exemption is decided by key name only, so a CCCD or email in `context.url`, or anything nested under `context.user_agent`, now bypasses server redaction (confirmed). The shared-redactor edit contradicts AD-8's explicit "Không sửa `redactor_patterns.py`" owner constraint. It changes no existing behaviour, but it still needs owner sign-off. A failed settings refetch now uninstalls diagnostics and wipes the console buffer (confirmed code path).

**Verdict**: NEEDS_CHANGES

## High-level view

The shared redactor change has no effect on existing callers. `mask_names` is appended last with default `True`. Every in-repo `RedactionPolicy(...)` call uses keywords. No code hashes, persists or serializes the policy (registry keys are `(domain, feature)` tuples). The DB-store adapter `_load_policy_from_store` builds policies without the field, so they keep `True`. `conversational_policy`'s `replace()` preserves it. The direct callers of `_find_identities`, `find_pattern_identities` and `run_ner` (`kb_golden_sanitise`, the tests) rely on the `names=True` default. What remains is a governance gap: AD-8 and the handoff's owner decisions forbid touching `redactor_patterns.py` in phase 1, and the decision to keep personal names in descriptions has not been recorded as an OQ.

The new redaction gap is in the domain, not the shared code. `redact_context` skips `url`, `route`, `user_agent`, `app_build`, `locale` and `viewport` by key alone. It ignores the value's type and length, and the contract allows any JSON there. The client's `redactUrl` covers emails, VN phones and token params, but not CCCD, MST or employee codes in a URL path. The server was the only layer that masked those, and for these keys it no longer runs.

Triage scope gating is correct. Service tokens need `feedback.triage` in `p.scopes`, humans need the permission, and `require_viewer` refuses an unscoped service token before reaching the reporter gate. Nothing provisions that Keycloak client scope, though. The spec (AD-5, R-12) and the contract operation descriptions still promise any `kind=service` principal.

`FeedbackSummary` is consistent across the YAML, both generated clients, `SUMMARY_COLUMNS`/`serialize_summary`, the list SQL and the FE `Omit<Feedback, "context">`. The keyset cursor uses only columns in the projection. The closed rule (`_ensure_open`) is shared by both doors, and a reply sent with a legal reopen move (`closed → triaging`) is still accepted.

On the FE, diagnostics are now tied to `settings.isSuccess`. In TanStack Query v5 that flips to false on a background refetch error even when cached data exists. When it does, the widget disappears, `uninstallDiagnostics` clears the ring buffer, and a recording in progress loses its stop control. The `mountedRef` guard handles the case it targets.

<details>
<summary>Issues (5)</summary>

1. **[P2] System context fields bypass server redaction by key name** (confirmed) — `services/runtime/feedback/redaction.py:44-62`: `{"url": ".../nv/<cccd>?ref=<email>", "user_agent": {"note": "<vn-phone> <email>"}}` is stored verbatim. Exempt a key only when its value is a bounded string (`viewport` = `{w,h}` ints), and redact or reject anything else. Run the contact-only policy on `url`/`route`, or record the bypass as an owner-accepted OQ. Add a pytest for both cases.
2. **[P2] Shared-redactor edit violates the AD-8 / owner constraint** (confirmed) — `services/runtime/ai/redactor_patterns.py:235-243`, `redactor.py:52-55`, `redactor_ner.py:183-219`: AD-8 (`docs/specs/platform-feedback.html:310`) and `docs/_handoff/platform-feedback.md:21` say "không sửa `redactor_patterns.py`". Behaviour for existing callers is unchanged (verified). Get owner sign-off, update AD-8 to describe `mask_names` and the system-field rule, and record the new OQ "personal names in descriptions are no longer masked server-side".
3. **[P3] Settings refetch error wipes diagnostics and hides live recording** (confirmed code path) — `services/ui-v2/src/components/feedback/FeedbackButton.tsx:65-70,82`: `enabled = settings.isSuccess` turns false on any refetch error. The shared query has `retry: false`, and the 5-min stale query refetches when `FeedbackReplyForm` mounts or the network reconnects. The effect cleanup calls `uninstallDiagnostics`, which clears the buffer, and the early return hides the Stop control while recording continues to the cap. Tear down only on a definitive 404/403 (or `isError && !isRefetchError`), keep the buffer on transient errors, and add a vitest for the refetch-error case.
4. **[P3] Triage scope unprovisioned; spec and contract still say "any service principal"** (confirmed) — `routes_feedback.py:79-90` requires `feedback.triage` in `p.scopes`, but nothing under `infra/keycloak/` provisions it (kb replay has `provision-kb-replay-scope.py` + `docs/devops-deployment/kb-regression-replay-scope.md`). `contracts/openapi/agentos-core.yaml:3346,3405` and spec AD-5 / R-12 (`platform-feedback.html:150,307`) still promise `kind=service ⇒ 200`. Update those texts, and add a provisioning script (via `_optional_scope.py`) or an ops follow-up.
5. **[P3] Fixes for findings 3 and 9 are verified by PG tests that have not run** (confirmed) — `test_feedback_store.py:168,197`, `test_feedback_api.py:279,318,330,343,352,409`, `TestRouting::test_the_settings_shape_is_the_contract`. Run `scripts/test-eks.sh` on both files before merge.

</details>

<details>
<summary>Details</summary>

### Pass-1 findings: status

| # | Finding | Fix verified in code | Test | Run here |
|---|---|---|---|---|
| 1 | Redactor over-masks | `mask_names=False`, system fields kept | `test_ui_labels_survive…`, `test_system_context_fields…`, PG `test_the_description_and_context_are_stored_redacted` | pure ✅, PG ✗ |
| 2 | Worker token triage | `_is_triager` scope check | `TestGates::test_a_service_token_needs_the_triage_scope`, PG `TestTriage` ×2 | pure ✅, PG ✗ |
| 3 | Closed reply path-dependent | `_ensure_open(row, reopening=moved)` in `patch` | `test_a_patch_reply_to_closed…`, PG API test | PG ✗ |
| 4 | Triage detail needs submit+tenant | triage-first `require_viewer` | `TestGates::test_the_viewer_gate…`, PG `TestTriage` | pure ✅, PG ✗ |
| 5 | Partial upload orphans | `attachments.record_orphans` in `put_all` + `except FeedbackConflict` | `test_a_partial_object_store_failure…`, `test_a_report_closed_under_a_reply…` | ✅ |
| 6 | NER fail-loud docstring | docstring states `ner_required=False` and why | — (docstring) | n/a |
| 7 | Diagnostics when off | effect keyed on `settings.isSuccess` | `settings 404 ⇒ không bọc…`, `settings 200 ⇒ bọc; widget gỡ…` | ✅ (new gap: issue 3) |
| 8 | Late recording after unmount | `mountedRef` + cancel in `.then` | `widget gỡ trước khi startRecording xong…` | ✅ |
| 9 | Lists ship `context` | `FeedbackSummary`, `SUMMARY_COLUMNS` select | PG key-set tests; FE contract tests | FE ✅, PG ✗ |
| 10 | `MAX_REPLY` duplicated | `limits.max_reply` | `độ dài trả lời lấy từ settings.limits.max_reply…`, PG settings shape | FE ✅, PG ✗ |

### Shared `RedactionPolicy.mask_names`: callers, hashing, persistence

The audit covered every construction site: `mcp_egress_guard`, `memory/typed_store`, `finetuning/dataset_builder`, `intent/gateway`, `intent/slot_model`, `ai/gateway`, the finance and HR registries, `kb_golden_sanitise`, `guard/events`, `intake_extractor`, `job_analyzer`, `directive_parser`, `run_summary_narrative`, `activities/mcp_call`, `teach_events` and `_load_policy_from_store`. All of them pass keywords. None sets `mask_names`, so all get `True`. `RedactionPolicy` is frozen, so adding a field changes its `__eq__`/`__hash__`. Nothing uses an instance as a dict key or cache key, though (`PolicyRegistry._policies` is keyed by `(domain, feature)`), and no code JSON-dumps, `asdict`s or persists a policy. With `names=True`, each of the three layers runs the same code as before. `find_pattern_identities` evaluates as `(found + _names(...)) if names else found`, and the NER entity list rebuilds to the original four entities. The 201 redactor and kb-golden tests pass.

One latent asymmetry: `_load_policy_from_store` maps DB rows to policies without `mask_names` (or `use_presidio_ner` or `link_hosts`). A store row for `(platform, feedback.intake)` could therefore never express contact-only masking. Feedback uses the `FEEDBACK_REDACTION` constant directly and never goes through the registry, so this does not bite today.

### System-field exemption trusts the key, not the value

```python
free = {k: v for k, v in context.items() if k not in SYSTEM_CONTEXT_FIELDS}   # redaction.py:60
```

`validate_context` only checks overall size, NUL bytes and the console length, so these six keys can hold any JSON. Run with the worktree venv:

```text
in : {'url': 'https://p/hr/nv/<cccd-12-digits>?ref=<email>',
      'user_agent': {'note': 'call <vn-phone> <email>'}, ...}
out: url and user_agent unchanged; console[].message → '«EMAIL_ADDRESS_1» «CCCD_1»'
```

From the real browser, `redactUrl` would already mask the email, but a CCCD, MST or employee code in a path segment (HR detail pages) now reaches storage unmasked. Before the fix the server masked it. A non-browser caller, or a future client bug, can put arbitrary text under any of the six keys. The pass-1 problem with these fields was the name rules and id-shaped build stamps. With `mask_names=False` the name rules no longer fire, so running the redactor on `url`/`route` and type- and length-checking the rest fixes this without reopening finding 1. Whether a 10-digit id in a URL should become `«TAXID_n»` is the owner's call.

### Diagnostics lifecycle tied to `isSuccess`

```text
settings success ──► install (wrap console, listeners)
refetch error ─────► isSuccess=false ─► cleanup: uninstall + buffer = [] ─► widget returns null
refetch success ───► install again with an empty buffer
```

`useFeedbackSettings` shares one query between the floating button and `FeedbackReplyForm`, with `retry: false` and a 5-min `staleTime`. Opening a report detail after five minutes refetches on mount, and so does a network reconnect. A single 5xx, a gateway blip or an expired-token 401 on that refetch drops the console context collected so far, which is the evidence the widget exists to capture. If a recording is running at that moment, the recording bar unmounts. The `MediaRecorder` keeps going until `max_recording_seconds`, and the browser's own "Stop sharing" is the only way to end it early. The file still lands in the hidden draft. No test covers a refetch error after a success.

### Triage scope: the operational side

The scopes come from the verified token's `scope` claim (`auth.py:351`). No optional client scope is provisioned, so no automation client can triage today. Meanwhile the contract still tells API consumers that any service principal may, and the spec's R-12 acceptance test describes behaviour the code now refuses.

### Tests

Not tested: system-field values that are non-strings or carry PII (issue 1), a settings refetch error after a success (issue 3), and a store-loaded policy for the feedback surface. Still not run: every PG-backed assertion listed in issue 5, and the end-to-end flow through BFF and ingress (T-12).

</details>

<details>
<summary>File map</summary>

Changed by fix pass 1:

- `services/runtime/ai/redactor.py`, `redactor_ner.py`, `redactor_patterns.py`: `mask_names` field threaded through the identity, pattern and NER layers.
- `services/runtime/feedback/redaction.py`: `FEEDBACK_REDACTION` contact-only policy, `SYSTEM_CONTEXT_FIELDS` exemption, docstring.
- `services/runtime/feedback/store.py`: `_ensure_open`, `SUMMARY_COLUMNS`/`serialize_summary`, summary list SQL, orphan reasons.
- `services/runtime/feedback/attachments.py`: `record_orphans`, partial `put_all` accounting.
- `services/api/routes_feedback.py`: `TRIAGE_SCOPE`, `_is_triager`, triage-first `require_viewer`, `max_reply` in settings.
- `contracts/openapi/agentos-core.yaml`, `contracts/generated/{python,ts}`: `FeedbackSummary`, `FeedbackPage.items`, `limits.max_reply`.
- `services/ui-v2/src/components/feedback/FeedbackButton.tsx`: diagnostics effect keyed on settings, `mountedRef`.
- `services/ui-v2/src/components/feedback/diagnostics.ts`: `uninstallDiagnostics`/`isDiagnosticsInstalled` as production API.
- `services/ui-v2/src/components/feedback/FeedbackReplyForm.tsx`, `lib/feedbackTypes.ts`: `limits.max_reply`, `FeedbackSummary`.
- Tests: `test_feedback_{api,store}.py`, `FeedbackButton.test.tsx`, `feedbackApi.test.ts`, `MyFeedback.test.tsx`.

Full diff: `git diff` + untracked files in `tmp/wt-1809` against `origin/ci`.

</details>
