# mcp-aegis-jira-confluence — Stage 3 done (R-8a, R-10, R-13, R-14)

> Spec `docs/specs/mcp-aegis-jira-confluence.html` · orchestrator `docs/_handoff/mcp-aegis-jira-confluence.md`
> 2026-10-27 · branch `docs/mcp-aegis-jira-confluence` · not committed · kind context `kind-agentos`.

## §13.1 position

- Harness: **Orchestration/Security boundary** (the Portal run door has to carry the requester's
  bearer and the worker into the run), **Security** (the approver bearer's vault binding), **Validation/UX**
  (the run page shows the platform's own sentence for a parked or stopped run, R-13 b). Guide and contracts doc: R-10, R-13 c.
- Canonical paths reused: `POST /runs` `start_run` (bearer → `vault_requester_token`), `mcp_user_token`
  vault slots, `RunResult` page notes (same pattern as the rejection note), the lane `team-guide-sample`
  as the template for the new lane, and the generator `build_mcp_tool_contracts.py`.

## 1. Deploy and top-down verification (§5.8)

The kind DB had **no factory data** (only `inside`, `lc-inside-service`, `ssc` servers; no library). The
shared `mcp-mock` and `agentos-mcp-gateway` were **not deployed** either. I did B's kind preparation with the
canonical commands:

| Step | Command / door | Result |
|---|---|---|
| Image + deploy | `./scripts/deploy-fast.sh api worker ui-v2` (later `api`, `api worker`, `ui-v2` after the fixes) | all rolled out, 0 restarts |
| Mocks | `docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev .` + `kind load` + `kubectl apply -f infra/kind/mcp-mocks.yaml` | `mcp-mock`, `mcp-mock-{jira,confluence,jira-write,jira-admin,confluence-admin,lc-inside-service}` Running |
| MCP gateway | as `install-all.sh` §10d: `helm upgrade --install agentos-mcp-gateway … -f values.yaml -f values-local.yaml` (image `cr.agentgateway.dev/agentgateway:v1.6.0` pulled + kind-loaded) | Running |
| Library | runbook S-1a loop in the api pod (40 packs incl. `library-atlassian-aegis`): install `--owner-sub admin.platform` → `maintainer_cli trial` → publish `--maintainer-sub` | **120 × rc 0** |
| Workers | `seed_worker_pack.py --pack ams-w1-ticket-coordination` / `ams-w6-access-config-admin` | rc 0; SR-10.1 `tested` (needs owner binding of Tailieu, by design) |
| Owner on kind | pack owner `khoipd` is not a local realm user. The fptshop rows of `workers`/`workflows` (W1, W6) were set to `finance.lead` by **SQL**, because no fptshop user may call `POST /workers/{id}/transfer` (same gap as OQ-E4-3). long_chau was left at `khoipd` | — |
| Owner connections | admin `PATCH /admin/mcp/servers/{doc-library,jira-confluence}` credential headers (runbook S-2 step 1) → finance.lead registers **fake** owner PATs + binds them for `wk_ams_w6.fptshop` (doc-library) / `wk_ams_w1.fptshop` (jira-confluence) → re-install | `wf_ams_sr_10_1.fptshop` **published 1.2.0**, `wf_ams_w1_04.fptshop` published |
| Poll | `temporal schedule toggle --pause tpoll:fptshop:wf_ams_w1_01.fptshop#ticket0` (unseeded mock ⇒ stray runs, as E2E-3/4) | paused |

Evidence (final state):
```
healthz 200 · / 200
pods agentos-{api,bff,edge-gateway×2,mcp-gateway,ui-v2,worker,worker-browser} + 9 mcp-mock-* : 1/1 Running, 0 restarts
mcp_servers fptshop: confluence|aegis|runner_pat|confluence · confluence-admin|aegis|approver_pat|confluence ·
  jira|aegis|runner_pat|jira · jira-admin|aegis|approver_pat|jira · jira-write|aegis|runner_pat|jira
  (base_url http://mcp-mock-<key>.agentos.svc.cluster.local:8000/mcp/<key>; same for long_chau)
mcp_server_tools fptshop: jira {jira_get_issue,jira_get_user_access,jira_list_project_roles} · confluence {confluence_get_user_groups}
  · jira-write {jira_add_comment} · jira-admin {jira_add_user_to_project_role} · confluence-admin {confluence_add_user_to_group}
workflow_versions wf_ams_sr_10_1.{fptshop,long_chau} 1.2.0
api log: 0 tracebacks (30 min). worker log: only AwaitingLoginError tracebacks = the expected park + Temporal
  retries (stage-1b open item 5).
```

## 2. Playwright lane `aegis-access-grant` (through the ingress, real Keycloak/BFF/SSE/Temporal/DB, aegis mocks)

`services/ui-v2/e2e/aegis-access-grant.spec.ts` (project in `playwright.config.ts`). Shared login/run/mock helpers
were extracted to `e2e/helpers/guideRun.ts`, and `team-guide-sample.spec.ts` now imports them (DRY, no behaviour change).
Fake PATs `mock-pat-not-real-<system>-<role>`. The lane revokes both users' Jira/Confluence PATs before and after, and
resets the 5 mocks first. Mock records are read from the worker pod (`/__stats` `calls_by_run`).

```
$ cd services/ui-v2 && PLAYWRIGHT_BASE_URL=https://agentos.test:8443 npx playwright test --project=aegis-access-grant
[guide] happy run=run_cf469624bcbb4b5f writes={"role":1,"group":1,"comment":1} comment=…"Đã phân quyền cho nv.mau01 theo y…
[guide] reject run=run_4d0155d730384ac4 status=succeeded outcome=rejected
  7 passed (1.1m)
```

| # | Case (guide step) | Result |
|---|---|---|
| 1 | Runner, **Kết nối của tôi**: options contain "Jira" and "Confluence", never `jira-admin`/`jira-write`/`confluence-admin`; registers both PATs (201; response and DOM never contain the PAT) | ✅ |
| 2 | Approver registers own Jira + Confluence PATs (`finance.approver` has `mcp.credential.manage`) | ✅ |
| 3–4 | Chat `/kb-chat` "phân quyền Confluence space cho user mới" → link "Mở «…» để nhập thông tin" → form → **Chạy** → `awaiting_approval` with 0 writes → approver **Phiếu duyệt** → **Đồng ý duyệt** → **succeeded / Hoàn thành**; mock: `jira_add_user_to_project_role` 1, `confluence_add_user_to_group` 1, `jira_add_comment` 1 (comment names nv.mau01 + request); hand-off child `wf_ams_w1_04` started (parks on its own approval) | ✅ |
| N1 | AMS **Từ chối** ⇒ outcome `rejected`, "Bị từ chối duyệt", 0/0/0 writes | ✅ |
| N2 | User `nv.moi01` ⇒ approve ⇒ **degraded / Dừng có lý do** with the "Chưa cấp quyền nào: không tìm thấy tài khoản…" note; 0 grant calls. **Will be redone in 3b** (aegis really answers a tool error 404, per the coordinator's probe; R-5 rework). Only the minimum needed to pass is asserted | ✅ (current behaviour) |
| N3 | **AMS without Jira PAT** ⇒ after approval the grant step parks `awaiting_login` with "finance.approver chưa đăng ký PAT Jira…", 0 writes; AMS registers ⇒ run resumes ⇒ **succeeded**, 1/1/1 | ✅ |
| N4 | Runner revokes Jira PAT (UI **Thu hồi** → **Xác nhận thu hồi**) ⇒ run `awaiting_login`; run page note + **Việc chờ tôi** task carry "chưa đăng ký PAT Jira"; registering again ⇒ resumes to `awaiting_approval` (then rejected for cleanup) | ✅ |

Not driven on kind: **403 with a PAT** (the mock has no "PAT valid but forbidden" mode; covered by stage-1b unit
tests), the **Tailieu** branch (owner secret; golden only), **Confluence-only / Jira-only** (golden only).

Screenshots (`E2E_GUIDE_SHOTS=1`, Desktop Chrome 1280×720, animations disabled), in
`docs/guide/assets/aegis-access-grant/`: `01-my-connections` · `02-registered` · `03-chat` · `04-form` ·
`05-run-awaiting-approval` · `06-approval` · `07-run-done` · `08-run-waiting-pat` · `08b-task-register-pat` ·
`09-run-stopped-user-not-found`. Sub-agents described them (main context never opened an image). There is no PAT,
email or phone number in any of them. `08b` also shows one unrelated stale task card from another lane (environment residue).
`01` was retaken after the description reported a faded frame; the retake was not re-described.

## 3. Bugs found and fixed (§13.3)

| # | Symptom on kind | Root cause (tier, file) | Why not caught | Fix (generic, one place) | Test red-when-removed |
|---|---|---|---|---|---|
| F1 | Every Portal-started SR-10.1 run failed at s01: "Không xác định được nhân viên số của lượt chạy để đọc mã truy cập." | Orchestration/Security boundary. `routes_v2_workflows.v2_run_workflow` (the Portal's "Chạy" door) calls `start_run(req, p)` directly, so `start_run`'s own `creds=Depends(bearer)` is never resolved. The result: the requester's bearer is never vaulted and the workflow's `worker_id` is never stamped. This breaks every `user` / `runner_pat` / `approver_pat` tool on that door (pre-existing; first exercised now) | Unit tests passed `worker_id` explicitly; API-direct runs (`POST /runs`) work | `v2_run_workflow` takes `creds = Depends(bearer)` and forwards `creds=creds` | `test_er2_run_execution_options.py::test_v2_run_forces_trust…` asserts creds forwarded — fix removed ⇒ 1 failed |
| F2 | After the approval the grant failed with "Không còn phiên đăng nhập của finance.approver để gọi jira-admin" | Security. `mcp_person_pat.vault_approver_bearer` bound the approver slot to `runs.worker_id`, which `POST /runs` never fills (NULL). The grant step reads it as the workflow's worker (the dispatch stamp), so the vault denied the service read | Test seed fills `runs.worker_id` | Bind to `COALESCE(NULLIF(runs.worker_id,''), workflows.worker_id)`, the same worker the dispatch stamps | new `test_approver_bearer_binds_the_workflows_worker_when_the_run_row_has_none` — fix removed ⇒ 1 failed |
| F3 | A run parked on a missing PAT, or stopped with a reason, showed its sentence only as truncated raw log lines (`error=[?:fetch] …`). This failed R-13 b | UX (ui-v2 `pages/RunResult.tsx`): the run's `error` was rendered only for `failed` | — | For `awaiting_login` / `degraded` the page shows `run.error` verbatim in a status note under the title (same pattern as the rejection note) | `RunResult.test.tsx` +3 cases — rule removed ⇒ 2 failed |

## 4. R-14 (prod-like) — grep finding

Path exercised: `routes_v2_workflows` → `start_run` → `mcp_call` → `mcp_client_hub._resolve_token` →
`mcp_person_pat.person_identity` → `mcp_wire` (aegis) · decide → `vault_approver_bearer` · `writers._seed_servers`.
```
grep -n -iE 'mock|mcp-mock|nv\.mau|nv\.moi|"jira"|"confluence"|jira-admin|confluence-admin|jira-write' <those files>
→ only comments (hub/wire/credentials_url) and writers.py docstrings about the pack's mock base_url fallback.
  contract_trial.py hits are the maintainer's offline contract trial (governance, by design), not the run path.
```
No branch on a mock or server name. Switching to real aegis:
1. Set `AGENTOS_MCP_AEGIS_BASE_URL` on the api (already in `env.ci`).
2. **Re-seed the W6 pack.** The URL is written into `mcp_servers.base_url` at seed time (`writers._aegis_base_url`), so
   changing the env alone does not move existing rows.
3. Each person registers their real PAT.
4. Plus OQ-1 (aegis grants the v3 client).

## 5. Docs (R-10, R-13 c)

- `docs/guide/digital-worker-team-test-guide.html` (VN; **there is no EN version of this guide**):
  - New **§4b "SR-10.1 — Xin quyền Jira, Confluence (hướng dẫn từng bước)"** covering who does what (người xin quyền · AMS duyệt · người kiểm thử).
  - Step 0 (PATs) and steps 1–7 with 10 screenshots.
  - A table of every message: meaning and what to do next.
  - The test-case table and the mock data.
  - The "switch to aegis thật" checklist: env + re-seed, OQ-1, real PATs for both people, test ticket/project/space, 2 target accounts, realm roles, Tailieu owner connection.
  - A CI safety callout: writes to the REAL Jira/Confluence, test project/space only, remove grants after, revoke PATs.
  - The current limitations.
  - The SR-10.1 row of the AMS table is updated to 1.2.0 with the new inputs; there is a pointer in §2 "Kết nối"; the TOC and date are updated.
- `docs/guide/user-guide.html` + `agentops-user-guide.html`:
  - Run page: a bullet on the run's own sentence note (F3).
  - Kết nối của tôi: a new subsection "Hệ thống dùng PAT của chính người chạy / người duyệt" covering one entry per system, no binding, auto-resume on registration, and refused PAT.
- `docs/integrations/mcp-tool-contracts.html` regenerated with `docs/integrations/_tools/build_mcp_tool_contracts.py`. It now covers 38 systems / 110 tools, including the 5 aegis servers; `test_mcp_tool_contracts_doc` + `test_mcp_requirements_doc` 10 passed.
- **Not done here (commit-time, orchestrator):** `docs/project/tracker.md` + `tracker.html` (rule [H]) and the ledger rows below.

## 6. Exit gate

```
pytest (-n 0, related only): test_er2_run_execution_options test_v2_upload_access test_mcp_person_pat
  test_mcp_tool_contracts_doc test_mcp_requirements_doc → 37 passed
ruff (changed .py) → All checks passed · scripts/lint-guardrails.sh → PASSED WITH WARNINGS (no BLOCK)
ui-v2: vitest src/pages/RunResult.test.tsx → 5 passed · npm run check:ts → ok · npm run check:e2e → ok ·
  eslint --quiet (changed FE/e2e files) → ok
playwright --project=aegis-access-grant → 7 passed (1.1m)
secret-scan.sh <changed files + 10 PNGs> → BLOCK=0 WARN=0 INFO=4 CLEAN
```

## 7. Remaining gaps / for B and 3b (proposed ledger rows)

- **P1 — approval shows no evidence.**
  - The SR-10.1 phiếu says only "Lấy duyệt: AMS xác nhận trước khi thực hiện" plus the run id. Its title is the step id "S03 approval".
  - It does not show the target account, existing groups, or project/role/space.
  - The approver CAN open the run (`GET /runs/{id}` 200, step outputs show `nv.mau01`, active, groups), but nothing links it.
  - Fix home: the pack's approval `payload` already goes through template resolution (`workflow.py` `_resolve(step.payload)`), so `title` + `why` with `${username}`, `${s02a_jira_get_user_access.display_name}`, `${s02d_confluence_get_user_groups.items}` and so on would render in the dialog.
  - This needs a workflow version bump, so it belongs in 3b's bump.
- **P2** — `/tasks` "Cần đăng ký PAT …" card (task type `login_required`) renders an input "Đăng nhập hệ thống *" + chip `login_required`; for a PAT wait there is nothing to type. The guide says to ignore it.
- **P2** — "Tóm tắt kết quả" is empty on SR-10.1 runs; the log shows raw event names (`run_result narrative_status=none`, `error=[?:fetch] …` prefix on the AwaitingLoginError text).
- **P3** — the chat reply lists raw input keys ("em cần thêm: issue_key, project_key, …").
- **P2** — kind/CI prep: no fptshop identity may transfer a worker/workflow owner (OQ-E4-3 again). I used SQL on kind. The pack owner `khoipd` does not exist in the local realm.
- **P3** — Temporal retries `AwaitingLoginError` (default 3 attempts) before parking ⇒ noisy worker tracebacks (stage-1b item 5).
- 3b items: N2 (`nv.moi01`) behaviour and copy are rewritten by the 404 normalisation + R-5; R-15 (Group optional), R-16 (wrong role ⇒ stop before approval) are not in this stage; the guide marks all three as "đợt sau".

## 8. Kind state left behind

- Library: 40 packs published in both tenants. W1 + W6 installed.
- fptshop W1/W6 workers + workflows are owned by `finance.lead`. Fake owner PATs (`kind-owner-doc-library`, `kind-owner-jira-confluence`) are bound.
- `wf_ams_sr_10_1.fptshop` 1.2.0 and the W1 workflows are published. The W1-01 poll is paused. `agentos-mcp-gateway` is installed.
- The lane's personal PATs are revoked; leftover W1-04 child runs and probe runs are cancelled.
