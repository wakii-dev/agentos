# ams-sr-22-3-fix-2082 — Execution Prompt
> Plan: docs/specs/ams-sr-22-3-aegis.html (approved 2026-11-14; this is a bug batch under it) · Issue #2082
> (claimed, milestone ams-sr-22-3-aegis) · Worktree `tmp/wt-2082`, branch `fix/2082-ams-sr-22-3-aegis` (from origin/ci).
> No commit inside a stage; no push. B asked "làm luôn" (2026-11-15).

## TASK
Stop SR-22.3 from turning a lookup failure (gateway refusal, stale Monitor SSO, 5xx/timeout) into a business
conclusion about the order, and fix 3 small text/image defects seen in the CI E2E (issue #2082, items 1–6).

## CONTEXT (evidence on #2082 + its notes)
- CI E2E 2026-11-15, ticket [AI TEST] TADS-66986, order 8000…453905 (has an official invoice):
  - run_2bbce826c75a4208 OK (`einvoice_issued`), full chain to W1-02 + Jira write after approval.
  - run_3b64a36f2f194ed4 / run_84accfe4f69344c3: `getOrderHistory` 504 "The upstream server is timing out"
    (aegis readMs 8 s; RSA took 10–14 s — aegis issue frt-public-projects/ecc-public/aegis#238) ⇒ concluded
    `order_not_found` + handed off to W1-02 Bước 8. WRONG.
  - run_f4c6b597e6084669 / run_c758bf8f07bd4557: Monitor khaidd3's AgentOS session alive but its company SSO stale ⇒
    session refilled via `/auth/me`, then the aegis GATEWAY refused (`tool.call.failed reason=not_permitted`, no call in
    RSA's Log Center) ⇒ `order_not_found`. A fresh SSO login right before the resume ⇒ passes. WRONG conclusion.
  - Unknown order (…453999): RSA itself answers 403 ⇒ also `not_permitted` "Monitor … không có quyền xem đơn" (misleading).
- Code: `services/runtime/tools/mcp_item_actor_sso.py::refused_for_item_actor` maps `GATEWAY_UNAUTHENTICATED` ⇒
  `PersonSessionExpired` (park, wait login), and BOTH `GATEWAY_FORBIDDEN` and `upstream_forbidden` ⇒ final
  "không có quyền" (`reason=not_permitted`). `services/runtime/tools/mcp_gateway_deny.py` reads the gateway's own
  reason (`x-authz-reason` / body). `CALL_REASONS` in `mcp_client_hub.py` already has `sso_relogin` (#1877).
  `services/runtime/step_for_each.py` report rows = `{index, status, error?, tool_error?}` — `error` is text only.
- Rule #1916: a workflow never parses error TEXT; it reads bounded fields.

## OWNER DECISIONS
B 2026-11-15: fix all of #2082 now; aegis readMs is a separate aegis issue (#238), not this branch.

## STAGES (DAG)
### Stage 1 — runtime, generic tier (agent R)
| Deliverable | FILES TO WRITE |
|---|---|
| R1: a `for_each` item failure carries its bounded MCP reason: `report[].reason` (∈ `CALL_REASONS`, absent for non-MCP errors) beside `error`, replay-safe (follow the module's `workflow.patched` pattern used for `ITEM_CAUSE_PATCH`) | `services/runtime/step_for_each.py` (+ the place that has the typed error, e.g. `workflow_step_policy.py` if needed) |
| R2: `item_actor_sso` refusal by the GATEWAY whose own reason says the person's company sign-in could not be used (find the real aegis reason strings: aegis repo `connectors/aegis` source of authz-svc / token-exchange, and/or aegis CI gateway logs around 2026-11-15T04:25:24Z via the `rancher` skill — read-only) ⇒ `PersonSessionExpired` (park, the person signs in again, 3 waits then fail loud) — NOT a final "không có quyền". A gateway refusal whose reason is a real grant denial keeps today's final message. `upstream_forbidden` (the API's own 403) keeps `not_permitted` but with a neutral message that does not blame the Monitor | `services/runtime/tools/mcp_item_actor_sso.py`, `services/runtime/tools/mcp_gateway_deny.py` (only if the classifier lives there) |
| Tests red-on-revert for R1 and R2 | new `services/tests/test_ams_2082_item_errors.py` (+ minimal edits to existing tests that pin the old text) |
- Exit gate: new tests green; offline pytest on `test_mcp_item_actor_sso.py`, `test_step_for_each*.py`, `test_mcp_gateway_deny*.py` + new file: failing list ⊆ origin/ci baseline; ruff clean.
- Handoff: `docs/_handoff/ams-sr-22-3-fix-2082-stage-1-done.md` (exact new field + reasons + mapping table).

### Stage 2 — SR-22.3 pack (agent P, reads stage 1)
| Deliverable | FILES TO WRITE |
|---|---|
| P1 (item 4): conclusion only from facts. Order item `report[].reason` (stage 1): absent/failed with `not_permitted` from the API's own 403 ⇒ `order_not_found` (neutral words: "RSA không trả đơn"); `http`/`timeout`/any other reason ⇒ NO conclusion: run degraded with a reason ("chưa tra được RSA: lỗi kết nối/hết thời gian chờ — chạy lại sau"), no W1-02 hand-off (same as the no-Monitor path). Same for the invoice read (`s02a`): its failure never becomes `einvoice_not_read`; degrade. | W2 pack `authoring/` → regenerate `drafts/`? (only if bindings change) → finished via the one finish path (`/tmp/sr223/tools/finish_w2.py` recipe, see `docs/_handoff/ams-sr-22-3-aegis-stage-2-done.md`) |
| P2 (item 1): `asks_who` only on a real question about WHO did an action (NV nào / ai + thêm|sửa|xuất|huỷ|điều chỉnh … hoá đơn/MST/tên đơn vị); TADS-66986's text ("đơn tạo và hoàn tất lúc nào, HĐ đã xuất số mấy") must NOT match | same |
| P3 (item 2): neutral sentence for `order_not_found` (no "Monitor không có quyền") | same |
| P4 (item 3): evidence image — "Ghi chú" no longer repeats "Hình thức" (empty unless preview / unknown code) | same |
| Golden: add cases — 504/timeout ⇒ degraded no hand-off; gateway-refusal ⇒ (runtime) parks / degraded; asks_who negative with TADS-66986 wording; existing 11 stay green; `_broken` rc 1 | `services/tests/fixtures/workflow_golden/wf_ams_sr_22_3{,_broken}.jsonl`, mock `tools/mcp_mock/fixtures/lc-rsa-order-read.json` (add-only: a 504 case, e.g. …2207) |
| Tests | `services/tests/test_ams_2077_sr223_pack.py` (≤ 800 LOC) or a new `test_ams_2082_sr223_errors.py` |
| Version bump | `wf_ams_sr_22_3` 1.0.0 → 1.1.0 (check_pack_versions) |
- Exit gate: golden rc 0 / broken rc 1; regenerate idempotent; check_pack_versions rc 0; pack_lint 0 new; offline pytest failing list ⊆ baseline.
- Handoff: `docs/_handoff/ams-sr-22-3-fix-2082-stage-2-done.md`.

### Stage 3 — review (G8) → scan → B tests on CI (after merge+deploy) → commit/MR (B's call)

## CONSTRAINTS
G0 generic tier (runtime change serves every `item_actor_sso` / `for_each` user, not SR-22.3 only) · rule #1916 (no error-text parsing in packs) · no per-case code · finished pack never hand-edited · fixtures synthetic.
