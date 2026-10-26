# digital-worker-factory — slice GOV (RAI records, DPIA HR, ADR-0093, spec) — 2026-10-25

> Worktree `tmp/wt-factory-gov`, branch `feat/digital-worker-factory-gov` @ `6cebfdf2`. Nothing committed. No kind.
> Authority (B, chat 2026-10-25, verbatim): *"khoipd full quyền cả tổ chức, CTO incharge, đại diện BOD ký hết các yêu cầu"*.
> Harness: **Governance** (signed RAI record = a deterministic lint gate, per pack version) · **Security** (DPIA NĐ 13).

## Files
| File | Change |
|---|---|
| `docs/governance/rai/{ams-w1-ticket-coordination,ams-w6-access-config-admin,ams-w7-data-export,hr-h4-payroll-data-control,hr-h6-social-insurance}.json` | **new** signed records (AIMS-RAI-001) |
| `scripts/_pack_lint_rai.py` (89) | **new**: `RAI_DIR`, `load_rai_records`, `record_problems` |
| `scripts/_pack_lint_context.py` (+4) | `LintContext.rai_records`, loaded by `build_context` |
| `scripts/_pack_lint_workflow.py` (+5) | `check_rai`: override → record → finding |
| `scripts/pack_lint.py` (doc/help only) | `--rai-checklist` = override; default = store |
| `services/tests/test_gov_rai_records.py` | **new**, 21 tests |
| `services/tests/test_s1_w{1,6,7}_pack.py` (1 line each, **outside my list**) | pinned `["rai"]` → `[]` (deliberate: A signed) |
| `docs/governance/dpia/hr-pilot-2026-10.md` | **new** DPIA |
| `docs/roadmap/decisions/0093-…md` | Status Accepted + decision record |
| `docs/specs/digital-worker-factory.html` | Changelog row 2026-10-25, OQ-7 resolved (link), T-14/T-22 cells 🟡 |

## Contract — RAI record (OQ-L1 decided: `docs/governance/rai/<pack_id>.json`)
`{checklist, pack_id, pack_version, worker_id, effective_level "L<n>", decision, signed_by{sub,email,capacity[]}, signed_at YYYY-MM-DD, authority, data_classes{wf:[…]}, items{10 × bool}, evidence{item:{status pass|conditional, evidence[], conditions[]}}, conditions_before_real_data[], residual_risks_accepted[], sources[], notes[]}`.
Lint passes `rai` only when: pack_id + pack_version match, signer + date set, signed level ≥ computed effective level,
`validate_checklist(items)` passes, every item has status, `conditional` ⇒ ≥1 condition. Two records for one pack ⇒ raise.
`--rai-checklist` (flat checklist / `waiver_adr`) still overrides.

## Gates (real output)
- `validate_checklist(record["items"])` → `(True, [])` for all 5.
- `pack_lint.py packs/ams-w1-…json ams-w6-…json ams-w7-…json` → `OK … (0 finding(s))` ×3, rc 0 (no override).
- H4/H6 finished 1.0.0 (copied read-only from `tmp/wt-factory-s2`, uncommitted there) → `rai` findings `[]` (other findings = library/golden paths of that branch). H6 **draft 0.1.0** on this branch → `rai: RAI record signed for pack_version '1.0.0', pack is '0.1.0'` (by design). H4 is effective L1 → no RAI required.
- Tests (PG :5434, mutex, `-n 0`): gov + pack_lint → `60 passed`; all 15 lint-dependent files → **`252 passed`**. ruff clean; `secret-scan.sh` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.
- Red-on-revert: `_pack_lint_workflow.py` back to HEAD → `9 failed, 12 passed`; restored → `21 passed`.

## Honest status (conditions, not passes)
Most items are `conditional`. Main ones: real-data golden (OQ-6 AMS, anonymised HR sample); **CI LLM tiers self-hosted (TD-0306/0307 open — CI may default to an external provider)**; `X-AgentOS-Tenant` through agentgateway; real `ams.*` / HR approver roles; perf baseline; disable-workflow runbook on CI; retention for **uploaded files and run outputs (none implemented — only OCR images have the 30-day job)**; Pháp chế confirms legal basis for health data.

## Integration requests
1. Merge after S2 (H4/H6 1.0.0); then H6 lint `rai` clears. Any pack_version bump needs a re-signed record.
2. S2 branch also edits `_pack_lint_workflow.py` / `pack_lint.py` (different hunks; `check_rule_tables`) — expect a trivial merge.

## New debt (orchestrator to ledger)
- **P1** No retention/expiry for `tenants/<t>/uploads/` and run artifacts (DPIA C-3).
- **P2** No verified one-step disable of a published workflow on CI (RAI rollback condition).

## Versions
No new dependency; Context7 not used — `unverified`.
