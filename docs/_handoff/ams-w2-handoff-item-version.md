# ams-w2-handoff-item-version — Execution Prompt
> Plan: docs/specs/ams-w2-handoff-item-version.html (approved 2026-11-17, "approve") · Stages: 1 (+final) · Deliverables: T-1, T-2 (T-3 = E2E after merge) · Issue #2239

## TASK
W2 item-keyed handoff steps pass `item_version` (Jira `updated`) so a changed ticket is handed to W1-02 again (#2190 rule);
a reused hand is readable on the handoff step result (`reused`, `reuse_reason`, `child_status`).

## WORKING DIR
`tmp/wt-2239`, branch `fix/2239-ams-w2-handoff-item-version` (from `ci` 5de1d7c7).

## CONTEXT
- `activities/handoff.py::start_handoff` / `live_handoff`, `activities/handoff_version.py::reuse_reason` (#2190); W1-01 `s07c_action.params.item_version` is the template.
- Step results built in `triggers/workflows.py::run_handoff_step` (Temporal) and `executor_handoff.py::run_handoff_step` (in-process).
- Offline tests: `/home/hungnt49/agentos/.venv/bin/python -m pytest --noconftest -p no:cacheprovider -o addopts='' <files>`; EKS pytest blocked (ECR).

## CONSTRAINTS
G0 generic tier (reuse #2190 rule, no new rule); G4 minimal scope; test files ≤ 800 LOC; pack JSON round-trip `json.dumps(obj, indent=2, ensure_ascii=False)+"\n"`. No commit inside the stage.

## STAGE 1 (parallel)
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| A pack | T-1 (R-1, R-3) | `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` (+ `packs/authoring/…` / `packs/drafts/…` only where the 5 steps exist), new `services/tests/test_ams_2239_w2_handoff_item_version.py`, tests that pin the 4 workflow versions | `test_ams_2190_handoff_version_rsa_403.py` |
| B runtime | T-2 (R-2) | `services/runtime/activities/handoff.py`, `services/runtime/triggers/workflows.py`, `services/runtime/executor_handoff.py`, its test (new `services/tests/test_handoff_reused_result.py` or the existing handoff activity test) | existing handoff activity tests |

- Exit gate: both agents' tests green offline; golden W2 (inc_07_1, inc_14_1, inc_15_1, inc_15_2) unchanged; ruff clean.
- Handoff: `docs/_handoff/ams-w2-handoff-item-version-stage-1-done.md`.

## FINAL
Orchestrator: red-list diff vs `origin/ci`, `scripts/dc/check.sh`, senior review, secret scan; commit after the user confirms.
