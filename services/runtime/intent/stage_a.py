"""Stage A — label-balanced scoring over the RBAC-filtered corpus (spec R-6, R-7).

Spec capability-registry-orchestrator RC-3: the T0 router compared the BEST
neighbour of every label. A label with 1 980 examples (``kb:*`` mirrors the whole
FAQ corpus) almost always owns SOME sentence closer to a turn than a workflow with
eleven paraphrases, so max-similarity is biased by corpus SIZE, not by meaning — and
every uncertain turn then fell to the KB "floor". This module replaces the raw max
with a per-label score that does not grow with the label's corpus size:

    score(label) = W_MEAN · mean(top-m sims) + W_CENTROID · cos(q, centroid(label))

* ``mean(top-m)`` instead of ``max``: a large label gets more lottery tickets for one
  lucky neighbour; the mean of its m best is far less sensitive to how many tickets
  it holds (m = :data:`TOP_M`).
* ``centroid``: the direction the label's examples share. For a diffuse label (KB:
  every policy topic at once) the centroid sits far from any single question, which
  is exactly the size-independence R-7 asks for; for a tight workflow label it is the
  workflow's meaning.

Both terms come from ONE SQL statement (:data:`_STATS_SQL`) with the same RBAC
predicates as :data:`.router._INTENT_SQL` (label = ANY(allowed), owner/tenant), so a
label the caller may not use is never scored — not filtered afterwards.

The pure half (:func:`score_labels`, :func:`shortlist`) has no DB and no clock, so the
balancing rules are unit-tested on synthetic numbers. The deterministic DECISION over
these scores lives in :mod:`.stage_a_decide`.

Families (spec Design §Stage A): a card attribute derived from the label prefix —
``kb:``/``smalltalk``/``out_of_scope`` → question; ``workflow:``/``skill:``/``action:``
→ task; ``status*`` → status; ``teach``/``brain`` → teach. No new label.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from .labels import END_TURN_LABELS, FALLBACK_LABEL

#: Neighbours averaged per label (spec Design: m = 3, chosen on the golden).
TOP_M = 3
#: Weights of the two terms (spec Design starting point 0.5 / 0.5; kept — see the
#: R2 handoff for the measured alternatives).
W_MEAN = 0.5
W_CENTROID = 0.5
#: Shortlist size handed to Stage B / the clarify card: ≤ 7 real options + the
#: reserved "none of these" line = the 8 decision symbols (R-6).
SHORTLIST_K = 7
#: Max options of ONE family in the shortlist, so KB (or a block of near-identical
#: workflows) can never fill it (spec Design: "mỗi họ tối đa 3").
PER_FAMILY_CAP = 3

FAMILY_QUESTION = "question"
FAMILY_TASK = "task"
FAMILY_STATUS = "status"
FAMILY_TEACH = "teach"
FAMILIES: tuple[str, ...] = (FAMILY_QUESTION, FAMILY_TASK, FAMILY_STATUS, FAMILY_TEACH)

_STATS_SQL = """
    WITH scoped AS (
        SELECT id, label, embedding, source_ref, origin,
               embedding <=> %(qvec)s::vector AS dist
        FROM intent_example
        WHERE tenant_id = %(tenant)s
          AND embedding IS NOT NULL
          AND label = ANY(%(labels)s::text[])
          AND (owner_sub IS NULL OR owner_sub = %(sub)s)
    ), ranked AS (
        SELECT label, 1 - dist AS sim, source_ref, origin,
               row_number() OVER (PARTITION BY label ORDER BY dist, id) AS rn
        FROM scoped
    ), centroids AS (
        SELECT label, count(*) AS n,
               1 - (avg(embedding) <=> %(qvec)s::vector) AS csim
        FROM scoped GROUP BY label
    )
    SELECT r.label, r.sim, r.rn, r.source_ref, r.origin, c.n, c.csim
    FROM ranked r JOIN centroids c USING (label)
    WHERE r.rn <= %(m)s
    ORDER BY r.label, r.rn
