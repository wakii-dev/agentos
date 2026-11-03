# Feedback intake, pass-2 fixes: value-based context redaction, triage scope provisioner, transient-error-tolerant widget (#1809)

Pass 3 checks fix pass 2. The backend replaced the key-name exemption with a value rule: every context string is redacted unless it is a safe-token `app_build`/`locale` or an exact `{w,h}` viewport, and wrongly typed system keys now get a 422. Pass 2 also added `provision-feedback-triage-scope.py` with its runbook, and rewrote the contract text and spec AD-5/AD-8/R-12/R-13/OQ-8…10. On the FE, `isFeedbackEnabled` now turns the widget off only on a definitive 404/403. It cancels a live or late-arriving recording when that happens, and the reply form in `FeedbackDetailModal` follows the same rule. Pass-2 findings 1–4 are fixed in code, and findings 1 and 3 have tests that fail when the fix is reverted. Finding 4's provisioner is covered by in-memory Admin REST tests. Finding 2 is governance and is now recorded as OQ-9.

Watch for: the new provisioner attaches `feedback.triage` to the per-chain runtime clients, and every worker pod holds both of those secrets. Any worker process can therefore mint a cross-tenant triage token. The spec's "same trust model as KB replay" is wrong, because KB replay is tenant-bound (confirmed). Context redaction still skips dict keys and non-string scalars (confirmed).

**Verdict**: NEEDS_CHANGES

## High-level view

The value rule closes the pass-2 bypass. `url`, `route` and `user_agent` now go through the contact-only policy, nested data under a system key is a 422, and real Chrome/Edge/Safari/Firefox/Android user-agent strings come back byte-identical. One gap is left in the same rule. The `Redactor` walks dict values but never dict keys, and it ignores numbers. An email used as a key, or a CCCD sent as a JSON number, is stored as sent. The real browser client never produces either, so only non-browser callers are exposed.

The triage scope follows the KB-replay provisioning pattern exactly, and the script itself is safe. It is plan-by-default, GET/POST/PUT only, guarded against banned realms, refuses a DEFAULT attachment, and never prints credentials. The trust boundary is a different matter. KB replay admits a runtime token only *with a tenant* and rewrites it to `kb-replay:<tenant>`. Feedback triage reads every tenant's reports and attachments, including screenshots and screen recordings. Making the scope optional removes the accidental path from the pass-1 finding, but the capability is still there. Any process holding `AGENTOS_KEYCLOAK_CLIENT_SECRET_<CHAIN>` can request it, and the worker chart ships both secrets. The runbook also has the AI team's automation borrow a tenant worker secret.

On the FE, a 404/403 refetch tears the widget down and cancels both a live recording and one still waiting on the share picker. Any other refetch error leaves it running. The detail-modal one-liner has no test.

<details>
<summary>Issues (5)</summary>

1. **[P2] Cross-tenant triage scope mintable by every worker pod** (confirmed) — `infra/keycloak/provision-feedback-triage-scope.py` attaches `feedback.triage` to `agentos-runtime-{fptshop,long_chau}`. `infra/helm/agentos-worker/values.yaml:152-153` and `templates/externalsecret.yaml:43-44` put both secrets in every worker pod, and `keycloak_client.get_runtime_keycloak_client(chain, scope=)` accepts any scope. `_is_triager` does not check the tenant (`routes_feedback.py:85-90`), so such a token reads every tenant's reports and attachments. Give triage a dedicated confidential client whose secret the worker chart does not hold, and classify it as service through an explicit allowlist in `_principal_kind`. If that is not done, correct AD-5's "cùng mô hình tin cậy với KB replay" and record the accepted risk as an OQ for B. Either way, stop the runbook (`feedback-triage-scope.md` §Việc 2) from handing a tenant worker secret to the AI team.
2. **[P3] Context redaction skips dict keys and non-string scalars** (confirmed) — `{"note": {"a.b@example.com": "x", "cccd": 79123456789012}}` passes `validate_context` and is stored verbatim by `redact_context`. That contradicts the `redaction.py` docstring and the contract text "every string in `context`". Either reject non-string keys and values beyond the known shapes outside `console[]`, or redact keys and stringified numbers. Add a pytest for both.
3. **[P3] OQ-10 understates which ids in a URL get mangled** (confirmed) — the CCCD rule also fires on a UUID whose last group is 12 digits: `/agents/550e8400-e29b-41d4-a716-446655440000` is stored as `…-a716-«CCCD_1»`. OQ-10 mentions only 10-digit ids becoming `«TAXID_n»`. Widen the OQ text so B decides on both cases.
4. **[P3] Reply-form kill-switch gating untested** (confirmed) — `FeedbackDetailModal.tsx` now renders `FeedbackReplyForm` only when `isFeedbackEnabled(settings)`, but neither `MyFeedback.test.tsx` nor any other suite covers a refetch 404 that hides the form or a refetch 5xx that keeps it. Add both vitest cases.
5. **[P3] Spec still says "| service" without the scope in three places** (confirmed) — `platform-feedback.html:179` (diagram: "feedback.submit / feedback.triage | service principal"), `:262` ("chỉ cho `feedback.triage` / service principal") and the API table `:273-274` ("`feedback.triage` | service"). Append "+ scope `feedback.triage`" so they match AD-5/R-12.

