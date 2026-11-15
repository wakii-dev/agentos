# ams-sr-22-3-fix-2082 — Stage 1 done (agent R, runtime generic tier)

> Orchestrator: `docs/_handoff/ams-sr-22-3-fix-2082.md` · Issue #2082 · branch `fix/2082-ams-sr-22-3-aegis`
> No commit, no push. Packs / goldens / mocks untouched (stage 2).
> Includes the orchestrator's follow-up decision on open point 1: bounded `report[].code`, added in this stage.

## Files changed

| File | Why |
|---|---|
| `services/runtime/step_for_each.py` | R1: `report[].reason` + `report[].code`, patch `ITEM_REASON_PATCH`, `run_items(reason_of=…)`, `collect(fields=…)`; both engines wired (500 LOC, budget 500) |
| `services/runtime/workflow_step_policy.py` | R1: `item_error_fields`, `MCP_CALL_REASONS`, `MCP_CALL_CODES` (next to `_describe_failure`, which also walks the cause chain; here so `step_for_each.py` stays in budget) |
| `services/runtime/activities/mcp_call.py` | R1 (**outside the brief's list, needed**): `McpCallActivityError(..., code="")`. `reason` and `code` now also ride in the `ApplicationError` details `{"reason", "code"}`. Python attributes do not cross Temporal, details do (failure-converter round-trip test). The raise site passes `code=exc.code`. Message, type and `non_retryable` are unchanged. 500 LOC (was 500). |
| `services/runtime/tools/mcp_gateway_deny.py` | R2: the ONE gateway-reason list `UNUSABLE_SIGN_IN_REASONS` + `gateway_cannot_use_sign_in(exc)`, `item_actor_relogin_message`, `item_actor_upstream_forbidden_message` |
| `services/runtime/tools/mcp_item_actor_sso.py` | R2: new mapping in `refused_for_item_actor` (table below). The final error now KEEPS the incoming `code` (`_final` dropped it), so `report[].code` says who refused |
| `services/runtime/tools/mcp_person_session.py` | R2 (**outside the list, 3 lines**): `PersonSessionExpired(..., message=None)`. The park path shows `str(exc)`, and the default "đăng nhập lại Portal" sentence is wrong for this cause (see "Why sign out first" below) |
| `services/runtime/tools/mcp_requester_identity.py` | R2 (**outside the list**): `stale_sign_in_refusal` (#1877, `user` strategy) reads the SAME list via `gateway_cannot_use_sign_in`. The private constant `_GATEWAY_UNUSABLE_SIGN_IN` is removed. Behaviour is identical: it compared `strip().lower() == "token exchange failed"` |
| `services/tests/test_ams_2082_item_errors.py` (new) | 16 tests, PG-free |
| `services/tests/test_ext_t12_retry_ownership.py` | +2 assertions: the activity's raised error carries `code` and the details (PG test; see "Not checked") |

No existing test needed its text changed. The R-4 sentence test in `test_mcp_item_actor_sso.py` (a gateway 403 with no reason) still expects the R-4 sentence, and that is still what it gets.

## R1 — `report[]` shape (for_each step result)

```
report: [{"index": int, "status": "succeeded"|"failed"|"skipped"|"degraded",
          "error"?: str, "reason"?: str, "code"?: str, "tool_error"?: str}]
```

| Field | Values | Present when | Absent when |
|---|---|---|---|
| `reason` | `MCP_CALL_REASONS` = `CALL_REASONS` (`mcp_client_hub.py:78`): `policy schema http ssrf timeout auth not_permitted sso_required sso_relogin` | `status == "failed"` and the cause is an MCP call (`McpCallActivityError` / `McpCallError`) | the failure is not an MCP call (activity start-to-close timeout, non-MCP step, Python error); the value is outside the set; the run was recorded before the patch |
| `code` | `MCP_CALL_CODES` (see below) | same as `reason`, and the hub set a non-empty code | the same cases as `reason`, plus: the hub set no code (`""`), or the code is outside the set (e.g. a server's own unknown contract code). Such a code is dropped, never surfaced |

- Both fields are read from the typed failure, never from text (rule #1916):
  - on Temporal, from `ApplicationError(type="McpCallActivityError").details[0]`;
  - on the dev executor, from the `.reason` / `.code` attributes.
  - Code: `workflow_step_policy.item_error_fields`.
- **Replay:** one patch id, `workflow.patched("for-each-item-reason-v1")` (`step_for_each.ITEM_REASON_PATCH`), covers both fields. This is safe because the id is new on this unmerged branch, so no recorded history has it. Same pattern as `ITEM_CAUSE_PATCH` / `DEGRADED_PATCH`. An activity from an older worker emits no details, so its row has neither field.
- `degraded` rows are unchanged: `tool_error` only (#2094).

**`MCP_CALL_CODES` — the full bounded set, and where each code is set in the hub:**

| Code | Set by |
|---|---|
| `invalid_arguments not_found conflict upstream_unauthorized upstream_forbidden upstream_rate_limited upstream_unavailable upstream_timeout upstream_bad_response internal` | the tool-contract codes: `mcp_wire.TOOL_ERROR_REASONS` (`mcp_wire.py:309-321`). `upstream_unauthorized` / `upstream_forbidden` also come from `mcp_aegis_result.STATUS_REASONS` (an aegis upstream 401/403, `mcp_aegis_result.py:62`) |
| `unauthenticated`, `forbidden` | a gateway 401 / 403: `mcp_gateway_deny.GATEWAY_UNAUTHENTICATED` / `GATEWAY_FORBIDDEN` |
| `session_expired` | `mcp_person_session.SESSION_EXPIRED_CODE` |
| `pat_missing` | `mcp_person_pat.PAT_MISSING_CODE` |
| `egress_blocked` | `mcp_external_call.EGRESS_BLOCKED` |
| `outcome_unknown` | `mcp_external_call` / `activities.mcp_call.OUTCOME_UNKNOWN` |

The set is a named copy (the workflow sandbox cannot import the hub). `test_call_codes_mirror_every_code_the_hub_sets` pins it to the union of those constants.

**The rule stage 2 should use:**
- Conclude `order_not_found` **only** on `reason == "not_permitted" AND code == "upstream_forbidden"`, which is RSA's own 403.
- Every other case draws no conclusion and the run degrades: any other reason, `code == "forbidden"` (a gateway grant denial), or `reason` / `code` absent.

What the SR-22.3 reads produce now:

| Situation | `reason` / `code` |
|---|---|
| aegis 504 or another 5xx | `http` / absent |
| upstream timeout contract code | `timeout` / `upstream_timeout` |
| RSA's own 403 | `not_permitted` / `upstream_forbidden` |
| gateway grant denial | `not_permitted` / `forbidden` |
| stale company sign-in | no row: the run parks (`awaiting_login`) |

## R2 — gateway reason → behaviour (`item_actor_sso` only; other strategies unchanged)

| Answer | Classified by | Behaviour now | Before |
|---|---|---|---|
| gateway 401 (`code=unauthenticated`) | `GATEWAY_UNAUTHENTICATED` | `PersonSessionExpired(person, item_actor=True)`. Parks on `mcp-session:actor:<person>` with the default sentence | same |
| gateway 403 with `x-authz-reason` **exactly** `token exchange failed` (the whole string, ignoring case and surrounding spaces) | `mcp_gateway_deny.gateway_cannot_use_sign_in` over `UNUSABLE_SIGN_IN_REASONS` | **`PersonSessionExpired`** on the same actor slot, sentence `item_actor_relogin_message`: "… chưa nhận được phiên đăng nhập công ty hiện tại của <person>, thường do phiên đã cũ. <person> đăng xuất rồi đăng nhập lại AgentOS bằng tài khoản công ty …". After `MAX_LOGIN_WAITS` (3) the run fails loud (existing `session_resume`) | final "Monitor … không có quyền", `not_permitted` |
| gateway 403 `token exchange failed: <cause>` (e.g. `client_pat_missing: x-jira-token`) | not in the list | final R-4 sentence, `not_permitted`, `code=forbidden` | same (code was lost) |
| gateway 403 grant denial (`UC-… not allowed on tools …`, `… may not choose use case …`) or no reason | not in the list | final R-4 sentence, `not_permitted`, `code=forbidden` | same (code was lost) |
| the system's OWN 403 (`code=upstream_forbidden`) | contract code | final `not_permitted`, `code=upstream_forbidden`, with the **neutral** sentence `item_actor_upstream_forbidden_message`: "<system> từ chối trả dữ liệu cho yêu cầu này (mã 403 của chính hệ thống), nên chưa có thông tin để kết luận." It names no person and asks for no grant | "Monitor … không có quyền xem đơn", code lost |
| upstream 401 / anything else | — | unchanged (`exc` as is) | same |

**Where the reason strings come from.** I read the aegis source read-only, at `/home/hungnt49/agentos/connectors/aegis`:
- `platform/runtime/authz-svc/src/app.ts:167-171`: when token exchange refuses, authz-svc answers 403 with `x-authz-reason: token exchange failed` if token-exchange-svc gave no reason, and `token exchange failed: <reason>` if it gave one (`ExchangeDenied`, `:39`). An unavailable or busy exchange is a 429 (`token exchange unavailable|busy`, `:148`, `:165`), which reaches us as `http`, not as a 403.
- `platform/runtime/token-exchange-svc/src/app.ts`: when an `lc-sso-user` token cannot be minted, the service answers 403 **without** `x-exchange-reason` (the catch block, generic `token_exchange_denied`). Only `client-pat` answers with a reason (`client_pat_missing|malformed: <header>`). So every `lc-sso-user` failure reaches us as the bare `token exchange failed`.
- `platform/runtime/token-exchange-svc/src/domain/legacy.ts:37-88` lists those failures:
  - A new sign-in fixes: `lc_sso_not_available … (log in again through lc-sso)`, `lc_sso_expired`, `lc_sso_no_token`, `lc_sso_wrong_tenant`.
  - A new sign-in does NOT fix: `lc_sso_forbidden` (missing broker read-token role), `lc_sso_broker_failed`, `lc_sso_wrong_issuer`, `lc_sso_not_jwt`, a caller JWT without sub/azp.
  - The gateway does not tell these apart. That is why the wait is limited to 3 tries before failing loud, and why the #1877 sentence says "thường do" ("usually because").
- I did **not** read the gateway / authz logs around 2026-11-15T04:25:24Z, because the source was conclusive. The CI evidence on #2082 is `tool.call.failed reason=not_permitted` with no call in RSA's Log Center. That matches authz-svc refusing the exchange with a 403 before reaching RSA, which the old code mapped to `not_permitted`.

### Why sign out first
Reloading the Portal does not refresh the company token Keycloak stored at login. While the Keycloak SSO session is alive, logging in again is silent and the stored broker token stays stale. So the sentence asks the person to sign OUT first.

## Tests

`.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_ams_2082_item_errors.py` → **16 passed**.

I verified each row by actually reverting the code, running the file, then restoring it (16 passed after the last restore):

| Revert | Red test(s) |
|---|---|
| `McpCallActivityError` without details | `test_activity_error_carries_reason_and_code_across_temporal` |
| details without `code` | `test_activity_error_carries_reason_and_code_across_temporal` |
| `item_error_fields` drops the `code` key | `test_fields_are_read_…`, `…_across_temporal`, `test_fields_ride_beside_error_…`, `test_temporal_adapter_reports_the_fields_…`, `test_dev_executor_reports_the_reason` |
| `code` not bounded to `MCP_CALL_CODES` | `test_fields_are_read_from_the_typed_failure_only` |
| `reason` not bounded to `CALL_REASONS` | `test_fields_are_read_from_the_typed_failure_only` (checked in the first pass) |
| `run_on_temporal` passes no `reason_of` | `test_temporal_adapter_reports_the_fields_on_a_new_run` (first pass) |
| patch gate removed (fields always on) | `test_temporal_adapter_replays_an_older_run_without_it` |
| `collect` drops the fields | `test_fields_ride_beside_error_…`, `…_on_a_new_run`, `test_dev_executor_reports_the_reason` (first pass) |
| `run_in_process` passes no `reason_of` | `test_dev_executor_reports_the_reason` (first pass) |
| the final refusal in `refused_for_item_actor` drops `code` | `test_any_other_gateway_403_keeps_the_r4_sentence` ×3, `test_upstream_403_is_neutral_and_final` |
| sign-in classification removed | `test_unusable_sign_in_parks_for_that_person`, `…_ignoring_case_and_space` (first pass) |
| neutral upstream-403 branch removed | `test_upstream_403_is_neutral_and_final` (first pass) |

Other tests in the file:
- `test_call_reasons_mirror_the_hub` and `test_call_codes_mirror_every_code_the_hub_sets` pin the sandbox copies to the hub's constants.
- `test_the_parse_path_reaches_the_classifier` follows the header through `gateway_refusal` to the classifier.
- `test_user_strategy_still_reads_sso_relogin` checks that #1877 still works through the shared list.

## Baseline comparison (offline, `--noconftest`; I compare failing LISTS, not counts)

Set A is the exit-gate set: `test_mcp_item_actor_sso.py`, `test_mcp_item_actor_{pat,fallback}.py`, `test_mcp_person_session.py`, `test_mcp_requester_identity.py`, `test_for_each_{item_cause,degraded_replay,parent_row_temporal}.py`, `test_s1c_data_for_each.py`, `test_ext_t12_retry_ownership.py`, `test_mcp_soft_read.py`.
- Run before the `code` follow-up: this branch and a clean `origin/ci` worktree both gave 1 failed, 68 passed, 1 skipped, 42 errors, with identical failing lists (43 = 43, `comm` empty).
- All of those errors and the one failure come from PG fixtures, which are unavailable under `--noconftest`.
- There are no `test_step_for_each*.py` / `test_mcp_gateway_deny*.py` files; their coverage is in the files above.

Set B is wider: every test that mentions McpCallActivityError, for_each, the step policy, gateway deny or PersonSessionExpired (64 files), run after the `code` follow-up. 
Set B results: this branch had 24 failed, 937 passed, 11 skipped, 148 errors. The clean `origin/ci` worktree had exactly the same counts. The failing lists are identical (172 = 172; `comm` shows no new and no fixed). So the branch adds no new failure.

**Not checked:**
- The PG-backed tests (`test_mcp_item_actor_sso.py`, `test_mcp_requester_identity.py`, `test_ext_t12_retry_ownership.py` incl. its 2 new assertions, …) error offline on both sides.
- I tried `scripts/test-eks.sh` on them. It stopped before building: `ECR get-authorization-token failed (profile agentos-dev) — needs ecr:GetAuthorizationToken (OQ-1)`, because the AWS identity behind profile `agentos-dev` lacks that permission. Stage 3 must run them on EKS with an identity that can push.

**Other gates:**
- ruff: clean on all touched files.
- `scripts/secret-scan.sh <touched files>`: CLEAN.
- File sizes: `step_for_each.py` 500, `mcp_call.py` 500, `workflow_step_policy.py` 233, the others well under budget, tests 252 / 79.

## Open points

1. ~~`not_permitted` is not unique to the API's own 403~~ — **resolved** by `report[].code` (the orchestrator's decision). RSA's own 403 is `upstream_forbidden`; a gateway grant denial is `forbidden`.
2. Stage 2 concludes only on **`reason == "not_permitted" AND code == "upstream_forbidden"`**. An absent `reason` / `code` means the failure was not an MCP call (or came from an older worker), so it gives no conclusion, the same as `http` / `timeout` / `forbidden`.
3. **Each re-login attempt uses one of the 3 waits.** After a stale-sign-in park, any live bearer the person presents at `/auth/me` refills the wait and resumes the step, even a Portal reload without signing out. If the stored company token is still stale, the step parks again, and each round counts against `MAX_LOGIN_WAITS = 3` before the run fails loud. This is acceptable because it is bounded and resolvable, but a person who ignores "đăng xuất" can use up the waits.
4. **The aegis read timeout (8 s) is aegis#238**, out of scope here. A 504 now reaches the pack as `reason=http` with no `code`.
5. **The bare `token exchange failed` also covers broker faults that signing in again cannot fix** (`legacy.ts`). The 3-wait limit bounds this. If aegis put the `lc_sso_*` cause in `x-exchange-reason`, the two could be told apart; that would be an aegis issue, not opened here.
6. **Outside `item_actor_sso`, a person-PAT final refusal still drops `code`.** `mcp_person_pat.refused_by_system`, used by the `runner_pat` / `approver_pat` / `item_actor_pat` strategies, builds its final error with `_final`, which carries no code. Those strategies get `reason` but no `code` in `report[]`. SR-22.3 is not affected. This is not changed here (scope); stage 3 should open a follow-up issue if it is needed.
