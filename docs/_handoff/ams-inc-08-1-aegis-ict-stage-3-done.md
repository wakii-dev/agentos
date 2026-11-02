# ams-inc-08-1-aegis (draft 3, ICT) — Stage 3 done (T-5 lane row + docs sync)

> Spec `docs/specs/ams-inc-08-1-aegis.html` (R-5, R-7) · reads `ams-inc-08-1-aegis-ict-stage-2-done.md` · issue #1718.
> Worktree `tmp/wt-1718`. Nothing committed, pushed or stashed.

## Files changed (stage 3)

| File | Change |
|---|---|
| `scripts/e2e/fixtures/pack_goldens.json` | the INC-08.1 row: `tenant fptshop`, ref "INC-08.1 (RSA ICT, FPTShop) on the aegis ict-order-read mock". Lane code untouched (generic). |
| `services/tests/test_pack_golden_lane.py` | `long_chau` → `fptshop` (instance `wf_ams_inc_08_1.fptshop`, hand-off `wf_ams_w1_02.fptshop`); `company_sso_servers == ["ict-order-read"]`; missing-mock text names `ict-order-read`. |
| `docs/integrations/open-questions-hr-ams.md` | AM-02 clause: INC-08.1 reads RSA ICT (tenant `fptshop`) through aegis `ict-order-read`, one call, paid / partly / not paid over every payment; PL stays run input `pl`. |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | regenerated after the AM-02 edit (contracts doc embeds it) |
| `docs/specs/ams-inc-08-1-aegis.html` | §Tasks T-0…T-4 ✅, T-5 🔄 with evidence; §Design Autonomous decisions + AD-13 (T-0 aggregation), AD-14 (library outputs vs tool output_schema), AD-15 (binding shape: #1 + `after`, #2 `no_step`); §Open Questions + OQ-9 (all payments missing `remainingAmount` ⇒ fail loud; generic fix in `_conditions_vectorised._series` deferred). Reviewer Log untouched. §Design "Các bước của flow (D-1)" still shows the pre-T-0 3-step table (not in this stage's edit scope) — the reviewer should align it with AD-13/AD-15. |
| `docs/_handoff/ams-inc-08-1-aegis-stage-{1,2,3}-done.md` | one line prepended: "Superseded 2026-11-02 by draft 3 (RSA ICT) …" |

## Gate outputs

- `../../.venv/bin/python scripts/wf_readiness.py --workflow wf_ams_inc_08_1` →
  `0 missing · 5 unknown · 16 ok · exit 2`; `grep -c e2e_lane` = 0. Unknowns = `verified_against` (waits for the
  aegis MR on CI) + 4 registry checks (no `--endpoints/--db` given).
- `bash -n scripts/e2e-local.sh` → ok.
- `pytest --noconftest -o addopts='' services/tests/test_pack_golden_lane.py test_mcp_tool_contracts_doc.py
  test_mcp_requirements_doc.py` → **22 passed**.
- `ruff check` on every changed/new `.py` (`git ls-files -mo --exclude-standard | grep .py$`) → `All checks passed!`
- R-7 grep (`git ls-files -mo --exclude-standard | grep -v -e '^docs/_handoff/' -e 'ams-inc-08-1-aegis.html' | xargs
  grep -lE 'lc-order-read|lc-payment-read|library-lc-sales|lc_order_read|lc_payment_read|LC-MOCK-08'`) → **empty**
  (grep exit 1).
- Generators, 2 runs identical: `mcp-requirements.html 47709b63…`, `.xlsx ffbd0a8f…`, `mcp-tool-contracts.html
  d950fb5a3087b63ed065fb83becfd5ba`.
- `secret-scan.sh` on the stage-3 files → `CLEAN`.

## Not verified / next

- T-5 cluster half: MR into `ci` (`Closes #1718`, `RUN_CI=true` for the PG tests), deploy, `install-all.sh`
  (applies the `mcp-mock-ict-order-read` pod, AD-11), then `bash scripts/e2e-local.sh --only pack_goldens` on
  dev EKS (row runs, or SKIPs with the #1596 reason when the requester persona has no company SSO).
- Senior review (G8) + full-diff security scan (G9) — final stage.
