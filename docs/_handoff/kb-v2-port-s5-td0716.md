# kb-v2-port S5 · TD-0716: KB switch for the evidence gate's `decision` path (default OFF = v2)

> 2026-10-22 · branch `feat/v3-kb-v2-port` · not committed, not deployed. Harness component: Validation (evidence gate) and Governance (typed admin setting, audited).

## Decision (B's port principle: v2 behaviour wins)
- v3 local overlays set `LLM_DECISION_ENABLED: "true"` (`infra/helm/agentos-{api,worker}/values-local.yaml`) for the Intent Gateway. The KB evidence gate read only that global switch, so on v3 KB turns silently took the `decision` path that v2 never took.
- New KB-only switch `kb.answer.evidence_gate_decision`. The gate uses `decision` only when `llm_decision.enabled()` **and** the switch is true. Otherwise it uses `degrade`, which is the v2 behaviour. The global tier is untouched.

## v2 evidence (`frt-aix-bo` @ `a51e47ba`)
- `services/runtime/ai/kb_evidence_gate.py` (v2) differs from v3 HEAD only in the `AGENTOPS_`/`agentops.` names, checked with `diff`. `p_sufficient` returns `None` when `llm_decision.enabled()` is false, and `decide()` then returns `PATH_DEGRADE` with the caller's `heuristic_weak`.
- v2 never enabled the tier:
  - No `LLM_DECISION_ENABLED` in v2 helm.
  - The runbook `docs/devops-deployment/kb-chat-ci-deploy-runbook.md:127,363` says "CI để tắt".
  - ADR-0057 §119 says "unset → disabled → … KB evidence gate degrades".
  - TD-0298 is Deferred ("degrade mode đang chạy").
- The degrade heuristic is identical:
  - `kb_evidence_admit.min_rrf_score()` matches byte for byte between v2 and v3 (checked with `diff`).
  - The call site `kb_answer.py:332-334`, `heuristic_weak=top_score < min_rrf_score()`, is identical in both.

## Files
| File | Change |
|---|---|
| `services/api/config_flags_extra.py` | + `kb_evidence_gate_decision_enabled()` is the env seed `AGENTOS_KB_EVIDENCE_GATE_DECISION`, a bool, default False. Only `1`/`true` (case-insensitive) enable it. 471 LOC. |
| `services/runtime/kb_settings_store.py` | + registry row `kb.answer.evidence_gate_decision` (group `answer`, kind `bool`, editable). |
| `services/runtime/ai/kb_evidence_gate.py` | + `kb_decision_enabled()`, which reads `kb_settings_store.effective(...)` (DB → env → default). `decide()` calls `p_sufficient` only when that is true; otherwise it returns `PATH_DEGRADE` without a network call. `available()` = tier AND switch. Path/log labels are unchanged. `p_sufficient` is unchanged, so the bake-off harness (`ai/eval/kb_bakeoff.py`) still measures the model directly. |
| `services/ui-v2/src/components/admin/KbSettingsPanel.tsx` | + VN label "Dùng model quyết định ở cổng bằng chứng" and hint. The panel renders from the registry, but labels are set per key, so a label had to be added. |
| `docs/guide/user-guide.html` / `agentops-user-guide.html` | + new subsection "Kho văn bản" / "Document store settings" under `/admin/settings`. The guides had no section for this panel before, so the subsection holds only the new switch, one line each. |
| Contracts | No change. `contracts/openapi/agentos-core.yaml` does not enumerate the keys (`KbSetting.key` is a free string), so `make contracts-gen` is not needed. |

## Tests (PG :5434, `-n 0`)
- `test_kb_evidence_gate.py`:
  - New fixture `tier_on_kb_default`.
  - The `decision_on` fixture now also sets the KB switch.
  - New tests:
    - `test_kb_switch_default_off_degrades_with_the_global_tier_on[True/False]`: the global tier is on and the switch is at its default, so the gate returns degrade, `available()` is False, and a transport that asserts proves there is no network call.
    - `test_kb_switch_on_takes_the_decision_path`
    - `test_kb_switch_db_override_beats_the_env_seed`: `set_setting` true gives decision, and false gives degrade.
- `test_kb_settings_admin.py`:
  - `_EDITABLE` now includes the key.
  - `TestEvidenceGateDecisionSwitch` checks that GET lists the key with default false even with `LLM_DECISION_ENABLED=1`, checks the env-seed parse, and checks that PUT true is audited (`admin.kb_setting.set`, before False, after True) and live.
- `AdminKbSettings.test.tsx`: + label case.
- **Red-when-reverted, checked:** I reverted the gate wiring (`decide` calls `p_sufficient` unconditionally and `available()` uses the tier only). Three tests went red: the default-off case, both params, and the DB override. Restored afterwards.
- **Runs:**
  - `test_kb_evidence_gate`, `test_kb_settings_admin`, `test_kb_bakeoff`, `test_llm_decision`, `test_kb_answer_*` (cache_wiring, cascade, citations, verify, verify_formats), `test_kb_settings_readers` and `test_intent_decision`: **322 passed**.
  - FE `npm run check:fe` passes; `npm run test` gives 103 files / 980 tests passing.
  - `ruff` is clean.
  - `scripts/lint-guardrails.sh` has 0 BLOCK (the env read is in `config_flags_extra.py`, which is allowlisted).

## Behaviour change and deploy
- On local kind (where `LLM_DECISION_ENABLED=true`), KB turns go back to the RRF-rank heuristic (degrade) unless an admin turns the switch on. Intent Gateway decision use is unchanged.
- Deploy targets: `api` and `worker` (backend), `ui-v2` (label). No `--helm` is needed, because there are no values changes and the env seed defaults to off.
- Not done here: the orchestrator handles TECHDEBT TD-0716 status, the tracker and spec §Tasks. E2E on kind was not run (no kubectl, per the task).