</details>

<details>
<summary>Details</summary>

### Pass-2 findings: status

Finding 1 is fixed, with a revert-red test for each gate. A probe run here also covered iOS Safari, Android WebView/Samsung, Zalo in-app and Firefox user-agent strings, ISO timestamps, and `sess_<hex>`, `ISS-000123` and Vietnamese KB paths. All of them come back unchanged. Finding 2 is now recorded in AD-8 and OQ-8/OQ-9. Finding 3 is fixed and has six tests, including the late share-picker case. Finding 4 is fixed except for the stale spec spots in issue 5. Finding 5 and OQ-8…10 are known and are not raised again here.

### Triage scope: what "optional" actually protects

```text
worker pod ── env AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP / _LONG_CHAU
     │  client_credentials, scope=feedback.triage   (allowed: OPTIONAL scope)
     ▼
Keycloak ── token {azp: agentos-runtime-fptshop, scope: "... feedback.triage"}
     ▼
api _is_triager: is_service ∧ scope ✓  (no tenant check)
     ▼
GET /feedback/triage (all tenants) · GET /feedback/{id} · attachments (302 presigned) · PATCH
```

The kb-replay precedent this copies is bounded differently. `_kb_replay_principal.replay_principal` requires `p.tenant_id`, strips roles and groups, and acts as `kb-replay:<tenant>` inside that tenant only. Here, a long_chau worker secret becomes a reader of fptshop's reports, screenshots and recordings. The provisioner's docstring says "a worker cannot read every tenant's reports *by accident*", which is accurate. The spec's AD-5 rationale ("cùng mô hình tin cậy với KB replay") is not. Worker processes run agent and tool code, so "any holder of a runtime client secret" covers every worker pod, not just a trusted ops identity.

The runbook makes it worse operationally. It tells the AI team to mint tokens with `client_id=agentos-runtime-fptshop` and that client's secret. That secret also authenticates as fptshop's worker for session reads, MCP and KB replay, so the AI team's automation inherits all of those capabilities. Pass 2 recommended this provisioning pattern, so this is a gap in that suggestion, not a regression by the fixer. AD-5 rejected a dedicated client because "a dedicated AI-team client would not be a service principal at all". That is a one-line allowlist in `_principal_kind`, not a hard blocker.

### Context redaction: keys and numbers

```text
in : {"note": {"a.b@example.com": "x", "phone": 84901234567, "cccd": 79123456789012}, "locale": "vi-VN"}
out: identical
```

`validate_context` places no constraints on keys or on value types outside the system keys, and the shared `Redactor` treats only string values as text. The FE builds `console[]` entries with string `message`s and numeric `ts`, so a fix that rejects or stringifies only *unknown* keys leaves the real client untouched. `viewport` ints are unbounded (`10**30` is accepted). That carries no PII, but a `0 ≤ n ≤ 100000` bound would cost one line in `is_viewport`.

### Tests

Not tested: the detail-modal reply form under a refetch 404/5xx (issue 4), context keys or numbers carrying PII (issue 2), and the provisioner against a real realm (known, by instruction).

</details>

<details>
<summary>File map</summary>

Changed by fix pass 2:

- `services/runtime/feedback/redaction.py`: value rule (`SAFE_TOKEN`, `TOKEN_FIELDS`, `STRING_FIELDS`, `is_viewport`, `_kept_as_sent`), `validate_system_fields`.
- `services/runtime/feedback/store.py`: `validate_context` calls `validate_system_fields`; docstrings.
- `infra/keycloak/provision-feedback-triage-scope.py` (new), `_optional_scope.py` (docstring).
- `docs/devops-deployment/feedback-triage-scope.md` (new): runbook.
- `contracts/openapi/agentos-core.yaml`, `contracts/generated/{python,ts}`: triage-scope wording, context value rule.
- `docs/specs/platform-feedback.html`: AD-5, AD-8, AD-16…29, R-12/R-13, OQ-8…10, §Verification, Reviewer Log.
- `services/ui-v2/src/components/feedback/useFeedbackSettings.ts`: `isFeedbackOff`, `isFeedbackEnabled`.
- `services/ui-v2/src/components/feedback/FeedbackButton.tsx`: `enabled` from `isFeedbackEnabled`, `enabledRef`, cancel-on-disable effect.
- `services/ui-v2/src/components/feedback/FeedbackDetailModal.tsx`: reply form gated on `isFeedbackEnabled`.
- Tests: `test_feedback_store.py`, `test_feedback_triage_scope_provision.py` (new), `FeedbackButton.test.tsx`.

Full diff: `git diff` + untracked files in `tmp/wt-1809` against `origin/ci`.

</details>
