# mcp-aegis-jira-confluence — Stage 6b done (AD-11 blocker: co-host the aegis Atlassian mocks)

> Spec `docs/specs/mcp-aegis-jira-confluence.html` (AD-11 ✅, T-12 note) · branch `feat/sr10-jira-group`
> on top of the uncommitted stage-5/6 work · 2026-10-27 · NOT committed, NOT deployed, kind untouched,
> Playwright NOT run.

## Problem

R-21 `reflects` reads see writes of the SAME mock process only (`tools/mcp_mock/__init__._RUN_WRITES`).
On kind the 5 aegis mocks (jira, jira-write, jira-admin, confluence, confluence-admin) were 5 pods ⇒
a grant on `mcp-mock-jira-admin` was never seen by the read-back on `mcp-mock-jira`.

## Fix (generic, no per-case)

| File | Change |
|---|---|
| `tools/mcp_mock/multi.py` (NEW, 97 LOC, pure, no SDK import) | `parse_servers` (`--server` = one key ⇒ `None` single mode · `all` · `a,b,c` list; unknown/empty/duplicate ⇒ `MockFixtureError`), `checked_keys`, `wire_paths` (own `mcp_path` → key; two keys on one path ⇒ fail loud), `dialled_key`, `route(path, host, keys, paths)` |
| `tools/mcp_mock/server.py` (455→468) | `build_all_app(keys)` validates keys and dispatches via `multi.route`: (1) own wire path `/mcp/<key>…` → that key's app with the path UNCHANGED (= single pod); (2) `/<key>/…` prefix stripped (shared `mcp-mock`, unchanged); (3) Host `mcp-mock-<key>[.…][:port]` (the dialled Service) → that key's root routes (`/__stats`, `/__reset`, `/__fixture`, `/__records`, `/tools/…`, `/healthz`); else root `/healthz` + `/__stats` over all served keys (probes hit the pod IP). `main`: `--server a,b,c` ⇒ `build_all_app(keys)`; bad list ⇒ `parser.error`. |
| `tools/mcp_mock/selftest.py` (+18) | `_check_co_hosted`: every own-wire-path key (7: 5 Atlassian + lc-leave×2) co-hosted in one app answers `tools/list` byte-identical to its own pod. Runs in the image build gate. |
| `infra/kind/mcp-mocks.yaml` | 5 Atlassian Deployments → ONE `mcp-mock-atlassian` (1 replica, `args: --server jira,jira-write,jira-admin,confluence,confluence-admin`, pod labels `{app: mcp-mock, server: atlassian, role: mock-only, mcp-transport: aegis}`, same probes/resources/securityContext). The 5 Services keep names/ports, selector → `{app: mcp-mock, server: atlassian}`. Header comment updated (+ controls + "delete the 5 old Deployments once — apply does not prune"). lc-leave / lc-leave-request / inside / ssc / `mcp-mock` untouched. |
| `services/tests/test_mcp_mock_multi_server.py` (NEW, 229) | pure: parsing (one key / all / list order / 5 refusal cases), wire-path clash, 13 routing cases, manifest (the only list Deployment is `mcp-mock-atlassian`, its keys == the 5, replicas 1, every key has Service `mcp-mock-<key>` port 8000 selecting exactly that pod, `mcp-transport: aegis`). HTTP (needs SDK — `importorskip`): tools/list on `/mcp/<key>` multi == single + 403 without PAT (×5); cross-key reflects (jira-admin group → jira user-access; jira-admin role → jira project-role actors; confluence-admin → confluence bare array; other run sees nothing); Service-host controls (`/__stats` per key shape `{server, calls_by_run…}`, `/__fixture` + `/__reset` act on that key only, root `/__stats` covers all, `/healthz` per key). |
| spec | AD-11 caveat → ✅ resolved text; T-12 status note (rebuild image + apply + delete old Deployments before Playwright). |

