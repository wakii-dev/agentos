# ams-inc-15-1-aegis — #2057 done (T-16, offline)

> Spec `docs/specs/ams-inc-15-1-aegis.html` Draft 5 (R-22, approved 2026-11-13) · issue #2057 · branch
> `fix/2057-ams-inc-15-1-aegis` (worktree `tmp/wt-2057`). Nothing committed / pushed.

## Change
INC-15.1 **1.3.1 → 1.3.2**: `s00_jira_get_issue` reads the ticket with `mcp_jira_jira_get_issue@1.0.3` on server
`jira` (`skill_owner_secret`, aegis client-pat, `X-Jira-Token`) — same skill/server as SR-10.1 — instead of
`mcp_jira_requester_read_jira_get_issue@1.0.1` on `jira-requester-read` (`runner_pat`). The aegis `lc-*` lookups keep
`token_strategy: user` (B: out of scope).

## Files
| File | Change |
|---|---|
| `docs/specs/_tools/dwf-tool-bindings.json` | `INC-15.1#0.tools` → `{"jira": ["jira_get_issue"]}`, note |
| `packs/drafts/ams-w2-…json` | `_steps` regenerated for INC-15.1 (only `s00` differs) + generator server `jira` (scratch `splice_draft.py`) |
| `packs/authoring/ams-w2-…json` | `pack.mcp_servers.jira` = W1/W6 declaration; `pack.pack_version` 0.2.0 (was only in the finished pack); INC-15.1 version 1.3.2 + `data_purpose`; `_comment` line |
| `packs/ams-w2-…json` | finished (`pack_from_template.finished`, minus pre-existing `shop_value` drift); differs from HEAD in INC-15.1, `mcp_servers` (+`jira`), `_comment` |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_15_1{,_broken}.jsonl` | mock server / records / call counts `jira-requester-read` → `jira` |
| `services/tests/_golden_fake_engine.py` | `bind_owner_credentials` binds only usages on servers that take a PAT (`pat_server_keys`) — review P2: INC-15.1 now mixes `user` aegis servers with the owner's `jira` |
| `services/tests/test_s3_w2_pack.py` | INC-15.1 out of `USER_TOKEN_ONLY`; version 1.3.2; calls `("jira","jira_get_issue")` + `skill_owner_secret` (800 LOC = budget) |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | regenerated (only rows of `jira` / `jira-requester-read` usage + ordering) |

## Evidence
```
golden wf_ams_inc_15_1.jsonl        rc 0 (strict 1.0, case_errors 0)
golden wf_ams_inc_15_1_broken.jsonl rc 1
golden wf_ams_inc_15_1.jsonl with origin/ci pack: rc 1 (red on revert)
finish_w2 second run: file identical · pack_lint W2: 0 findings · check_pack_versions --base origin/ci: rc 0
17 test files --noconftest -n 8: branch 23 failed / 757 passed / 6 errors = origin/ci (failing lists identical 29 = 29)
INC-15.1 / W2 pack / contracts doc tests (-k inc15|15_1|contracts): 15 passed
secret-scan (changed files): CLEAN
```

## Review (senior, sub-agent)
0 P0/P1. P2 PG publish test would raise `server_not_owner_secret` in the bind helper → fixed (helper above; offline failing list still = origin/ci, 29). P2 R-22 wording overstated → reworded (lookups still need the runner). P3 leftover `mcp_usage_strategies` row (INC-15.1 × jira-requester-read) — harmless, kept.

## Not verified
- PG tests (EKS Job): `scripts/test-eks.sh` fails at ECR `GetAuthorizationToken` (profile not allowed) — incl.
  `test_installs_per_workflow_tenant_and_publishes_only_once_bound` (INC-15.1 now needs an owner binding).
- T-17 (CI): after merge + deploy the 1.3.2 seed stays `tested` until the worker owner binds a Jira PAT for usage
  `s00_jira_get_issue` × `jira`; then TADS-66944 through W1-01 → W2: expect `s00` succeeded, stop at the first aegis lookup.
- Out of scope, noted in #2057: INC-03.1 has the same `runner_pat` ticket read; "phiên hết hạn" message for a runner
  without a session in an automatic run.

## Tên quy trình (B 2026-11-14)

- INC-15.1 1.3.3: tên mở đầu bằng mã như HR-12a: `INC-15.1 - Đơn hàng hủy nhưng không hoàn điểm Fsell – …`
  (cả `name` lẫn `definition.name`). Overlay `--finish` nhận khoá workflow mới `name`
  (`scripts/_pack_from_template_finish.py`, chữ rỗng bị từ chối; test
  `test_s1d_finish.py::test_an_authored_name_renames_the_workflow_and_its_definition`).
- `test_s3_w2_pack.py::test_only_author_data_differs_from_the_generator_draft` nhận tên do overlay đặt.
- Offline: danh sách test đỏ của nhánh ⊂ baseline `origin/ci` (6 vs 7, không đỏ mới).