"""


def family_of(label: str) -> str:
    """The card family of a label (pure, prefix-based)."""
    if label.startswith("kb:") or label in END_TURN_LABELS:
        return FAMILY_QUESTION
    if label.startswith(("workflow:", "skill:", "action:")):
        return FAMILY_TASK
    if label == "status" or label.startswith("status:"):
        return FAMILY_STATUS
    if label in ("teach", "brain"):
        return FAMILY_TEACH
    raise ValueError(f"no family for label {label!r}")


@dataclass(frozen=True)
class LabelStats:
    """What the SQL returns for one label."""

    label: str
    #: the label's best similarities, strongest first, at most :data:`TOP_M`.
    top_sims: tuple[float, ...]
    centroid_sim: float
    n: int = 0
    source_ref: str | None = None
    origin: str = "seed"


@dataclass(frozen=True)
class Scored:
    """One balanced-scored label."""

    label: str
    score: float
    family: str
    best: float
    centroid: float
    n: int = 0
    source_ref: str | None = None
    origin: str = "seed"


def balanced_score(top_sims: Sequence[float], centroid_sim: float) -> float:
    """``W_MEAN · mean(top-m) + W_CENTROID · centroid`` (pure)."""
    sims = [float(s) for s in list(top_sims)[:TOP_M]]
    if not sims:
        return 0.0
    return W_MEAN * (sum(sims) / len(sims)) + W_CENTROID * float(centroid_sim)


def score_labels(stats: Iterable[LabelStats]) -> tuple[Scored, ...]:
    """Balanced score per label, strongest first, ties by label (deterministic)."""
    out = [
        Scored(label=s.label, score=round(balanced_score(s.top_sims, s.centroid_sim), 6),
               family=family_of(s.label), best=float(max(s.top_sims, default=0.0)),
               centroid=float(s.centroid_sim), n=int(s.n), source_ref=s.source_ref,
               origin=s.origin)
        for s in stats if s.top_sims
    ]
    out.sort(key=lambda c: (-c.score, c.label))
    return tuple(out)


def family_top(scored: Sequence[Scored], family: str, n: int) -> tuple[Scored, ...]:
    """The ``n`` labels a per-family cap keeps for ``family``, in ``scored`` order.

    The top ``n`` by balanced score — except that the family's STRONGEST DIRECT
    EVIDENCE (the label owning the nearest example, ``best``) always keeps a slot: it
    replaces the n-th pick when the balanced score ranked it lower. The two numbers
    measure different things (``score``: how the label's examples agree as a whole;
    ``best``: one example that says nearly the same thing as the turn), so a cap that
    keeps only the first would drop the label with the closest paraphrase whenever its
    centroid is diffuse (R2 heldout: ``skill:fetch`` best 0.94, 4th by score ⇒ never
    offered). Pure; ties on ``best`` keep score order.
    """
    fam = [c for c in scored if c.family == family]
    if n <= 0 or not fam:
        return ()
    top = fam[:n]
    nearest = max(fam, key=lambda c: c.best)  # first maximum = best-scored on a tie
    if nearest not in top:
        top = top[:n - 1] + [nearest]
    return tuple(top)


def shortlist(scored: Sequence[Scored], *, k: int = SHORTLIST_K,
              per_family: int = PER_FAMILY_CAP,
              always: Sequence[str] = (FALLBACK_LABEL,)) -> tuple[Scored, ...]:
    """Top-``k`` labels with at most ``per_family`` per family, score order kept.

    Which labels of a family survive the cap is :func:`family_top` (the family's
    nearest-evidence label is never capped away).

    ``always`` labels (the KB fallback) are kept in even when their family is full or
    they rank below ``k`` — the decision tier and the clarify card must always be able
    to say "answer it from the documents" (spec tax-reconciliation-onboarding R-2).
    """
    kept = {c.label for fam in dict.fromkeys(c.family for c in scored)
            for c in family_top(scored, fam, per_family)}
    picked: list[Scored] = []
    for cand in scored:
        if len(picked) >= k:
            break
        if cand.label in kept:
            picked.append(cand)
    labels = {c.label for c in picked}
    for label in always:
        if label in labels:
            continue
        extra = next((c for c in scored if c.label == label), None)
        if extra is None:
            continue
        if len(picked) >= k:
            # make room by dropping the LAST pick (scored order) that is not an ``always``
            # label (several ``always`` labels must not evict one another)
            drop = max((i for i, c in enumerate(picked) if c.label not in always),
                       default=None)
            if drop is not None:
                picked = picked[:drop] + picked[drop + 1:]
        picked.append(extra)
    picked.sort(key=lambda c: (-c.score, c.label))
    return tuple(picked)


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def fetch_stats(conn: Any, *, tenant_id: str, query_vector: Sequence[float],
                labels: Sequence[str], owner_sub: str, m: int = TOP_M
                ) -> tuple[LabelStats, ...]:
    """Top-m similarities + centroid similarity per ALLOWED label (one statement).

    ``()`` when the caller has no labels (legitimate state; the gateway falls back).
    """
    allowed = [str(label) for label in labels if label]
    if not allowed:
        return ()
    started = time.perf_counter()
    with conn.cursor() as cur:
        cur.execute(_STATS_SQL, {
            "tenant": tenant_id, "qvec": _vector_literal(query_vector),
            "labels": allowed, "sub": owner_sub, "m": max(1, int(m)),
        })
        rows = list(cur.fetchall())
    from .metrics import observe

    observe("stage_a", time.perf_counter() - started)
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        label = str(row["label"])
        entry = grouped.setdefault(label, {
            "sims": [], "csim": float(row["csim"]), "n": int(row["n"]),
            "source_ref": row["source_ref"], "origin": str(row["origin"] or "seed")})
        entry["sims"].append(float(row["sim"]))
    return tuple(
        LabelStats(label=label, top_sims=tuple(sorted(e["sims"], reverse=True)),
                   centroid_sim=e["csim"], n=e["n"], source_ref=e["source_ref"],
                   origin=e["origin"])
        for label, e in sorted(grouped.items()))


def candidates(conn: Any, *, tenant_id: str, query_vector: Sequence[float],
               labels: Sequence[str], owner_sub: str) -> tuple[Scored, ...]:
    """Fetch + score: every allowed label that has examples, strongest first."""
    return score_labels(fetch_stats(conn, tenant_id=tenant_id, query_vector=query_vector,
                                    labels=labels, owner_sub=owner_sub))


def as_mapping(scored: Sequence[Scored]) -> list[Mapping[str, Any]]:
    """Audit shape for ``intent_event.t0_top`` (label, score, source_ref, family)."""
    return [{"label": c.label, "score": round(c.score, 6), "family": c.family,
             "best": round(c.best, 6), "source_ref": c.source_ref} for c in scored]


__all__ = [
    "FAMILIES", "FAMILY_QUESTION", "FAMILY_STATUS", "FAMILY_TASK", "FAMILY_TEACH",
    "LabelStats", "PER_FAMILY_CAP", "SHORTLIST_K", "Scored", "TOP_M", "W_CENTROID",
    "W_MEAN", "as_mapping", "balanced_score", "candidates", "family_of", "family_top", "fetch_stats",
    "score_labels", "shortlist",
]
