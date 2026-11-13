"""v2 → v3 ETL (T-41 / R-30, ADR-0069 §4).

One plan (data) + one engine (code). Public surface:

* :func:`services.runtime.etl_v2.job.run` — one pass: verify the plan against
  ``contracts/naming-map.json``, move every entity, reconcile row counts and
  checksums, write the cutover report. Raises
  :class:`services.runtime.etl_v2.job.EtlFailure` when the pass cannot be certified.
* :data:`services.runtime.etl_v2.plan.PLAN` — every entity across the five groups
  ADR-0069 §4 scopes (identity · workflows · recordings · knowledge · shift history);
  the knowledge group carries the v2-only KB data since kb-v2-port T-9.
* :mod:`services.runtime.etl_v2.verify` / ``scripts/etl/verify_kb_migration.py`` —
  independent post-pass verification (R-29).
* CLI: ``python -m scripts.etl.run_etl`` / ``scripts/etl/run_etl.py``.

Names on the SOURCE side are v2 names on purpose (``agents``, ``archetype``,
``agent_recordings``): this package reads the v2 schema, where those are the correct
identifiers. ``contracts/naming-map.json::exclude_paths`` carries the matching
allowlist entry, so the T-20 legacy-name gate does not flag this tree.
"""
from services.runtime.etl_v2.plan import GROUPS, PLAN, specs_for

__all__ = ["GROUPS", "PLAN", "specs_for"]
