"""ONE rule for KB vector columns across the ETL (kb-v2-port S4, round 9).

Vectors are carried from v2 verbatim on first sight (R-28: same model, saves an embed).
After that, their CONTENT belongs to ``knowledge.reembed`` alone: the canonical rebuild
(``reembed --table``) may legitimately rewrite them, and ``reembed --check`` judges them
on SERVED rows by cosine ≥ ``DRIFT_MIN_COS`` against a fresh embed. Therefore:

* the reconciliation checksum and the verifier's samples compare every written column
  EXCEPT vectors (:func:`compared_columns`) — a verbatim carry and a canonical rebuild
  both pass, corruption is still caught by the cosine rule;
* a later write pass does NOT overwrite a vector unless the text it embeds changed in v2
  (:func:`upsert_assignments`) — otherwise every re-run would revert the rebuild to
  v2's stale vectors and count the row as "updated" forever;
* vector PRESENCE on served rows stays ``verify.check_vectors`` (the same eligibility).

The vector columns and the text each one embeds come from ``reembed.TABLES``, the one
registry of KB vector homes; nothing here names a table.
"""
from __future__ import annotations


def _q(identifier: str) -> str:
    if '"' in identifier:
        raise ValueError(f"illegal identifier in plan: {identifier!r}")
    return f'"{identifier}"'


def vector_sources(spec) -> dict[str, tuple[str, ...]]:
    """Vector column → the WRITTEN columns its embedded text is built from.

    A pair whose text column the plan does not write (``kb_intent_example.text_folded``
    is GENERATED in v3) falls back to the table's primary text column, from which v3
    derives it."""
    from services.runtime.knowledge.reembed import TABLES

    written = set(spec.dst_columns)
    out: dict[str, tuple[str, ...]] = {}
    for table in TABLES:
        if table.name != spec.dst_table:
            continue
        for pair in table.pairs:
            cols = tuple(c for c in (pair.text_col, pair.context_col) if c and c in written)
            out[pair.vector_col] = cols or ((table.text_col,) if table.text_col in written
                                            else ())
    return out


def compared_columns(spec) -> tuple[str, ...]:
    """Every written column except the entity's vector columns."""
    vectors = vector_sources(spec)
    return tuple(c for c in spec.dst_columns if c not in vectors)


def upsert_assignments(spec, updatable: list[str]) -> tuple[str, list[str]]:
    """``(SET clause, no-op guard columns)`` for the writer's ``ON CONFLICT DO UPDATE``.

    A vector is replaced only when its source text changed — or when v3 has none yet
    (``COALESCE``: a NULL vector is filled from v2 rather than kept NULL, T-22 pass 3);
    the no-op guard ignores vectors, so a row whose only difference is a rebuilt vector
    is "unchanged"."""
    sources = vector_sources(spec)
    parts = []
    for c in updatable:
        src = sources.get(c)
        if src is None:
            parts.append(f"{_q(c)} = EXCLUDED.{_q(c)}")
            continue
        if not src:  # no written text to tie it to: keep what reembed owns
            parts.append(f"{_q(c)} = t.{_q(c)}")
            continue
        old = ", ".join(f"t.{_q(s)}" for s in src)
        new = ", ".join(f"EXCLUDED.{_q(s)}" for s in src)
        parts.append(f"{_q(c)} = CASE WHEN ROW({old}) IS DISTINCT FROM ROW({new}) "
                     f"THEN EXCLUDED.{_q(c)} ELSE COALESCE(t.{_q(c)}, EXCLUDED.{_q(c)}) END")
    guard = [c for c in updatable if c not in sources]
    return ", ".join(parts), guard


__all__ = ["compared_columns", "upsert_assignments", "vector_sources"]
