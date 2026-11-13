"""Process-IR compose v2 (spec teach-compose-v2): typed IR → deterministic DAG.

Per-element extraction (LLM, via the one gateway) produces a typed, evidence-carrying
Process IR; assembly, validation, governance and compilation to the skill DAG are
deterministic. Submodules are imported explicitly by their callers; this package
``__init__`` stays import-light (no metrics registration side effect here).
"""
