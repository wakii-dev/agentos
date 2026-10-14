# Validator Engineer — Onboarding Playbook

> **Document ID:** CASAN-OB-001
> **Version:** 1.0
> **Created:** 2026-05-23
> **Applies to:** All new Validator Engineers (L1–L3)

---

## Day 1–30: Foundation

### Week 1 — Environment & Context
- [ ] Workstation setup: Python 3.12 venv, pytest, ruff, pre-commit hooks
- [ ] Clone repo, run `pip install -r services/requirements.txt`
- [ ] Run full test suite: `.venv/bin/pytest -m 'not real' -n auto` — verify green
- [ ] Read CASAN overview: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §1–§4
- [ ] Read eval harness code: `services/runtime/ai/eval/` (harness.py, grounding.py, run_corpus.py)
- [ ] Read adversarial corpus: `services/tests/security/adversarial_corpus.json`
- [ ] Meet mentor (assigned L3 or senior L2)

### Week 2 — Security & Governance Context
- [ ] Read OWASP Agentic Top 10 mapping: `docs/security/owasp-agentic-mapping.md`
- [ ] Read CSA MAESTRO threat model: `docs/security/maestro-threat-model.md`
- [ ] Read Responsible AI Checklist: `docs/governance/responsible-ai-checklist.md`
- [ ] Read prompt guardrail implementation: `services/runtime/ai/prompt_guardrail.py`
- [ ] Read AI policy: `docs/governance/ai-policy.md`
- [ ] Understand DelegationLevel enum: `services/runtime/agent_types/__init__.py`

### Week 3 — Eval Framework Deep-Dive
- [ ] Read golden dataset template: `docs/agents/golden-dataset-template.md`
- [ ] Read LLM-as-judge framework: `docs/agents/llm-as-judge-framework.md`
- [ ] Run existing eval harness: `python -m services.runtime.ai.eval`
- [ ] Study `services/runtime/ai/eval/finance_validators.py` — understand validator pattern
- [ ] Read `services/runtime/ai/redactor.py` — understand PII handling

### Week 4 — First Contribution
- [ ] **First deliverable:** Extend one golden dataset for an existing domain pack (~30 cases)
  - Pick domain pack with mentor guidance
  - Follow `docs/agents/golden-dataset-template.md` schema
  - Cover all 5 categories: positive, boundary, adversarial, regression, drift
  - Submit PR, pass eval harness (100% expected pass rate)
- [ ] Pair with mentor on PR review
- [ ] Present findings in team standup

---

## Day 31–60: Depth

### Week 5–6 — Adversarial Testing
- [ ] Study OWASP Agentic attack patterns in depth (external resources)
- [ ] Add 10+ new adversarial cases to `adversarial_corpus.json`
- [ ] Verify block rate maintained ≥95% after additions
- [ ] Learn red-teaming techniques: prompt injection variants, jailbreak patterns
- [ ] Document new attack patterns discovered

### Week 7–8 — LLM-as-Judge Practice
- [ ] Implement one LLM-as-judge rubric for assigned domain
- [ ] Calibrate with human ratings (≥10 samples, measure agreement)
- [ ] Document rubric in standard format per `llm-as-judge-framework.md`
- [ ] Run cost analysis: tokens consumed per eval batch
- [ ] Present rubric + calibration results to team

---

## Day 61–90: Ownership

### Week 9–10 — Independent Dataset Design
- [ ] Design golden dataset for a new or expanding domain pack (target: 100+ cases)
- [ ] Define statistical sampling strategy for the domain
- [ ] Implement custom validator function in eval harness
- [ ] Integrate with CI: new pytest markers, regression gate

### Week 11–12 — Process & Mentorship
- [ ] Document lessons learned from onboarding (update this playbook)
- [ ] Shadow L3 lead on quarterly threat landscape review
- [ ] (L2+) Begin mentoring incoming L1 engineer
- [ ] (L3) Define 90-day team roadmap; present to Engineering Manager
- [ ] Participate in Responsible AI Checklist review session

---

## Reading List

### Required (Week 1–2)
1. CASAN Roadmap: `docs/architecture/agentops-casan-roadmap-to-level-5.html`
2. OWASP Agentic Top 10 (2025): https://owasp.org/www-project-agentic-ai/
3. CSA MAESTRO Framework: https://cloudsecurityalliance.org/research/guidance/maestro
4. ISO/IEC 42001:2023 overview (internal summary): `docs/governance/statement-of-applicability.md`
5. Eval harness source: `services/runtime/ai/eval/`

### Recommended (Month 2–3)
6. OWASP LLM Top 10 (2025): https://owasp.org/www-project-top-10-for-large-language-model-applications/
7. "Red Teaming Language Models" (Anthropic, 2022)
8. "Judging LLM-as-a-Judge" (Zheng et al., 2023)
9. DeepEval documentation: https://docs.confident-ai.com/
10. Prompt injection taxonomy (Simon Willison's blog)

---

## Tooling Setup Checklist

```bash
# Python environment
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r services/requirements.txt

# Verify eval harness
python -m services.runtime.ai.eval

# Run security tests
pytest services/tests/security/ -v

# Run full suite (no external calls)
pytest -m 'not real' -n auto

# Lint
ruff check services/ scripts/

# Prompt guardrail review
python -c "from services.runtime.ai.prompt_guardrail import check_prompt; print('OK')"
```

---

## Mentorship Pairing Model

| New Hire Level | Mentor Level | Cadence | Duration |
|----------------|--------------|---------|----------|
| L1 | L2 or L3 | Daily standup + weekly 1:1 | 90 days |
| L2 | L3 Lead | Weekly 1:1 + bi-weekly deep-dive | 60 days |
| L3 | Engineering Manager | Weekly 1:1 + monthly strategy | 30 days |

### Mentor Responsibilities
- Review all PRs from mentee during onboarding period
- Pair on first golden dataset contribution
- Provide feedback on rubric design and calibration
- Escalate blockers to Engineering Manager
- Sign off on onboarding completion (checklist 100%)

---

## Success Criteria (End of 90 Days)

| Level | Criteria |
|-------|----------|
| L1 | 1 golden dataset extended (30+ cases), 1 adversarial corpus contribution, all tests green |
| L2 | 1 golden dataset designed (100+ cases), 1 LLM-as-judge rubric calibrated, 1 eval harness extension |
| L3 | Team roadmap defined, hiring plan for remaining FTE, validation strategy draft |
