# platform-feedback — fix pass 2 (Backend + docs)

Spec `docs/specs/platform-feedback.html` · GitLab #1809 · branch `feat/1809-platform-feedback` · fixes for `platform-feedback-review-pass-2.md` findings 1, 2 and 4 · **not committed** · `services/ui-v2/**` not touched (finding 3 belongs to the FE agent; finding 5, the PG tests, is still open).

## For the FE agent: wire changes
- `context.url`, `context.route` and `context.user_agent` must be **strings**. `context.viewport` must be exactly `{"w": int, "h": int}`. Anything else now returns **422 `FEEDBACK_INVALID`**. `collectContext()` already produces these shapes.
- Stored `url`, `route` and `user_agent` are now redacted for contact/identifier data. A real browser string and an ordinary UI path come back unchanged. A CCCD in a path becomes `«CCCD_n»`, and a 10-digit id becomes `«TAXID_n»` (OQ-10).
- `app_build` and `locale` are stored as sent only when they match `^[A-Za-z0-9._-]{1,200}$`, for example `index-AbC123.js`, `dev` or `vi-VN`.

## 1 [P2] System context fields bypassed redaction by key name
- **Reproduce (before)**: the reviewer's input `{"url": "https://p/hr/nv/079123456789?ref=<email>", "user_agent": {"note": "<phone> <email>"}}` was stored verbatim.
- **Root cause (layer)**: domain `services/runtime/feedback/redaction.py`. `redact_context` skipped six keys by name and ignored the value's type. `store.validate_context` checked only size, NUL and the console length. Pass 1 tested that the exemption worked, but never tested a system key holding PII or a non-string value.
- **Fix (one rule, decided by value)**:
  - `redaction.py`: every context value goes through `FEEDBACK_REDACTION` (contact-only, `mask_names=False`) unless `_kept_as_sent(key, value)` is true. That holds only for `app_build`/`locale` strings matching `SAFE_TOKEN` (`[A-Za-z0-9._\-]{1,200}`, `fullmatch`) and for `viewport` passing `is_viewport` (exactly keys `w`, `h`, `type(...) is int`, so bool is rejected). `SYSTEM_CONTEXT_FIELDS` is removed. New exports: `SAFE_TOKEN`, `TOKEN_FIELDS`, `STRING_FIELDS`, `is_viewport`, `validate_system_fields`.
  - `validate_system_fields(context)` raises `FeedbackValidationError` (422) when `url`, `route` or `user_agent` is not a string, or when `viewport` has any other shape. `store.validate_context` calls it as its last check (`store.py:154`).
  - A non-string `app_build` or `locale` is not a 422. It is redacted as free text, which recurses into dicts and lists.
- **Behaviour I chose**: `app_build: "2026110412"` is kept. It matches the charset and a build stamp is not PII. The same digits in free text, or inside a `url`, become `«TAXID_n»`, which the owner needs to decide on (OQ-10). The old pass-1 test asserted `url: …/runs/2026110412` was kept, which matched the rule this pass removes, so I rewrote it.
- **Tests** (`services/tests/test_feedback_store.py`, pure):
  - `test_context_strings_are_redacted_by_value_not_exempted_by_key`: url ⇒ `https://p/hr/nv/«CCCD_…?ref=«EMAIL_ADDRESS_…`, route CCCD masked, an email appended to the browser string masked, console masked.
  - `test_browser_string_build_locale_and_viewport_survive`: a Chrome (macOS) and an Edge (Windows) browser string × build ∈ {`index-AbC123.js`, `2026110412`, `dev`}, plus `vi-VN`, `{w,h}`, ISO timestamp and UI url/route ⇒ `redact_context(ctx) == ctx`.
  - `test_a_build_or_locale_that_is_not_a_safe_token_is_redacted_as_free_text[app_build|locale]`.
  - `test_a_system_key_of_the_wrong_type_is_a_validation_error[×9]`: the reviewer's nested `user_agent`, plus a list url, int route, None, viewport with an extra key, string w, bool w, list and string.
  - `test_well_typed_system_keys_pass_validation`.
