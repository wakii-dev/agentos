# ams-inc-08-1-aegis draft 4 — Stage 1 done (orchestrator aggregate)

> Orchestrator: `ams-inc-08-1-aegis-draft4.md` · issue #1790 · worktree `tmp/wt-1790` · nothing committed.
> Per-agent detail: `-stage-1-b.md` (join_text), `-stage-1-c.md` (tool contract + mocks), `-stage-1-d.md` (result card).
> Agent A (aegis) output lives outside the repo: scratchpad `aegis-ict-select/` (patch + MR.md), not pushed.

## Gates re-run by the orchestrator (2026-11-03)
| Slice | Command | Result |
|---|---|---|
| B `join_text` | ruff on expr_engine + test; real `derive_column.execute` | clean; `'VNPay + Tiền mặt'`; `methods=None` ⇒ loud TypeError, guarded form `… if not_null(methods) else None` ⇒ `None` |
| C contract | `validate_fixture`; `pytest --noconftest test_ict_sales_library_defs.py`; `wf_readiness` | ok; 17 passed; 0 missing · 4 unknown · 17 ok (HEAD 0·5·16) |
| D result card | `pytest --noconftest test_run_result_tables.py test_pack_result_refs.py`; vitest runs/ + RunResult; `npm run check:fe` | 25 passed; 62 passed; exit 0 |
| D full vitest | `npm run test` | 2358 passed, 2 failed — both red on clean `origin/ci` (temp worktree) ⇒ #1792 |
| A aegis | `git apply --check`, aegis `tests/mcp_tool_test.py`, `build.py lint` | ok (GJSON not run on the real engine — CI `kong config parse` on the MR) |

## Contracts for stage 2
- Tool `mcp_ict_order_read_get_order_by_order_code@1.1.0` (library-ict-sales 1.1.0): new outputs `totalCustomerDepositedAndPaid`, `omsPayments[{paymentCode,total,paymentType,paymentStatus,paymentDate}]`; payments[] + `onlineStatus`, `onlinePartner`; methods[] + `paymentRequestCode`, `details[{amount,createdDate,transactionVendor}]` (AD-21). `@1.0.0` unchanged — W2 must pin 1.1.0.
- Expressions: `join_text(items, sep)`; `.get` is blocked ⇒ `map_value('k', m, default)`; guard nullable lists with `… if not_null(x) else None`; NEVER `num(remainingAmount)` (AD-18).
- Definition `result_steps: [step_id…]` (validated at install + pack_lint); `/runs/{id}/summary` returns `results[]` from each step's first table output.
- Mock cases 0801–0808 (table in `-stage-1-c.md`): 0806 OMS amount mismatch, 0807 code only in OMS, 0808 `remainingAmount` null.

## Not run here
PG-harness pytest (no `eks-agentos-dev` context on this machine) — pending MR pipeline / `scripts/test-eks.sh`.
