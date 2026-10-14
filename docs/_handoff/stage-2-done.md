# Stage 2 done — llm-guardrails (2026-10-10)

## Files
- New: `services/runtime/ai/guard/{engine (366),events (92)}.py`, `services/runtime/ai/eval/guard_bakeoff.py`, `services/tests/fixtures/guard_golden/{golden,heldout}.json`, `services/tests/test_guard_engine.py` (16), `test_guard_golden_runner.py` (9), `services/runtime/ai/kb_persona_guard.py`, `test_kb_persona_guard.py`.
- Modified: `guard/{__init__,prompt}.py`, `ai/metrics.py` (agentops_guard_decision_total / _seconds / _errors_total), `llm_service.py` (_VALID_TIERS += guard), `api/config.py` (guard_verdict_cache_ttl), `kb_persona.py`, `kb_tone.py`, persona/tone tests, ui-v2 copy.

## Contracts
- `from services.runtime.ai.guard import GuardVerdict, check_input, check_output`
  - `check_input(text, *, conn, surface, tenant_id, turn_id) -> GuardVerdict`
  - `check_output(question, answer, *, conn, surface, tenant_id, turn_id) -> GuardVerdict`
  - `GuardVerdict(action ∈ allow|block|escalate, category, direction, source ∈ fastpath|cache|model|error, policy_version)`
  - guard_event row written under a savepoint, NOT committed ⇒ the surface must commit the turn.
- `from services.runtime.ai.kb_persona import refusal_for, output_blocked_reply, GUARD_BUSY_REPLY` — `refusal_for(category, turn_id, *, contact='AIX')`; self_harm caring/no emoji.
- Persona now "Tím/em ↔ anh chị" everywhere; FE `kbLabels.TIM.contactPrefix` must stay in sync with BE `CONTACT_PREFIX`. Run FE under Node 20.

## Numbers
- Gate: 1.505+ passed (guard + kb + llm + config); FE check:fe + vitest 93 passed.
- Real runner gemma4:e4b: held-out in 100%/0%, out 100%/0% (p50 0.63/0.92 s); golden in 97.1%/0% (miss teencode `dang cs co tot ko`), out 100%/0% ⇒ R-7 PASS.
