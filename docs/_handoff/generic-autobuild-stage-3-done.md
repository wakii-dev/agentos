# Stage 3 done — Đặc tả form covers every synthesized op-kind

> Reads: stage-2-done. Branch `harden/uc10-succeed`. Next: Stage 4 (real-UI UC10 loop).

## Real gap found + fixed (generic)
The synthesizer emits `key_normalize` on EVERY reconcile op (canonicalise the join key:
trim/upper/strip_leading_zeros). But `canEditReconcile` treated ANY op carrying
`key_normalize` as read-only → the user could NOT edit key/compare/tolerance via the
friendly ReconcilePicker in the Đặc tả tab (only the advanced raw editor). That breaks
the planned UC10 flow ("user sửa qua Đặc tả → điền đúng cột/khóa/tolerance").

Fix (`components/builder/agentOpAdapter.ts`, 3 edits):
- `raiseReconcile`: surface `key_normalize` into the picker's intake params.
- `lowerReconcile`: preserve `key_normalize` on re-lower.
- `canEditReconcile`: drop `key_normalize` from the read-only rejection (keep asymmetric
  keys left_on/right_on/right_key read-only). The deepEqual round-trip is the final authority.

The ReconcilePicker needs NO UI change — it already spreads `{...op.params}` in every
`onPatch`, so `key_normalize` rides along untouched. deepEqual is key-order-insensitive
for objects, order-sensitive for arrays (asStringList preserves order) → identity holds.

## Đặc tả coverage matrix (proven by AgentOpChainView.test.tsx)
| op-kind | Đặc tả |
|---|---|
| reconcile (with key_normalize) | **editable** ReconcilePicker (the fix) |
| aggregate (BE `${func}_${field}` naming) | editable GroupPicker |
| derive_column | editable DerivePicker |
| transform (single normalize rule) | editable NormalizePicker |
| merge (join) | editable JoinPicker |
| pivot | editable PivotPicker |
| fetch / report / detect / merge(concat) / transform(multi-rule, rename, filter) | read-only card + advanced raw editor (`AgentSpecForm` `agent-spec-advanced` `<details>`) |

Every op-kind renders exactly one card (editable XOR read-only) — none crash. Advanced raw
editor (`agent-spec-advanced`) backs every read-only op, so all are ultimately editable.

## Verified
- `AgentOpChainView.test.tsx` (NEW, 4 tests): full reconciliation op-set renders editable-or-readonly; reconcile edit round-trips byte-for-byte (key_normalize + key + compare_fields + tolerance preserved).
- `agentOpAdapter.reconcile.test.ts` + `agentOpAdapter.test.ts`: key_normalize → EDITABLE; asymmetric keys read-only; stale `build_reconciliation_spec`/`reconciliation_chain.py` comments refreshed.
- tsc --noEmit clean; vitest 95 passed (adapter + reconcile + view + AgentProfilePanel + AgentSpecForm). Token net-zero (no JSX/className changes).

## Stage 4 target (real-UI UC10 loop on kind)
1. `./scripts/deploy-fast.sh --helm api ui` → pods Ready, routing 200.
2. Playwright E2E UC10 FAF001 via the GENERIC flow on the real UI (finance.lead): `/teams/new` → describe → team auto-built → user edits each agent via Đặc tả (reconcile key=số hóa đơn, compare=số tiền, tolerance; transforms/MAP) → dry-run = 10108/1 (golden-gate) → activate → run. Spec at `services/ui/e2e/usecases/`.
3. Update canonical `uc10-faf001.create-run.spec.ts` to reflect the generic flow reaching 10108/1 via manual edits.
4. Any bug → patch at the GENERIC tier (conformance §3, 0 new hardcode) → redeploy → re-run → loop. Same blocker ≥3× distinct attempts → document evidence + unblock path, stop that lane.
5. Senior review (incl conformance §3) + security scan (W5) before push MR→ci. Restore cluster (revert any temp env; stop pf; clean tmp).

## PG / cluster
`tmp/.test_pg_url` ready, pf 5433 live. Cluster kind https://agentops.test, finance.lead/demo. Real data under `docs/requirements/af/fptshop/cqt/`.