- **Revert check (G4.3.4)**: one change at a time, then restored (file `diff -q` clean):

| Reverted | Red |
|---|---|
| value rule → old key-name exemption | `…by_value_not_exempted_by_key`, `…not_a_safe_token…[app_build]`, `[locale]` |
| `validate_system_fields` call removed | `…wrong_type…` ×9 |
| `SAFE_TOKEN` → `.*` | `…not_a_safe_token…` ×2 |
| `is_viewport` → any dict | `…wrong_type…[context4,5,6]` |
| `_kept_as_sent` → always False (over-redaction) | `test_browser_string_build_locale_and_viewport_survive` |

## 4 [P3] Triage scope unprovisioned; contract and spec promised "any service principal"
- **Root cause**: the API side (`routes_feedback._is_triager`, pass 1) was added without its identity-provider half.
- **Fix**, following the kb-replay precedent:
  - `infra/keycloak/provision-feedback-triage-scope.py` (new). `SCOPE = "feedback.triage"` defines an `optional.OptionalScope` with no mappers. Presence is checked on the `scope` claim. It is the same CLI, guards and plan/apply/verify flow as `provision-kb-replay-scope.py`. The `_optional_scope.py` docstring now lists it as the third user, and the code is unchanged.
  - Target clients are `agentos-runtime-<chain>`, attached OPTIONAL. These are the only clients that `auth_claims._principal_kind` classifies as `kind=service`, so a dedicated AI-team client would not be a service principal at all. A default runtime token never carries the scope. Any holder of a runtime client secret can still request it explicitly, which is the same trust model as KB replay (recorded in spec AD-5).
  - **Not run against any Keycloak.**
  - `docs/devops-deployment/feedback-triage-scope.md` (new): why it is needed, a claims table, plan/apply/plan with expected output, the Admin Console fallback, how the AI-team automation mints the token (client-credentials, `scope=feedback.triage`) and how to verify.
  - `services/tests/test_feedback_triage_scope_provision.py` (new, pure, in-memory Admin REST from `test_ext_scope_provision`): the scope name is pinned to `routes_feedback.TRIAGE_SCOPE`, and the target clients classify as service. It also covers that plan is GET-only, that apply then plan is all ok with no mapper and optional-only, that a DEFAULT attachment fails loud and is never removed, a foreign realm guard, and that no credential reaches stdout.
  - Contract `contracts/openapi/agentos-core.yaml`: `list_feedback_triage` (~3346) and `update_feedback` (~3406) now say "a `kind=service` principal carrying the `feedback.triage` client scope". The `Feedback` schema description and the `context` property/form descriptions now state the value rule and the 422s. `make contracts-gen` regenerated `contracts/generated/{python/openapi_models.py,ts/openapi.ts}` (descriptions only).
  - The module docstring in `services/runtime/feedback/store.py` is updated to match.

## 2 [P2 governance] Spec updated (`docs/specs/platform-feedback.html`)
- **Changelog**: a new row for this pass.
- **R-12 acceptance**: a service principal carrying `feedback.triage` ⇒ 200. Without it (the default worker token) ⇒ 403 `PERMISSION_DENIED` on list, detail and PATCH. **R-13** is updated the same way.
- **AD-5**: the `_is_triager` rule, triage-first `require_viewer`, the optional scope on the runtime clients plus the provisioner and runbook ("not run"), and why the pass-0 rule ("any `is_service`") was dropped.
- **AD-8**:
  - `FEEDBACK_REDACTION` written out in full.
  - The generic `RedactionPolicy.mask_names` field: default `True`, no change for existing callers, the full list of verified construction sites, and the `_load_policy_from_store` asymmetry.
  - The value-based context rule and its 422s.
  - The owner constraint "không sửa `redactor_patterns.py`" relaxed for a generic-tier fix, pending B (OQ-9).
  - The rationale column records the finding history of pass 1 and pass 2, and why NER is on but not required.
