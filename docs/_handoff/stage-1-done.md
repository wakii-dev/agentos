# Stage 1 done — llm-guardrails (2026-10-10)

## Files
- New: `services/runtime/ai/guard/{__init__,default_policy.json,prompt,policy_store}.py`, `services/runtime/migrations/guard_tables.py`, `services/runtime/ai/llm_structured_fallback.py`, tests `test_guard_policy.py` (13), `test_guard_prompt.py` (19), `test_llm_structured_fallback.py`, `test_kb_answer_verify.py`.
- Modified: `services/api/config_llm.py` (tier `guard`, openai_compat, `gemma4:e4b`, base_url blank ⇒ fail-loud), `services/runtime/migrations/__init__.py`, `services/runtime/ai/{llm_service (499 LOC),metrics,kb_answer_verify,kb_persona,kb_answer_frames,redactor}.py`, `services/runtime/scoring/evaluate.py`, `infra/helm/agentops-{api,worker}/values-local.yaml` (LLM_*_GUARD → host-ollama, extra_body none).

## Contracts
- `policy_store.get_guard_policy(conn, tenant_id, surface) -> dict` (tenant > default > fixture; sot_cache ns `guard_policy`); `update_guard_policy(conn, *, tenant_id, surface, categories, allow_examples, fail_closed=True, support_contact='AIX', updated_by)` bumps version + invalidates.
- `prompt.build_input_prompt(policy, text) -> (system, user)`, `build_output_prompt(policy, question, answer)`, `parse_guard_label(raw) -> (action, category)` fail-closed ⇒ `('block','none')`.
- Policy categories: politics, religion, sexual, violence, illegal, hate, self_harm (action `escalate`), jailbreak; `support_contact='AIX'`.
- `kb_persona.PERSONA_FRAME_LINES` = closed list of opener/closer lines exempt from the per-sentence citation rule (`REASON_UNCITED_SENTENCE`).
- Metric `agentops_llm_structured_output_fallback_total{feature,stage}`.

## Numbers
- Gate: 1.483 passed / 1 skipped (`test_guard_* test_llm* test_kb_* test_config* test_migration* test_redactor test_scoring* test_ai_gateway`); ruff clean.
- TD-0310 (Gemma 4, 3 trials each): evaluate 0/3→3/3, analyze_requirement 0/3→3/3, extract_intake 0/3→3/3, generate_agent_specs 0/3→3/3 (schema-retry recovers empty first turn). TD-0310 Done.
- Pre-existing red unrelated: `test_intake_extractor::test_mock_doisoat_chain_builds_end_to_end` (TD-0193).