**Callers unchanged:** `e2e/helpers/guideRun.ts` `mockControl` (`http://mcp-mock-<server>…:8000/__stats|__reset|__fixture`)
and golden `mock_servers` bases (`http://mcp-mock-jira-admin…:8000` + `/__stats`) work via rule 3 — the helper was NOT
edited. Every pack `base_url` `http://mcp-mock-<key>.agentos.svc.cluster.local:8000/mcp/<key>` unchanged (rule 1).

## Exit gate (real output)

```
$ source tmp/test-env.sh && .venv/bin/python -m pytest -n 0 -q -p no:cacheprovider services/tests/test_mcp_mock_catalog.py \
    services/tests/test_mcp_mock_contract.py services/tests/test_mcp_mock_multi_server.py services/tests/test_s3_w6_golden.py \
    services/tests/test_kind_aegis_egress.py services/tests/test_workflow_golden_run.py -rs
744 passed, 7 skipped in 95.57s      (7 skips = the HTTP tests of the new file: mcp SDK absent from .venv by design)
# the same file in a scratch venv WITH the SDK (mcp>=2.3 + pytest, py3.12; --noconftest, no PG needed):
$ <scratch>/mockvenv/bin/python -m pytest -o addopts="" --noconftest -q services/tests/test_mcp_mock_multi_server.py
30 passed
# red-when-removed: route() without rules 1+3 (old prefix-only dispatcher) → 12 failed, 18 passed (file restored, cmp OK)
$ .venv/bin/python -m tools.mcp_mock.server --selftest   → ModuleNotFoundError: No module named 'mcp' (expected; SDK not in .venv)
$ <scratch venv> python -m tools.mcp_mock.server --selftest → EXIT 0 … "selftest OK: all — 51 servers in one process",
  "selftest OK: co-hosted — 7 servers on their own wire paths, one process"
$ docker run --rm --network none -v $PWD/tools:/app/tools:ro mcp-mock:dev --selftest → EXIT 0, same last line
$ python -m tools.mcp_mock.server --server jira,nope → "server.py: error: unknown server(s) nope; have: …"
$ .venv/bin/ruff check tools/mcp_mock/{multi,server,selftest}.py services/tests/test_mcp_mock_multi_server.py → All checks passed!
$ kubectl apply --dry-run=client -f infra/kind/mcp-mocks.yaml → deployment.apps/mcp-mock-atlassian created (dry run),
  service/mcp-mock-{jira,jira-write,jira-admin,confluence,confluence-admin} configured (dry run); no error
$ scripts/secret-scan.sh <5 files> → BLOCK=0 WARN=0 INFO=0 CLEAN
```

## Deploy steps (D, not done here)

1. `docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev .` (selftest runs) → `kind load docker-image mcp-mock:dev --name agentos`.
2. `kubectl --context kind-agentos apply -f infra/kind/mcp-mocks.yaml`.
3. `kubectl --context kind-agentos -n agentos delete deploy mcp-mock-jira mcp-mock-jira-write mcp-mock-jira-admin mcp-mock-confluence mcp-mock-confluence-admin`
   (the old pods carry `server: <key>`; no Service selects them any more, but they keep running until deleted).
4. Then Playwright `aegis-access-grant.spec.ts` (happy cases should now end Hoàn thành).

## Out-of-list files / findings

- `tools/mcp_mock/multi.py` (new) + `selftest.py`: outside the stated list — unavoidable: the SDK is absent from the
  services venv, so the routing/parsing had to be a pure module to be tested there, and `server.py` has a 500-LOC
  budget; the selftest is the only gate that runs SDK code (image build).
- New tests in a new `test_mcp_mock_multi_server.py` instead of `test_mcp_mock_contract.py` (912 LOC, above the 800 test budget).
- **[P1, pre-existing from stage 6, not mine]** `tools/mcp_mock/__init__.py` is 662 LOC (HEAD 497) with no size baseline ⇒
  `lint-guardrails.sh --staged` will BLOCK the commit (§6.2). Needs a split (e.g. the R-21 reflects/ledger helpers into their
  own module) before committing.