- **AD-16…AD-26**: the 11 "Lệch spec" items from `platform-feedback-stage-1-a.md`. **AD-27**: async `startRecording` (stage 1-B). **AD-28**: `FeedbackSummary`. **AD-29**: `max_reply`.
- **§Tasks**: T-1…T-11 "✅ code + unit test", with a footnote that the PG pytest has not run. T-12 is ❌ because EKS is unreachable. T-13 is 🔄 (review pass 1+2 done, fix pass 2 in progress).
- **§Verification**: a new table "Đã chạy / chưa chạy" listing exactly what ran (below) and what did not: PG pytest, E2E, real Chrome capture/recording, and the provisioner on a real Keycloak.
- **Open Questions**: OQ-8 (personal names no longer masked server-side, B to confirm, using the wording requested), OQ-9 (sign-off on the shared-redactor edit) and OQ-10 (a 10-digit id in a URL becomes `«TAXID_n»`).
- **Reviewer Log**: "Pass 3 — 2026-11-03 (senior review pass 1+2 summary)".

## Verification (exact commands, real exit codes)
| Command | Exit | Result |
|---|---|---|
| `.venv/bin/ruff check services/runtime/feedback services/api/routes_feedback.py services/tests/test_feedback_store.py services/tests/test_feedback_api.py services/tests/test_feedback_triage_scope_provision.py infra/keycloak/provision-feedback-triage-scope.py infra/keycloak/_optional_scope.py` | 0 | All checks passed |
| `PYTHONPATH=. .venv/bin/python -m pytest --noconftest -o addopts='' -q services/tests/test_feedback_store.py services/tests/test_feedback_api.py` | 1* | **56 passed**, 82 errors. All 82 are `fixture 'pg_store' not found` (PG tests not run). 0 failed. |
| same + `test_feedback_triage_scope_provision.py test_kb_replay_scope_provision.py test_ext_scope_provision.py` | 1* | 76 passed (20 provisioner), same 82 PG errors |
| `pytest --noconftest -o addopts='' services/tests/test_redactor.py test_redactor_patterns.py test_redactor_links.py test_redactor_unaccented.py test_redactor_entities.py test_kb_golden_sanitise.py` | 0 | 201 passed |
| `make contracts-gen` | 0 | 3 languages; ts typecheck, py import, rs parse ok |
| `make contracts-check` with `GIT_INDEX_FILE=<copy of real index>` + `git add` yaml + 2 generated files | 0 | `[contracts/check] OK — contracts and generated clients are in sync.` Real index md5 `033f31dc…` before and after. Temp index deleted. |
| `bash scripts/lint-guardrails.sh` | 0 | `PASSED WITH WARNINGS: 333 warning(s)`, **0 errors**. The 3 FE errors from pass 1 are gone. |
| `html.parser` smoke on the spec (tag balance) | 0 | unclosed `[]`, mismatched `[]` |
| `scripts/test-eks.sh …` | — | **not run** (EKS unreachable from this machine, as in pass 1) |
| `provision-feedback-triage-scope.py` on a real realm | — | **not run** (by instruction) |

\* Exit 1 comes only from the PG-fixture errors.

## Files changed this pass
- Backend: `services/runtime/feedback/redaction.py` (103 LOC) and `store.py` (447; import, 1 call, docstrings).
- Tests: `services/tests/test_feedback_store.py` (418 ≤ 800) and `services/tests/test_feedback_triage_scope_provision.py` (new).
- Infra: `infra/keycloak/provision-feedback-triage-scope.py` (new) and `infra/keycloak/_optional_scope.py` (docstring only).
- Docs: `docs/devops-deployment/feedback-triage-scope.md` (new) and `docs/specs/platform-feedback.html`.
- Contract: `contracts/openapi/agentos-core.yaml` and `contracts/generated/{python/openapi_models.py,ts/openapi.ts}`.

## Still open
- Finding 3 (FE settings refetch): FE agent.
- Finding 5 (the PG tests for findings 3 and 9, plus the PG halves of 1, 2, 4 and 10): run `scripts/test-eks.sh services/tests/test_feedback_api.py services/tests/test_feedback_store.py` when EKS is reachable.
- Owner sign-off: OQ-8, OQ-9, OQ-10.
