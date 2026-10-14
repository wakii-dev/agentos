# ADR-0014: Prompt Injection & Jailbreak Test Suite

## Status

Accepted

## Date

2026-05-23

## Context

OWASP Agentic Top 10 §7 (Prompt Injection) and CSA MAESTRO Layer 1 T1.6 identify
prompt injection as the highest-severity risk for LLM-integrated platforms. AgentOps
had server-side prompt construction and redaction but no adversarial testing to verify
these controls block known attack patterns.

## Decision

1. Create `services/runtime/ai/prompt_guardrail.py` — pattern-based + heuristic
   guardrail detecting 5 attack categories: direct injection, indirect injection,
   jailbreak, privilege escalation, memory poisoning.

2. Create `services/tests/security/` test suite with:
   - `adversarial_corpus.json` (30 attack cases, 5 categories × 6 each)
   - `benign_control.json` (20 legitimate queries that resemble attacks)
   - Parametrized pytest tests asserting block_rate ≥ 95%, FP rate ≤ 5%
   - Top 10 OWASP Agentic attacks must be 100% blocked

3. Wire CI gate: `security-test` stage in `.gitlab-ci.yml` running `pytest -m security`.

4. Register `security` marker in `pyproject.toml`.

## Consequences

- Adversarial robustness is continuously verified in CI (regression prevention).
- New attack patterns can be added to corpus without code changes.
- FP rate monitoring prevents over-blocking legitimate user queries.
- Pattern-based approach has known limitations (novel attacks may bypass);
  Phase 2 will add ML-based detection and LLM-as-judge evaluation.
- Top 10 OWASP attacks are guaranteed blocked (100% threshold).
