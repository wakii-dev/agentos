"""Repo-level ``tools`` package (standalone utilities, not part of ``services``).

Currently hosts :mod:`tools.llm_sim` — the OpenAI-compatible LLM simulator used by
the enterprise-scale perf plan. Kept a real package (not a loose script) so it
imports the same way in the sim image (``tools.llm_sim.app:app``) and in the unit
test (``from tools.llm_sim import responder``).
"""
