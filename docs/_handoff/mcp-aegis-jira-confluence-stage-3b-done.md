# mcp-aegis-jira-confluence — Stage 3b done (T-9: R-5, R-6, R-13, R-14, R-15, R-16 + coordinator adds)

> Spec `docs/specs/mcp-aegis-jira-confluence.html` · orchestrator `docs/_handoff/mcp-aegis-jira-confluence.md`
> 2026-10-27 · branch `docs/mcp-aegis-jira-confluence` · not committed · kind context `kind-agentos`.
> FE half: `docs/_handoff/mcp-aegis-jira-confluence-stage-3b-fe-done.md` (not touched here).

## §13.1 position

- Harness:
  - **Tool** (#2): the aegis transport tier reads a declared upstream 404 of a read as "absent", and dials at call time.
  - **Governance** (#5): `mcp_gate._enforces` accepts an implied guard; a skipped approval is recorded as skipped; the run-start gate checks per-run readiness.
  - **Orchestration** (#7): the declared degrade reason can say which precondition failed.
  - **Validation** (#3): every stop is a deterministic guard on read results. No LLM is involved.
- Canonical paths reused:
  - `mcp_client_hub._dial` → `mcp_wire.call_tool`.
  - `mcp_credential_gate.assert_run_ready`, the ONE run-door gate (Portal `POST /runs` + `v2 /workflows/{id}/run`, chat dispatch, hand-off).
  - `specs/run_terminal` (degrade), the `specs/guard` evaluator, `mcp_endpoints.resolve_active`, `config_integrations.get_platform_environment` / `get_mcp_aegis_base_url`.
  - The generator `--finish` (authoring overlay → finished pack), and the one golden harness.
- No new flag, endpoint, page or setting.

## Per item

| # | Status | What (generic rule) | Main files |
|---|---|---|---|
| 1 | ✅ | NEW `tools/mcp_aegis_result.py` is the aegis tier. It holds the ONE parser of `call failed, status: <n>` (`upstream_status`). A READ whose stored `output_schema` declares **`x-agentos-absent-on: [404]`** reads that status as its absent answer: the smallest object the contract accepts, i.e. `{}` or `{"items": []}` for each required array. A write never does. 401/403 upstream map to `auth` / `not_permitted`, so `refused_by_system` (R-11 b) applies; this is **unverified against real aegis**. `mcp_wire.tool_output(tool_error=…)` is a generic hook, wired only on the aegis branch of `_dial`. Mock: a fixture answer `{"$tool_error": "<text>"}` (`contract.MockToolError`) is served as `isError` + text, with no `_meta`, counted as a call and never as a write. The 5 aegis fixtures now use numeric users: 90001/90002 exist, 90099 answers the REAL Jira/Confluence 404 text. `jira_get_user_access` and `confluence_get_user_groups` declare `x-agentos-absent-on: [404]`. The golden fake engine applies the same hook. | `services/runtime/tools/mcp_aegis_result.py` (new), `mcp_wire.py`, `mcp_client_hub.py`, `tools/mcp_mock/{contract,__init__,server}.py`, `tools/mcp_mock/fixtures/{jira,confluence,jira-write,jira-admin,confluence-admin}.json`, `services/tests/_golden_fake_engine.py` |
| 2 | ✅ | **`_enforces`** keeps its old rules (guard `True`, or the same guard) and adds a third. A write is protected by an approval with guard `G` when every top-level `and`-conjunct of `G` is a conjunct of the write's guard, **parsed with `ast`, not string-matched** (NEW `specs/guard_algebra.py`). `||` fallbacks and `.0` index paths become placeholders named by their own text, so two different paths never compare equal. `X or G` and anything that does not imply `G` stay refused. Soundness check: every step `G` reads must be an ANCESTOR of the approval, so it was decided before it. **Skipped approval record**: a guard-false approval no longer writes an `approvals` row "approved by system". Instead the step row is `skipped` (`{"approval":"skipped","skipped":true,"reason":"guard_false"}`) plus one `approval.skipped` audit event, on both engines (NEW `approval_skip.py`). The blackboard is unchanged, so the command stream and replays are unchanged. **Degrade `cases`**: `degrade_when_skipped.cases = [{when, reason}]`. Every case whose `when` is true gives its reason with `${ref}` filled, where a list reads `a, b`. Without a match, the plain reason is used. Validated at load (`pack_checks`), in the pack schema (`WorkerPackDegrade.cases`) and by lint. NEW `specs/text_render.py` holds the ONE display rule, also used for approval payloads (embedded lists joined, `${x \|\| 'text'}` names an empty value). SR-10.1: approval guard `G = (not jira_project or s02a.name) and (not space_key or s02d.items) and (not jira_project or s02c_role_id.matched.0.id)`, and every grant/comment/hand-off guard is `X and G`. Messages: account missing per system, role missing (+ the project's roles), role empty, nothing requested. | `tools/mcp_gate.py`, `specs/guard_algebra.py` (new), `approval_skip.py` (new), `workflow.py`, `executor.py`, `executor_governance.py`, `specs/run_terminal.py`, `specs/text_render.py` (new), `workforce_seed/pack_checks.py`, `contracts/schemas/worker-pack.schema.json` + `contracts/generated/*` |
| 3 | ✅ | `assert_run_ready(..., inputs=…)` → `assert_bindings_ready` adds NEW `tools/mcp_run_readiness.py`. A step is ACTIVATED unless one inputs-only conjunct of its guard is cleanly false for these inputs; that test is sound. A system is NOT connected when it is `transport='aegis'` with no resolvable endpoint, or when the `mcp_endpoints` row for `AGENTOS_PLATFORM_ENVIRONMENT` exists and does not resolve (`planned` …). A server with no row is not judged. A deployment without the environment setting skips the registry rule and logs it (no new setting). The message names the system and the activating input labels: "Tailieu (thư viện tài liệu nội bộ) chưa được nối ở môi trường này. Bỏ trống ô «Group Tailieu cần add» để chạy phần còn lại của yêu cầu." It is wired at Portal `POST /runs` / v2 run, chat dispatch, and hand-off. Publish, schedule and ticket poll are unchanged (no inputs there). | `tools/mcp_credential_gate.py`, `tools/mcp_run_readiness.py` (new), `api/_run_start_service.py`, `api/routes_runs.py`, `intent/dispatch.py`, `triggers/targets.py`, `activities/handoff.py` |
| 4 | ✅ | `aegis_endpoint(server_key, row_base_url)` returns `<AGENTOS_MCP_AEGIS_BASE_URL>/mcp/<key>` when the setting is set, else the row's URL. The hub (`_dial`) and the seed writer (`writers._aegis_base_url`) share this ONE formula. **Switching kind→real no longer needs a re-seed.** | `mcp_aegis_result.py`, `mcp_client_hub.py`, `workforce_seed/writers.py` |
| 5 | ✅ (changed form) | Run inputs are not a JSON Schema document, so R-15 is the run-start gate of item 3. `definition.inputs[].required_with = ["space_key"]` on `group` gives "Có «Space Confluence cần phân quyền» thì cần nhập «Group cần add (Confluence)»." `group` is now `required: false`. **Versions:** the generator's hand-off union (`_pack_from_template_finish._required`) now also carries `required_with` inputs. So W1 still forwards `group`, and the **other 42 hand-off targets are byte-identical**. A cross-pack `--finish` changes ONLY `ams-w6-access-config-admin` (verified). No other workflow needed a bump. Without this, dropping `group` from the union removed the input from 42 workflows and W1-01 stopped extracting it. SR-10.1 → **1.3.1**. 1.3.0 was published on kind, and the platform's immutable-version trigger refused a text fix under the same number. | `scripts/_pack_from_template_finish.py`, `packs/authoring/ams-w6-access-config-admin.json` → `packs/ams-w6-access-config-admin.json` |
| 6 | ✅ | The SR-10.1 approval payload: title "Cấp quyền Jira/Confluence/Tailieu cho mã nhân viên ${username}". The summary gives the code, the Jira display name and the ticket. "Vì sao cần duyệt" gives Jira project+role, Confluence space+group, Tailieu group, and the groups the person already has (Jira, Confluence), with empty fields reading "không yêu cầu" / "—". The generator overlay now accepts an authored `payload` (merged by key, like `params`). | `_pack_from_template_finish.py`, authoring overlay |
| 7 | ✅ | Labels: `username` → "Mã nhân viên (tên đăng nhập Jira/Confluence)". `jira_role` → "Vai trò trong project Jira (vd: Users, Developers)". The run form shows labels only (`WorkflowRun.tsx` hint = type), so the example is in the label. | authoring overlay |
| a | ✅ | `GET /tasks` (`routes_tasks.list_pending_tasks`) selects `source_system`, so the FE card reads "Đăng ký PAT Jira" and links to `/my-connections?system=jira` (E2E-verified). | `api/routes_tasks.py`, `tests/test_routes_tasks_pending.py` (new) |
| b | ✅ | `_intent_chat._missing_inputs` maps each key through the loaded `definition.inputs` to `label or name`. On kind: "em cần thêm: Mã ticket Jira, Project Jira, Loại ticket, Mã nhân viên (tên đăng nhập Jira/Confluence), …". | `api/_intent_chat.py`, `tests/test_intent_chat_kinds.py` |
| 8 | ✅ | Kind redeployed and the E2E lane runs green: **10 passed**, details below. | `services/ui-v2/e2e/aegis-access-grant.spec.ts` (`helpers/guideRun.ts` unchanged) |
| 9/c | ✅ | Guide §4b updated: the "đợt sau" items are replaced by the real behaviour; numeric-code wording; message-table rows (account / role / role empty / nothing requested / Tailieu not connected / Space without Group); the PAT task is one button; no re-seed needed; the summary row is 1.3.1. 06, 09, 10 and 11 are new or retaken screenshots, all retaken in the final run. | `docs/guide/digital-worker-team-test-guide.html`, `docs/guide/assets/aegis-access-grant/*.png` |

Also regenerated: `docs/integrations/mcp-tool-contracts.html` (the fixture contracts changed). Two test files from earlier stages pinned pre-aegis facts and were aligned (test-only):
- `test_s1_w6_pack.py`: the PAT strategies, plus installing `library-atlassian-aegis` / `library-table`.
- `test_mcp_mock_catalog.py`: aegis-shaped catalog servers publish no annotations and are outside the gateway contract.

Both failed before this stage, from stage 2.

## Tests that go red when the fix is removed (mutation run, each restored)

```
RED  hub 404→absent hook off            test_mcp_aegis_transport: 3 failed
RED  R-14 env ignored                   test_mcp_aegis_transport: 3 failed
RED  _enforces implied rule off         test_mcp_gate + test_s3_w6_pack: 6 failed
RED  _enforces ancestor check off       test_mcp_gate: 1 failed
RED  skip record off (approved row)     test_mr_f_hitl_idempotency: 2 failed
RED  degrade cases off                  test_run_terminal_degrade + test_s3_w6_golden: 6 failed
RED  run readiness inputs ignored       test_mcp_run_readiness: 5 failed
RED  inputs-only conjunct rule off      test_mcp_run_readiness: 1 failed
RED  widen required_with off            test_s1d_finish/test_s3_w6_pack: 1 failed
RED  tasks source_system off            test_routes_tasks_pending: 1 failed
RED  chat labels off                    test_intent_chat_kinds: 1 failed
RED  fake engine absent rule off        test_s3_w6_golden: 3 failed
```

## Exit gate (outputs)

```
pytest -n 0 (37 files, every changed module + its neighbours: aegis transport, wire, gate, degrade,
  readiness, W6 pack/golden, mock contract/catalog/records/credentials, routes_tasks, intent chat,
  executor, HITL idempotency, approval fail-closed, ma3b, temporal governance, pre_action, person PAT,
  catalog aegis, pack lint, finish, library defs, pack schema, gate runs/doors, handoff, ticket poll,
  session-required, er2 run options, s1/s3 W5/W6/W7 packs, cross-domain, device approvals)
  → 752 passed, 4 skipped (+ the 2 test_s1_w6_pack fixes → 9 passed; test_mcp_mock_catalog 231 passed)
test_mcp_tool_contracts_doc + test_mcp_requirements_doc → 10 passed
golden SR-10.1 (fake engine, both tenants): exit 0, 6 cases, decision_strict 1.0, unapproved_writes 0,
  evidence_rate 1.0; _broken set exit 1 (as designed)
  cases: confluence_only · jira_project_role (Group EMPTY, R-15) · jira+confluence+tailieu · ams_rejects ·
  target_account_missing (90099: human_approvals 0, s03 skipped, both sentences) · jira_role_missing
  (human_approvals 0, "Project TADS không có vai trò 'Testers'. Các vai trò có sẵn: Administrators, Developers, Users.")
scripts/pack_lint.py packs/ams-w6-access-config-admin.json → OK (0 finding(s))
cross-pack --finish (checked-in drafts + every overlay) → only ams-w6-access-config-admin changed
ruff (all changed .py) → All checks passed · scripts/lint-guardrails.sh → PASSED WITH WARNINGS (no BLOCK)
size: mcp_client_hub 483, mcp_wire 473, tools/mcp_mock/__init__ 497, _run_start_service 500 (≤500);
  executor 617 ≤ ceiling 619; workflow 2079 ≤ 2218; tests ≤ 800
ui-v2: npm run check:e2e ok · eslint --quiet e2e/aegis-access-grant.spec.ts ok
playwright --project=aegis-access-grant (E2E_GUIDE_SHOTS=1) → 10 passed (1.4m)
secret-scan.sh <changed files + 12 PNGs + regenerated doc> → BLOCK=0 WARN=0 CLEAN
```

## E2E lane (kind, through the ingress) — 10 passed

| Case | Result |
|---|---|
| 1–2 | Both people register their PATs. |
| 3–4 happy path | chat → form → `awaiting_approval` with 0 writes → AMS approves → `succeeded`. Writes role 1 / group 1 / comment 1; comment "Đã phân quyền cho 90001 …". |
| AMS rejects | `outcome=rejected`, 0 writes. |
| **90099** (account missing) | `degraded` **without an approval**: 0 pending phiếu. The note reads "Không tìm thấy tài khoản 90099 trên Jira. … · … trên Confluence. …". 0 writes. Kind DB for that run: 0 `approvals` rows, `s03_approval` = `skipped`, audit `approval.skipped` by `system`. |
| **Role `Testers`** (Jira only) | `degraded`, no phiếu, note "Project TADS không có vai trò 'Testers'. Các vai trò có sẵn: Administrators, Developers, Users.", 0 writes. |
| **Jira only, Group empty** | approve → `succeeded`, role 1 / group 0 / comment 1. |
| **Tailieu not connected** | `admin.platform` sets `doc-library`/`ci` = `planned` through `PUT /api/admin/mcp/endpoints/doc-library/ci` (the real "Kết nối hệ thống" data path). Portal **Chạy** with Group Tailieu returns **409** and the form shows the sentence; no run is created. The `finally` block restores `ready` (kind mock URL, `auth_method pat`). |
| AMS without Jira PAT | `awaiting_login` → AMS registers → `succeeded`. |
| Runner revokes PAT | `awaiting_login`. The **Việc chờ tôi** card has ONE button "Đăng ký PAT Jira" → `/my-connections?system=jira` → register → resumes. |

Screenshots (described by a sub-agent; the main context never opened an image):
- **06**: the approval dialog with title, summary and "Vì sao cần duyệt". No raw `''` or `${}`.
- **09 / 10**: the stop sentences.
- **11**: the refusal under the form.
- No PAT, email or phone appears in any frame.
- **08b** also shows an unrelated stale `chat_confirm` card from another lane, whose field label reads literally **"undefined"** (FE bug, see below).

## Kind state changes (for B)

- Mock image rebuilt and loaded; `mcp-mock-*` restarted. `deploy-fast api worker` was run twice, then `api` once.
- **`AGENTOS_PLATFORM_ENVIRONMENT` was missing on the live api/worker pods.** It is in `values-local.yaml`, but the deployments were last rolled without `--helm`. I set it to `ci` with `kubectl set env` on `agentos-api` and `agentos-worker` (kind only; it equals the overlay). On CI it must be in `env.ci` for api + worker (ci-factory-test-handoff D-3). Without it, the R-6 registry rule is skipped (logged).
- **Catalog rows win over contracts by design** (`pack_tools`: a row is never rewritten from the contract). To pick up `x-agentos-absent-on`, I deleted the 4 rows `jira.jira_get_user_access` / `confluence.confluence_get_user_groups` (fptshop, long_chau) and re-seeded W6. **Any environment that already seeded these servers needs the same refresh** (CI has not deployed this branch yet).
- W6 re-seeded: `wf_ams_sr_10_1.fptshop` published **1.3.1** (1.3.0 is also there, superseded), owner still `finance.lead`.
- Registry row `doc-library`/`ci` = `ready` (mock URL); before the lane the table was empty.
- 3 stray `awaiting_approval` SR-10.1 runs from failed lane attempts were cancelled via `POST /runs/{id}/cancel`.

## Decisions taken (for spec §Design / B)

- **D-3b-1 — the skipped-approval record is platform-wide.** No guard-false approval anywhere writes an "approved by system" row any more. Consequences:
  - The `status='approved'` queries (`workers.pre_action`, `WorkerRuntime._enforce_risky_preconditions`, `mcp_egress_guard.load_approval_evidence`) are no longer satisfied by a skip. That matches their contract ("a human approval cleared the run"), but it is a behaviour change for any workflow that relied on it.
  - A skipped approval no longer writes a contribution.
  - Four tests that pinned the old row were updated: `test_executor`, `test_mr_f_hitl_idempotency` ×2, `test_approval_no_guard_failclosed`, `test_ma3b_dag`.
- **D-3b-2 — display text.** Approval payload strings embedding refs now render lists as `a, b` and support `${x || 'text'}` (`text_render.resolve_display`) on both engines. Full-match values keep their type. Tool arguments are untouched.
- **D-3b-3 — `jira_role` has no `required_with`.** Adding it would widen the W1 hand-off union and change 42 workflows. An empty role stops before the approval with its own sentence instead.
- **D-3b-4 — R-6 readiness for a server without a registry row is "not judged".** Otherwise every kind and CI run of an unregistered server would be blocked.

## Open items / proposed ledger rows

- **P2** — The W1 hand-off forwards only required (+`required_with`) inputs. `space_key`, `jira_project`, `jira_role` and `doc_group` never reach SR-10.1 from W1-01, so a W1-dispatched SR-10.1 can only end "Chưa cấp quyền nào: yêu cầu chưa nêu …". This predates stage 3b. B: should the dispatcher extract optional target inputs too?
- **P2** — A Confluence user who exists but has 0 groups reads as absent, because aegis returns the same `[]`. In practice every user has the default group. Documented in the guide.
- **P2** — Latent: a skipped approval keeps `{"status":"auto_approved"}` on the blackboard, so a `degrade_when_skipped` declared ON an approval (the generator's human-task placeholders) never fires on Temporal or the golden engine. Changing it changes downstream guard inputs and needs a `workflow.patched` id. Not touched.
- **P3** — `operation_errors` prefixes (from the FE handoff) are still in the stored errors.
- **P3** — The FE `/tasks` list shows a `chat_confirm` task whose field label is literally "undefined" (screenshot 08b, stale task from another lane). This is for the FE owner.
- **P3** — `/approvals` list items whose payload has no title still show the step id ("S03 approval") — FE fallback.
- **Unverified on real aegis:** the mapping of upstream 401/403 tool errors (`call failed, status: 403`) to `auth` / `not_permitted`. Only the 404 shape was probed.
- **Not done here (orchestrator):**
  - spec §Changelog / §Tasks T-9 status and §Design autonomous decisions (above);
  - `docs/project/tracker.md` + `tracker.html`;
  - the ledger rows above;
  - the EN guide has no SR-10.1 section (the team-test guide is VN only).
