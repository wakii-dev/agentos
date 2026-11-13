# kb-chat-run-recap — Execution Prompt
> Plan: docs/specs/kb-chat-run-recap.html (approved 2026-11-10) · Issue #1979 · Stages: 2 · Deliverables: T-0…T-7

## TASK
KB chat: after a chat-started run ends (success or failure), post ONE extra assistant message
`intent = run_recap` — an LLM summary, verified + guarded, with a code-owned next action.

## WORKING DIR
`tmp/wt-1979` (worktree of the main checkout), branch `feat/1979-kb-chat-run-recap` from `origin/ci` @ 05741b22 (merge of #1977).

## CONTEXT
- Run messages: `services/runtime/ai/kb_run_message.py` (write once per (run, kind), advisory lock),
  composed by `chat_run_followup.compose`; two writers: relay `services/api/_kb_chat_follow.py::_record`
  (API, ≤150 s window) and worker hook `kb_run_message.run_end_hook` → `post_result`.
- Template for the LLM part: `services/runtime/ai/run_summary_narrative.py` (+ `services/tests/test_teach_rec_narrative.py`).
- No EKS access from this machine (no kubeconfig / AWS CLI, checked 2026-11-10). pytest is PG-only
  (conftest raises without `AGENTOPS_TEST_PG_URL`) ⇒ backend tests run in CI job `be-checks`
  (`RUN_CI=true`, PG service container). Local: `uvx ruff@0.16.0 check`, `python -m py_compile`,
  plain `python -c` smoke of pure functions, `npm run check:fe && npm run test` in `services/ui-v2`.

## OWNER DECISIONS (B, 2026-11-10)
OQ-1 cancelled / rejected ⇒ no LLM (existing copy only) · OQ-2 golden calls `compose` on the real
model in-cluster, ingress covered by E2E · OQ-3 label "Tóm tắt tự động" / "Auto summary" ·
OQ-4 MCP facts from `run-summary-tool-facts` go in a LATER spec · default ON for every tenant.
After coding: commit on the feature branch, push, run the CI pipeline (user 2026-11-10).
No EKS from this machine (user 2026-11-10: "Skip eks từ local"): no `test-eks.sh`, no
`deploy-fast.sh`, no `e2e-local.sh` from here. Backend tests = CI `be-checks` (`RUN_CI=true`).
T-7 E2E + the golden run on H100 happen only after the merge into `ci` deploys the branch
(`deploy-eks`); until then T-7 and the R-9 eval stay ❌ and the work is not claimed done.

## CONSTRAINTS
G0, G4 (read module + callers + template first; no symbol not grep-confirmed), G5 budgets
(non-test .py 500, test 800, .tsx 300), G6/P5 (self-hosted only, redact, guard in+out fail-closed,
caps), P4 (tokens, `t()`, a11y). No commit inside a stage. Do NOT edit files outside your list.

## PINNED CONTRACT (every agent codes against exactly this)

### `services/runtime/ai/run_recap_facts.py` (new, pure, no I/O)
```python
SUCCESS_STATUSES = frozenset({"succeeded", "partially_failed"})
FAILURE_STATUSES = frozenset({"failed", "degraded"})
ACTIONS = ("none", "open_run", "retry_later", "contact_owner", "recheck")
MAX_FACT_BYTES = 6144; MAX_LEAVES_PER_STEP = 20; MAX_STRING_CHARS = 200
MAX_ERROR_CHARS = 500; MAX_ARRAY_SAMPLE = 3

def group_of(run: Mapping) -> str | None
    # "success" if status in SUCCESS_STATUSES and outcome != "rejected"; "failure" if status in
    # FAILURE_STATUSES; else None (cancelled, rejected, not ended).
def allowed_actions(group: str, *, recheck: bool) -> tuple[str, ...]
    # ("none","open_run") + ("retry_later","contact_owner") if failure + ("recheck",) if recheck
def build(run, steps, definition, *, workflow_name: str, recheck: bool) -> dict | None
    # None when group_of(run) is None. Shape (JSON-serialisable, deterministic, ≤ MAX_FACT_BYTES utf-8):
    # {"workflow": str, "outcome": "success"|"failure", "run_status": str,
    #  "run_error": str|None,
    #  "steps": [{"step": label, "status": str, "outputs": {"a.b": v, "rows[]": 12, "rows[0].x": v},
    #             "error": str|None}],     # run_steps order; label = definition step title|name|id
    #  "allowed_actions": [...], "truncated": bool}
    # outputs: scalar leaves, dotted paths; list ⇒ "<path>[]": len + leaves of first MAX_ARRAY_SAMPLE items;
    # keys starting "_" skipped; keys matching token|secret|password|passwd|cookie|authorization|api_key
    # (case-insensitive) ⇒ value "[ẩn]"; strings cut to MAX_STRING_CHARS; ≤ MAX_LEAVES_PER_STEP leaves.
    # errors (step + run): "TYPE: " prefix kept; every URL ⇒ "[link]", every IPv4 ⇒ "[địa chỉ]"; cut MAX_ERROR_CHARS.
    # over MAX_FACT_BYTES: drop outputs from the LAST step backwards, then cut errors to 200; truncated=True.
def output_values(facts: dict) -> set[str]
    # str() of every value under steps[*].outputs — the ONLY allowed source of URLs / codes in a recap.
```

### `services/runtime/ai/run_recap.py` (new)
```python
FEATURE = "run.recap"            # + "run.recap": "light" in ai/llm_feature_tier.py FEATURE_TIER
TENANT_KEY = "kb_chat.run_recap_enabled"   # absent ⇒ ON; false/0/no/off ⇒ OFF
MAX_TOKENS = 300; TIMEOUT_SECONDS = 20.0; MAX_CHARS = 600
SURFACE = guard.SURFACE_RUN_RECAP  # "run_recap" → "services.runtime.ai.run_recap" in CONVERSATIONAL_SURFACES

@dataclass(frozen=True)
class Recap:
    outcome: str                  # "verified" | "held" | "none"
    text: str | None = None       # model sentence, only when verified
    action: str | None = None     # one of facts["allowed_actions"], only when verified
    reason: str | None = None     # held/none reason code (log + metric), never model text

def enabled(store, tenant_id: str) -> bool
def self_hosted() -> bool          # get_llm_tier_config("light")["provider"] == "openai_compat"
def expected(run, store) -> bool   # group_of(run) and enabled(...) and self_hosted()
def verify(text: str, facts: dict) -> str | None
    # reason or None. Checks: len ≤ MAX_CHARS; every number (eval/grounding.extract_atomic_claims +
    # verify_against_fact_pack over the WHOLE facts) grounded; every URL and every code
    # r"\b[A-Z]{2,}[-_]?\d+\b" present verbatim in output_values(facts); no kb_tone hard issue.
def compose(facts: dict, *, tenant_id: str, run_id: str) -> Recap
    # redact (fail ⇒ none) → _guard_input (fail ⇒ none) → _complete (fail ⇒ none) →
    # llm_structured_fallback.extract_json_object → {"recap": str, "action": str}
    # (unparseable / action ∉ allowed ⇒ held) → verify on the REDACTED text (fail ⇒ held) →
    # unredact + no leftover token (else held) → _guard_output (fail ⇒ held) → verified.
    # Seams for tests (monkeypatch, same names as run_summary_narrative): _redact, _guard_input,
    # _guard_output, _complete(user_prompt, *, tenant_id, run_id) -> str.
def message_text(recap: Recap, *, run_id: str, tenant_id: str) -> str
    # recap.text + ("\n" + kb_persona.RECAP_ACTION_COPY[action] + " " + run_summary.portal_run_link(...)
    #  for open_run/retry_later/contact_owner; recheck ⇒ copy without link; none ⇒ nothing)
def post(run_id: str, conversation_id: str, *, tenant_id: str, store=None) -> str | None
    # effective run row → definition_for_activity → steps → name; not expected ⇒ count skipped_*,
    # return None; recap row exists ⇒ return its id (no model call); compose; verified ⇒
    # kb_run_message.write(RunMessage(kind=KIND_RECAP, run_id, phase, text, cards=())). Never raises.
def schedule(run_id: str, conversation_id: str, *, tenant_id: str) -> None
    # submit post() to a module ThreadPoolExecutor(max_workers=2, thread_name_prefix="run-recap").
# Metrics: agentos_run_recap_total{group, outcome} outcome ∈ verified|held|skipped_disabled|
#          skipped_external_provider|error ; agentos_run_recap_seconds (Histogram).
```

### Wiring
- `chat_run_followup`: `KIND_RECAP = "run_recap"`, `KINDS = (KIND_FOLLOW, KIND_RESULT, KIND_RECAP)`,
  `RunMessage.recap_expected: bool = False`, export `KIND_RECAP`.
- `kb_run_message.envelope`: add `"recap_expected": True` ONLY when true (exact-dict tests exist).
  `message_for`: kind == run_result, not held, `run_recap.expected(run, store)` ⇒ `recap_expected=True`.
  `post_result`: after the `with` block, if the row was CREATED and `message.recap_expected` ⇒
  `run_recap.post(message.run_id, conversation_id, tenant_id=…, store=store)` (same worker thread).
- `_kb_chat_follow._record`: created + kind run_result + recap_expected ⇒ `run_recap.schedule(...)`.
  ⇒ the recap is triggered ONLY by whoever created the run_result row (lock ⇒ exactly one).
- Copy (voice owned by kb_persona): `kb_persona_copy.RECAP_ACTION_COPY` dict + each string in
  `FIXED_COPY` as `RECAP_ACTION_<NAME>`; re-exported by `kb_persona` (split test).
- FE: `KbRunNextStep.kind` adds `"run_recap"`, `recap_expected?: boolean`. Poll: a run whose latest
  message is `run_result` with `recap_expected` and `created_at` within `RUN_POLL.recapWaitMs`
  (120 000) of now is "awaiting recap" ⇒ poll every `RUN_POLL.recapMs` (4 000) until a `run_recap`
  message for it arrives or the wait passes. Bubble: `autoSummary` prop ⇒ Badge
  `t("kb.chat-bubble.auto-summary")` "Tóm tắt tự động" / EN "Auto summary"; KbChat passes
  `m.next_step?.kind === "run_recap"`.

## STAGES (DAG)
### Stage 1 (parallel, no shared file)
| Agent | T-x | FILES TO WRITE |
|---|---|---|
| A backend | T-1, T-2, T-3 | `services/runtime/ai/{run_recap_facts,run_recap}.py` (new), `ai/chat_run_followup.py`, `ai/kb_run_message.py`, `ai/guard/__init__.py`, `ai/llm_feature_tier.py`, `ai/kb_persona_copy.py`, `ai/kb_persona.py`, `services/api/_kb_chat_follow.py`, `services/tests/test_run_recap.py` (new), `services/tests/test_run_recap_hook.py` (new), `services/tests/test_guard_surfaces.py` |
| B frontend + guides | T-4, T-6 | `services/ui-v2/src/lib/kbCardTypes.ts`, `src/components/kb/{runResultPoll.ts,runResultPoll.test.ts,ChatBubble.tsx,ChatBubble.test.tsx}`, `src/pages/KbChat.tsx`, `src/i18n/en/kb.json`, `src/i18n/vi.json` (generated), `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` |
| C ADR + golden | T-0, T-5 | `docs/roadmap/decisions/0102-kb-chat-run-recap-default-on.md`, `services/runtime/ai/eval/run_recap_golden.py` (new), `services/tests/fixtures/run_recap_golden/golden.json`, `services/tests/test_run_recap_golden_runner.py` (new) |
| D held-out (independent, has NOT seen prompt/verifier) | T-5 | `services/tests/fixtures/run_recap_golden/heldout.json` |
- Exit gate: `uvx ruff@0.16.0 check services/ scripts/` · `python -m py_compile` on new/changed .py ·
  `bash scripts/lint-guardrails.sh --staged`-equivalent on the diff · `cd services/ui-v2 && npm run check:fe && npm run test`.
- Handoff: `docs/_handoff/kb-chat-run-recap-stage-1-done.md` (orchestrator writes).

### Stage 2: senior review (G8) → security scan (G9) → commit → push → CI pipeline `RUN_CI=true`
(`be-checks` runs the new pytest on PG; `fe-checks`). Real E2E (T-7) needs the stack deployed on EKS:
only `deploy-eks` after merge into `ci` does that — see the final report.

## ERROR RECOVERY
Agent returns short ⇒ rerun the missing slice narrowly. Freshness tool unavailable ⇒ `unverified`.
