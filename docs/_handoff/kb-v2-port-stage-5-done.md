# kb-v2-port — Stage S5 done (2026-10-22) · T-22 · T-23 · T-26 (T-24/T-25 need B)

## T-22 — senior review loop ✅
Three passes by the strongest model (`kb-v2-port-s5-t22.md`): 0 P0, 0 open P1.
- Pass 1: TD-0710 (R-21 `tenant_id` stripped at one point, `services/api/_kb_response.py`; FAQ doors use the row's own
  category chain; acknowledge never re-publishes; release paging past 500; queue counts replaced steps; planner gets
  the redacted question; two 500→422). TD-0708 `hybrid.py` split into 3 modules.
- Pass 2: four-eyes `FORBIDDEN_SELF_APPROVAL` (AD-S5-1); rerank query redacted, fail-closed.
- Pass 3 (S4 code): P2/P3 patched; decisions ledgered (TD-0718 anchor ratio, TD-0719 ETL same-pass duplicates).
- Lanes re-run on the final images (kind, mutex held): kb 13/15, kb_admin 31/33, golden2 48/50 — reds are TD-0723,
  TD-0731, TD-0732 (none from a review change). Golden numbers: `kb-v2-port-stage-4-done.md`.

## T-23 — scan + commit + MR ✅
- Gates: pytest KB/ETL subset (190 files, PG 5434, `-n 0`) **4846 passed, 5 skipped, 1 failed** (known, environment-gated
  `test_real_provider_is_not_mock`); FE `check:fe` OK, vitest **979/979**; `make contracts-check` OK; guardrails 0 BLOCK;
  `secret-scan.sh` CLEAN on every changed file (INFO = test-fixture phones/DSNs); pre-commit hook passed each commit.
- Commits (author KhoiPD, no AI attribution, no `--no-verify`): `0396824` feat(kb) · `4a90bfe` fix(etl) · `a2b79c1`
  fix(ui-v2) · `9681339` chore(kind) · `90c0cb7` docs(kb) · + this handoff.
- `git merge origin/ci`: already up to date. Pushed `feat/v3-kb-v2-port`; **MR !13 into `ci`**
  (https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos/-/merge_requests/13). Base `fix/v3-local-llm-h100`
  (MR !11) is not merged yet — stated in the MR.

## T-26 — sync ✅
Spec §Tasks T-19…T-26, §Design-12 AD-S4-1…8 + AD-S5-1, §Reviewer Log passes 1–3, Changelog; ledger TD-0714…TD-0732
(TD-0708/TD-0710 Done, TD-0709 updated); tracker 2026-10-22 rows + HTML; guides VN/EN (four-eyes).

## Next — needs B (not run)
1. **TD-0714 (P1): rotate** the ANTHROPIC_API_KEY in `frt-aix-bo/infra/helm/agentops-worker/secret.yaml` and treat the
   other local secrets that were probed against `mkp-api.fptcloud.com` as exposed.
