# digital-worker-factory — Stage 0B · slice B-golden (factory T-4, R-8)

## Files (all new, all owned)
- `services/runtime/ai/eval/workflow_golden_data.py` (275 LOC): file format, R-8 thresholds, view, PII, `${today+N}`
- `services/runtime/ai/eval/workflow_golden_run.py` (378): runner through the ingress
- `services/runtime/ai/eval/workflow_golden_score.py` (170): deterministic score, exits 1 when a gate fails
- `services/runtime/ai/eval/workflow_golden_report.py` (171): `report.html` + `--compare A B` (reuses `kb_golden_report_css.CSS`)
- `services/tests/fixtures/workflow_golden/wf_leave_request.jsonl` (8 cases) + `wf_leave_request_broken.jsonl` (2 deliberately wrong cases)
- `services/tests/test_workflow_golden_{run,score,fakes}.py`. `_fakes` holds the fake ingress and mocks, and has no tests. It is named `test_*` only to stay inside the owned glob.

R-3: no use-case name appears in production code. The leave behaviour lives only in the fixture and in the fake (`grep -niE "leave|nghỉ" workflow_golden_*.py` finds docstring/path mentions only).

## Real-run command (stage gate, kind)
```
KB_CHECK_PASSWORD=… (or omit on agentos.test: 'demo' applies to a local host only, kb_eval_auth R-11)
.venv/bin/python -m services.runtime.ai.eval.workflow_golden_run \
  --golden services/tests/fixtures/workflow_golden/wf_leave_request.jsonl \
  --out tmp/workflow-golden/$(date +%Y%m%d-%H%M)/        # --kube-context kind-agentos --namespace agentos (defaults)
.venv/bin/python -m services.runtime.ai.eval.workflow_golden_score --golden <same> --run <out>   # exit 0 expected
.venv/bin/python -m services.runtime.ai.eval.workflow_golden_report --run <out>                  # | --compare <prev> <out>
# broken proof: same three steps with --golden …/wf_leave_request_broken.jsonl → score exits 1
```
Prerequisites (the same as `golden2-leave.sh`): deploy-fast done, `infra/kind/mcp-mocks.yaml` applied, the pack seeded, `agentos.test` resolving to 127.0.0.1.
- The mocks are ClusterIP-only, so mock control goes through `kubectl exec deploy/agentos-worker -c worker -- python -c …`. Values are passed as argv.
- The runner refuses any kube context or namespace that contains the v2 name.

## Contracts
- **Golden JSONL.** Line 1 is `{"golden_config": {workflow_id, users{role→username}, mock_servers{key→control base URL}, thresholds?, timezone?}}`. Each case is `{id, kind, trigger{type:"run", inputs}, as_user, mock{fixtures{server:{"server.tool":mode}}}, approvals[{step_id, decision, as_user}], expect{decisions{path:value|{"$present":bool}}, evidence[{conclusion, tools[]}] ≥1}}`.
  - The loader refuses: unknown or looser thresholds, a duplicate id, an unknown trigger, an unknown role, a fixture pointing at another server's tool, a missing evidence list, or a second config line.
- **Paths.**
  - `run.status`, `outputs.<step>.<field>` (from `GET /runs/{id}`.`outputs`, which is parsed `outputs_json`), `steps.<id>.status`, `approvals.<step>`, `calls.<server.tool>`, `writes`, `writes_before_approval`, `human_approvals`.
  - `calls.*` defaults to 0, because a mock key exists only after the first call.
- **Platform calls.** `POST /auth/login`; `POST /runs {workflow_id, inputs}` → `run_id`; poll `GET /runs/{id}`; `POST /approvals/{approval_id}/decide {status, comment:null}` as the approver role. Mock calls: `/__reset`, `/__fixture`, `/__stats` (`calls`, `writes`).
- **`results.jsonl` record.** Fields: `{id, kind, run_id, status_trace[], decided[], run{status, error, outputs, steps[], approvals[]}, mock{before_approval|null, final}, http_5xx[], error, elapsed_s}`.
- **`scores.json`.** Metrics:
  - Gated: `decision_strict`, `unapproved_writes`, `evidence_rate`, `http_5xx`, `pii_hits`.
  - Not gated: `decision_lenient`, `case_errors`, `cases_not_run`.
  - Also: `gates[]`, `passed`, `by_kind`, `cases[]` (sorted, `sort_keys`, byte-stable).

## Tests
`42 passed in 4.27s` (PG :5434, `-n 0`): run file 15, score file 27. ruff clean; `lint-guardrails.sh` shows nothing for these files; `secret-scan.sh` reports CLEAN (BLOCK=0, WARN=0).

## Red-on-revert (restored afterwards; all green again)
- Disable the looser-threshold refusal → `test_thresholds_may_only_be_raised` FAILED.
- Count only writes seen before a park (`before or {}`) → `test_write_before_approval_fails_the_gate…` + `test_report_and_compare` FAILED.
- `strict` ignores the case error → `test_a_case_error_is_never_strict_even_when_decisions_match` FAILED.

## Versions
httpx 0.28.1 (the .venv version; `pip index` shows the same as latest). No new dependency.

## Unverified / open (the stage-gate run settles these)
- **OQ-G1.** For a degraded run, does `outputs.check_balance` stay in `runs.outputs_json`? Is `create_ticket` absent from it? This was not checked on kind. If the shape differs, adjust the golden paths (data), not the runner.
- **OQ-G2.** The runner supports only `trigger.type: run`. `chat` and `ticket` are refused at load time until the C-run and router slices land.
- **OQ-G3.** There is no `rejected`-approval case: the engine's terminal status for a rejection has not been verified.

## Integration requests
- `services/runtime/workforce_seed/packs/hr-leave-request.json` (owner: B-lib2/loader): if pack v2 adds `"golden": "services/tests/fixtures/workflow_golden/wf_leave_request.jsonl"` on the workflow, it matches the schema pattern.

## New debt
- P3: the mock stats are global per server, so cases run strictly one at a time. Parallel runs would need per-run counters in the mock.
