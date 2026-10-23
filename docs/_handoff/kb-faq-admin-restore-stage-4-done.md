# kb-faq-admin-restore — Stage 4 done (T-15 script, T-16 docs · E2E · review · scan)

> Spec `docs/specs/kb-faq-admin-restore.html` · branch `fix/v3-kb-faq-admin-restore` · HEAD `54c5b17` (= `6178829` + merge `origin/ci`)
> 2026-10-23 · Owner KhoiPD@fpt.com · reads `-stage-3-done.md`
> Per-agent: [ready T-15 script](kb-faq-admin-restore-stage-4-ready.md) · [review pass 1](kb-faq-admin-restore-review-pass-1.md) · [review pass 2](kb-faq-admin-restore-review-pass-2.md)

## Scope (§Tasks, verified against the handoffs and the orchestrator's command output)

| T | Status | Evidence |
|---|---|---|
| T-1 … T-10, T-12, T-13 | ✅ | stage 1/2/3 handoffs |
| T-11 | ✅ | measured; no variant passes R-1 coverage; defaults unchanged (`-stage-3-done.md` §2) |
| T-14 | 🔄 | dry-run done on kind (43 selected, 97 skipped reported); `--apply` blocked by OQ-6 until the FAQ golden passes |
| T-15 | 🔄 | OCR ✅ and U-4 ✅ on CI; `kb-uat-ready.sh` written (8 tests); CI green blocked by TD-1327 (image tag carries no commit) |
| T-16 | ✅ | docs + E2E + review (pass 1 + 2: 0 P0–P1 open) + scan CLEAN |

The spec is **not** 100% ✅: T-14 and T-15 wait on B decisions and DevOps (golden R-1 gate, OQ-6, TD-1327). Nothing in
them is a code gap in this branch.

## 1. E2E on kind (final image `6178829`, through the ingress `https://agentos.test:8443`)

| Lane | Result | Note |
|---|---|---|
| `kb_uat` | **15/15 PASS** | OCR row skipped "Không kiểm được" (MinIO on kind is http; TD-1321). Skipped is never counted as passed. |
| `kb` | 13/15 | The 2 reds ("3 · câu hỏi chung → hỏi lại phạm vi", "4 · câu ngoài kho → từ chối") reproduce on the merge-base image `b326855` ⇒ pre-existing (host reranker down on kind + intent knn path). No ledger id assigned yet. |
| `kb_admin` | 29/32 | pre-existing: TD-1322 (login throttle), TD-1323 (W2-C4) |
| golden2 · parity · sso · mcp_admin · teach_byot · device1 · device_recon | 49/49 · 20/20 · 16/16 · 6/6 · 25/25 · 48/48 · 26/26 PASS | |
| `mcp_onboarding` · `device2` | 49/50 · env error | TD-1342 (branch does not touch notify/MCP; `device2` node_modules missing in the worktree) |

Chat golden on kind (`6178829`, seed 23, 266 turns): strict 0.8797 → **0.9474**, `excl_qa_sheet` 0.9310 → **0.9770**, 0 leaks — no regression.
FAQ golden: not passing R-1 (coverage 0.589 vs 0.90; max_tokens 1 vs 0). See spec §Verification and §Open Questions "Quyết định còn chờ B".

## 2. Unit / PG after the merge (orchestrator, PG 5434, `-n 0`)

`test_kb_faq*` 480 · `test_etl_v2*` 121 · release_check 78 · faq tier 14 · settings 56 · approval 55 (+1 pre-existing
TD-1313) · uat_ready 8 · vitest 1222 · `check:fe` 0 · BFF `npm run check` 0 · `make contracts-check` OK.

## 3. Review

- Pass 1 (2026-10-22): F-1 (P1), F-2 (P2), F-3 (P3) fixed; F-4…F-7 → TD-1329…1331.
- Pass 2 (2026-10-23, HEAD `6c150a3`, fixes in `6178829`): F-8 (P1, `faq` tier outside ADR-0084), F-9 (P2, regen preflight),
  F-10, F-11 (P3) fixed with red-when-reverted tests; F-12…F-14 + two more → TD-1337…1341.
- Verdict: **0 open P0–P1.** Spec Reviewer Log Pass 3.

## 4. Docs synced in this stage

- Spec: Changelog 2026-10-23, §Design-6 (real matrix + run dirs), §Tasks (T-11 ✅, T-14 🔄, T-15 🔄, T-16 ✅),
  §Verification (R-1 before/after, chat golden kind + CI, "So với v2" R-1…R-8), §Open Questions (B-1…B-3), Reviewer Log Pass 3.
- `docs/project/tracker.md` (one Nhật ký line 2026-10-23) + `tracker.html` regenerated.
- This file, `-stage-3-done.md`, the MR description (scratchpad, not committed).
- Ledger TD-1300…TD-1342 and the VN/EN user guides were written in earlier commits (`304ebeb`, `e58fcf0`, `6c150a3`, `6178829`).

## 5. Security

- `scripts/secret-scan.sh` on every file touched in this stage: CLEAN (see the final command output in the session).
- Incident (2026-10-22, recorded in Reviewer Log Pass 1): the CI PG password was printed into the session output of two
  sub-agents (golden, etl). Not written to any file, not committed, not sent anywhere. Reported to the coordinator for
  rotation (B decides).

## 6. After merge (B / DevOps)

1. Anthropic key (local `secret.yaml` on kind, or Vault on CI for the worker) → run V5 (Sonnet) on the FAQ golden.
2. `env.ci` `LLM_PROVIDER_FAQ` / `LLM_MODEL_FAQ` on **api + worker**, only if B enables the `faq` tier.
3. CI image tags carrying the commit (TD-1327).
4. Redeploy api / worker / ui-v2 / bff (migration `kb_sod_self_edit` runs on boot).
5. CI FAQ regen per OQ-6, only after the FAQ golden passes: `kb_reingest --apply` first for `section_unverifiable` docs (TD-1336),
   then in the CI api pod `python -m services.runtime.knowledge.faq_regen_cli --dry-run` → send counts → "go" → `--apply`.
6. `bash scripts/kb-uat-ready.sh --target ci` exit 0 before handing CI to HR.