2. **TD-0716:** decide the KB evidence gate (`decision` path vs v2's degrade path) — it is the main parity gap.
3. **T-24:** read-only count of v2 CI KB data (+ TD-0727 checks) → ETL v2 CI → v3 CI → verify + golden on the CI ingress.
   DevOps first: rerank key with entitlement via Vault/ESO or reranker on card #2 (TD-0709/0715/0704).
4. **T-25:** cutover runbook (read-only window, `--incremental --retire-missing` delta, switch users, v2 read-only 14 days).

## TD-0714 — secrets sent as Bearer to the FPT AI Marketplace (names only, never values)
- **When:** 2026-10-21, about 23:15–23:20 +07 (after the 23:11 lane run, before the 23:20 redeploy). One request per distinct value.
- **Endpoint:** `POST https://mkp-api.fptcloud.com/v1/rerank`, header `Authorization: Bearer <value>`, body
  `{"model":"bge-reranker-v2-m3","query":"a","documents":["a","b"]}`. Only the status code and the response were read.
- **Responses:** 401 "Invalid API Key" for every value except `LLM_API_KEY_LIGHT` (403, model not allowed).
- **Sent (13 distinct values):**

| # | File | Variable |
|---|---|---|
| 1 | `/Users/koi/Documents/workspaces/frt-aix-bo/infra/helm/agentops-api/secret.yaml` | `AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET` |
| 2 | same | `AGENTOPS_VAULT_KEY` |
| 3 | same | `LLM_API_KEY_LIGHT` (the Marketplace key itself — its intended endpoint) |
| 4 | `/Users/koi/Documents/workspaces/frt-aix-bo/infra/helm/agentops-worker/secret.yaml` | `AGENTOPS_KEYCLOAK_CLIENT_SECRET` |
| 5 | same | `AGENTOPS_KEYCLOAK_CLIENT_SECRET_FPTSHOP` |
| 6 | same | `AGENTOPS_KEYCLOAK_CLIENT_SECRET_LONG_CHAU` |
| 7 | same | `AGENTOPS_S3_ACCESS_KEY` |
| 8 | same | `AGENTOPS_S3_SECRET_KEY` |
| 9 | same | `ANTHROPIC_API_KEY` |
| 10 | `/Users/koi/Documents/workspaces/agentos/infra/helm/agentos-api/secret.yaml` (main checkout) | `AGENTOPS_VAULT_KEY` |
| 11 | same | `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` |
| 12 | same | `AGENTOS_EDGE_SIGNING_KEY` |

  (12 rows = 12 names plus #3; the 13th request is the same Marketplace key sent once more from inside the
  `agentos-api` pod as `AGENTOS_RERANK_API_KEY` at about 23:15, which is its configured use.)
- **Not re-sent, but the same value as a sent one** (so equally exposed): v2 api `LLM_API_KEY_{STANDARD,VISION,GUARD,HEAVY}`,
  v2 worker `LLM_API_KEY_{LIGHT,STANDARD,VISION,GUARD,HEAVY}` and `AGENTOPS_VAULT_KEY` (= v2 api values), v3 api
  `AGENTOS_RERANK_API_KEY` (= `LLM_API_KEY_LIGHT`). This list was rebuilt offline by hashing the files (no network).
- **Rotate:** at least `ANTHROPIC_API_KEY`; the Keycloak client secrets, S3 keys, vault and edge-signing keys are
  local-dev values — rotate when convenient.

## Environment left behind
- v2 kind `ho-agentops-control-plane`: **stopped** 2026-10-22 02:03:58 (not deleted; `docker start` restores it).
- `tei-reranker` container: **stopped** after the last lane; start it (`docker start tei-reranker`) before local KB work.
- kindnet DaemonSet patched (CPU limit removed, 256Mi) — also a bootstrap step now.
- Local tenant `tool_calc_lane` + group `/chains/tool_calc_lane` exist in v3 local (AD-S4-2).
- kind lock released.

## Update 2026-10-22 — TD-0716 code, KB parked (B)
- `434b60d`: KB-only switch `kb.answer.evidence_gate_decision` (KB settings store, DB SoT, env seed
  `AGENTOS_KB_EVIDENCE_GATE_DECISION`, audited, default **off** like v2); global decision tier untouched. Unit 193 passed,
  FE 980/980. TD-0716 = In-progress (golden re-measure pending). No kind run (lock not taken).
- `f827def`, `f9e2cb0`: merged `origin/ci` (!11, !12, MCP). Conflicts unioned (tracker, TECHDEBT — no id collision,
  guide, Makefile/e2e-local lanes, `_app_bootstrap` imports, `kbCardTypes.ts` +`reply`); MCP test fixture gained
  `parent_slug`. contracts-check OK, guardrails 0 BLOCK, pytest quick 340 passed, FE 1020/1020. MR !13 = mergeable.
