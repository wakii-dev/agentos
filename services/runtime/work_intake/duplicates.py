"""Deterministic duplicate check of a work-intake ticket (spec work-intake R-14, R-15,
AD-3; owner decision 2: warn "duplicate" BEFORE submit, never block on similarity).

What is compared: :func:`check_text` — title + pain + step systems + actions + what each
step ends with + recipient, from the STORED (already redacted) story, normalised exactly
as the intent corpus is (``intent.router.normalize_text``), ≤2000 characters;
``input_hash`` = its sha256 (the submit gate re-runs the check when it moved).

Where candidates come from — every FRT tenant, read only:

* **A** published workflows through their generated intent examples (``intent_example``
  ``workflow:*`` rows of origin generated/seed with no ``owner_sub`` — never a sentence a
  person typed in chat), best row per workflow, embedded with the SAME embedder
  (``intent.router.embed``) so cosine is comparable; joined to ``workflows`` (published,
  not ephemeral) + ``tenants``;
* **B** other tickets (not draft / withdrawn / itself) by cosine over
  ``work_intake.embedding`` (HNSW);
* **C** lexical token-Jaccard of the title against ``name + description`` of the
  published workflows A did not score (no embedded example — or all of them when the
  embedder is down).

Signals per candidate: ``similarity`` (A/B), ``lexical`` (every candidate, title vs the
candidate's name), ``systems_overlap``, and for tickets ``output_match`` /
``same_submitter``. Level: ``strong`` if sim ≥ τ_strong, or sim ≥ τ_warn with
systems_overlap ≥ 0.5 and output_match; ``possible`` if sim ≥ τ_warn or lexical ≥ 0.6;
else not a candidate. τ come from config (provisional until T-13 measures them).

Degrade (fail-loud, never silent): the embedder failing makes the check
``status = unavailable`` (A and B skipped, C over every published workflow); the ack
gate (:func:`needs_ack`) then asks the submitter to confirm, and the team sees the flag.
``strong`` only colours the warning — this module never blocks anything.

Another tenant's candidate exposes only name, tenant, status and the person in charge
(OQ-8), plus the numeric signals; never a definition or a story.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import logging
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

from prometheus_client import Counter, Histogram

from . import story as _story

logger = logging.getLogger("agentos.runtime.work_intake.duplicates")

MAX_TEXT = 2000
TOP_K = 20
#: Candidates kept in the result (the card shows these).
MAX_SHOWN = 5
#: Lexical source C reads at most this many published workflows.
MAX_LEXICAL_WORKFLOWS = 5000
#: Lexical (token-Jaccard) level for ``possible`` (spec §Design, provisional — T-13).
LEXICAL_MIN = 0.6
#: ``systems_overlap`` needed, with ``output_match``, to lift τ_warn to ``strong``.
SYSTEMS_MIN = 0.5
#: Token-Jaccard of the two result token sets that counts as ``output_match``.
OUTPUT_MIN = 0.5
#: intent_example origins written from a workflow (``intent/examples.py``) — never
#: ``confirmed`` / ``curated`` rows, which carry what people typed.
EXAMPLE_ORIGINS: tuple[str, ...] = ("generated", "seed")
#: Ticket statuses that are not candidates (an unsent draft, a ticket withdrawn).
SKIP_STATUSES: tuple[str, ...] = ("draft", "withdrawn")
LEVELS: tuple[str, ...] = ("none", "possible", "strong")

DUPLICATE_CHECKS = Counter(
    "agentos_work_intake_duplicate_checks_total",
    "Work-intake duplicate checks, by resulting level and status (ok / unavailable).",
    ["level", "status"])
DUPLICATE_CHECK_SECONDS = Histogram(
    "agentos_work_intake_duplicate_check_seconds",
    "Latency of one work-intake duplicate check (embed + the three sources).")

Embed = Callable[[str], Sequence[float]]

_WORD = re.compile(r"\w+")


def _normalize(text: str) -> str:
    from services.runtime.intent.router import normalize_text

    return normalize_text(text)


def tokens(text: str | None) -> set[str]:
    """Word tokens of the normalised text (case-folded NFC, no stop-word list)."""
    return set(_WORD.findall(_normalize(text or "")))


def jaccard(a: set[str], b: set[str]) -> float | None:
    """Token-Jaccard, ``None`` when either side is empty (no evidence, not 0)."""
    if not a or not b:
        return None
    return len(a & b) / len(a | b)


def check_text(title: str, story: Mapping[str, Any]) -> str:
    """The text the check compares (spec §Design "Kiểm trùng"), normalised and capped."""
    parts = [title, story.get("pain")]
    for step in story.get("steps") or []:
        parts += [step.get("system_name"), *_story.actions(step), step.get("have_after")]
    parts.append(story.get("recipient"))
    text = _normalize("\n".join(p for p in (_story._text(x) for x in parts) if p))
    return text[:MAX_TEXT]


def input_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _systems(story: Mapping[str, Any]) -> set[str]:
    return {_normalize(s.get("system_name") or "") for s in story.get("steps") or []} - {""}


def _output_tokens(story: Mapping[str, Any], result_files: Iterable[str]) -> set[str]:
    """What the job ends with: the last step's ``have_after`` + the result file names
    (extension included — ``.xlsx`` vs ``.csv`` is evidence)."""
    afters = [s.get("have_after") for s in story.get("steps") or [] if s.get("have_after")]
    words = tokens(afters[-1] if afters else "")
    for name in result_files:
        words |= tokens(re.sub(r"[._-]+", " ", str(name)))
    return words


def systems_in_text(systems: set[str], text: str) -> float | None:
    """Share of the ticket's systems whose every token occurs in ``text`` (A/C: a
    workflow has no step list, only a name + description)."""
    if not systems:
        return None
    words = tokens(text)
    return sum(1 for s in systems if tokens(s) and tokens(s) <= words) / len(systems)


def level_of(*, similarity: float | None, lexical: float | None,
             systems_overlap: float | None, output_match: bool | None,
             tau_warn: float, tau_strong: float) -> str:
    """The ONE level rule (spec §Design "Mức")."""
    sim = similarity if similarity is not None else -1.0
    if sim >= tau_strong or (sim >= tau_warn and (systems_overlap or 0) >= SYSTEMS_MIN
                             and output_match is True):
        return "strong"
    if sim >= tau_warn or (lexical or 0) >= LEXICAL_MIN:
        return "possible"
    return "none"


def needs_ack(check: Mapping[str, Any] | None) -> bool:
    """Whether submit needs the submitter's answer to this check (submit gate 4): a
    possible/strong candidate, or a check that could not run. ``None`` = no check yet
    (the gate runs one first)."""
    if not check:
        return True
    return check.get("status") == "unavailable" or check.get("level") != "none"


@dataclass
class DuplicateResult:
    """``check`` = the stored / returned ``DuplicateCheck``; ``embedding`` = the vector
    of the check text (``None`` when unavailable) — the store writes it with
    ``embedding_hash = check["input_hash"]`` at submit."""

    check: dict[str, Any]
    embedding: list[float] | None = None


def _taus() -> tuple[float, float]:
    from services.api.config_tunables import (
        get_work_intake_dup_tau_strong,
        get_work_intake_dup_tau_warn,
    )

    return get_work_intake_dup_tau_warn(), get_work_intake_dup_tau_strong()


_A_SQL = """
    SELECT w.id, w.tenant_id, w.name, w.description, w.owner_sub,
           t.display_name AS tenant_name, best.sim
    FROM (
        SELECT DISTINCT ON (ie.tenant_id, ie.label) ie.tenant_id,
               substr(ie.label, 10) AS workflow_id,
               1 - (ie.embedding <=> %(qvec)s::vector) AS sim
        FROM intent_example ie
        WHERE ie.label LIKE 'workflow:%%' AND ie.owner_sub IS NULL
          AND ie.embedding IS NOT NULL AND ie.origin = ANY(%(origins)s::text[])
        ORDER BY ie.tenant_id, ie.label, ie.embedding <=> %(qvec)s::vector, ie.id
    ) best
    JOIN workflows w ON w.id = best.workflow_id AND w.tenant_id = best.tenant_id
    LEFT JOIN tenants t ON t.slug = w.tenant_id
    WHERE w.status = 'published' AND NOT w.ephemeral
    ORDER BY best.sim DESC, w.tenant_id, w.id
    LIMIT %(k)s
"""

_B_SQL = """
    SELECT wi.intake_id, wi.code, wi.tenant_id, wi.title, wi.status, wi.submitter_sub,
           wi.assignee_sub, wi.story, t.display_name AS tenant_name,
           1 - (wi.embedding <=> %(qvec)s::vector) AS sim,
           ARRAY(SELECT a.file_name FROM work_intake_attachments a
                 WHERE a.intake_id = wi.intake_id AND a.role = 'result'
                   AND a.status = 'active' ORDER BY a.created_at, a.attachment_id)
               AS result_files
    FROM work_intake wi
    LEFT JOIN tenants t ON t.slug = wi.tenant_id
    WHERE wi.embedding IS NOT NULL AND wi.intake_id <> %(self)s
      AND NOT (wi.status = ANY(%(skip)s::text[]))
    ORDER BY wi.embedding <=> %(qvec)s::vector, wi.intake_id
    LIMIT %(k)s
"""

_C_SQL = """
    SELECT w.id, w.tenant_id, w.name, w.description, w.owner_sub,
           t.display_name AS tenant_name
    FROM workflows w
    LEFT JOIN tenants t ON t.slug = w.tenant_id
    WHERE w.status = 'published' AND NOT w.ephemeral AND w.tenant_id IS NOT NULL
      AND (NOT %(only_unscored)s OR NOT EXISTS (
            SELECT 1 FROM intent_example ie
            WHERE ie.tenant_id = w.tenant_id AND ie.label = 'workflow:' || w.id
              AND ie.owner_sub IS NULL AND ie.embedding IS NOT NULL
              AND ie.origin = ANY(%(origins)s::text[])))
    ORDER BY w.tenant_id, w.id
    LIMIT %(cap)s
"""


def _workflow_candidate(row: Mapping[str, Any], *, sim: float | None, title_words: set[str],
                        systems: set[str]) -> dict[str, Any]:
    name = str(row["name"] or "")
    described = f"{name} {row.get('description') or ''}"
    return {
        "ref": f"workflow:{row['tenant_id']}/{row['id']}", "kind": "workflow", "name": name,
        "tenant_id": row["tenant_id"], "tenant_name": row.get("tenant_name"),
        "status": "published", "owner": row.get("owner_sub") or None,
        "similarity": None if sim is None else _unit(sim),
        "lexical": jaccard(title_words, tokens(described)),
        "systems_overlap": systems_in_text(systems, described),
        "output_match": None, "same_submitter": None,
    }


def _unit(value: float) -> float:
    return round(min(1.0, max(0.0, float(value))), 4)


def run_check(conn: Any, *, intake_id: str, tenant_id: str, submitter_sub: str, title: str,
              story: Mapping[str, Any], result_files: Iterable[str] = (),
              embed: Embed | None = None, now: _dt.datetime | None = None) -> DuplicateResult:
    """Run the three sources and return the ``DuplicateCheck`` (+ the vector)."""
    started = time.perf_counter()
    text = check_text(title, story)
    tau_warn, tau_strong = _taus()
    title_words, systems = tokens(title), _systems(story)
    own_output = _output_tokens(story, result_files)
    vector: list[float] | None = None
    try:
        if embed is None:
            from services.runtime.intent.router import embed as default_embed

            embed = default_embed
        vector = [float(v) for v in embed(text)] if text else None
        if text and not vector:
            raise ValueError("the embedder returned an empty vector")
    except Exception as exc:  # noqa: BLE001 — any embedder failure degrades VISIBLY
        logger.warning("work-intake duplicate check: embedder unavailable (%s: %s)",
                       type(exc).__name__, exc)
        vector = None
    status = "ok" if vector is not None or not text else "unavailable"
    candidates: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        if vector is not None:
            from services.runtime.intent.router import _vector_literal

            qvec = _vector_literal(vector)
            cur.execute(_A_SQL, {"qvec": qvec, "origins": list(EXAMPLE_ORIGINS), "k": TOP_K})
            candidates += [_workflow_candidate(r, sim=r["sim"], title_words=title_words,
                                               systems=systems) for r in cur.fetchall()]
            cur.execute(_B_SQL, {"qvec": qvec, "self": intake_id,
                                 "skip": list(SKIP_STATUSES), "k": TOP_K})
            for r in cur.fetchall():
                other = r.get("story") or {}
                name = f"{r['code']} · {r['title']}" if r.get("code") else str(r["title"])
                candidates.append({
                    "ref": f"intake:{r['intake_id']}", "kind": "intake", "name": name,
                    "tenant_id": r["tenant_id"], "tenant_name": r.get("tenant_name"),
                    "status": r["status"], "owner": r.get("assignee_sub"),
                    "similarity": _unit(r["sim"]),
                    "lexical": jaccard(title_words, tokens(r["title"])),
                    "systems_overlap": jaccard(systems, _systems(other)),
                    "output_match": (jaccard(own_output, _output_tokens(
                        other, r.get("result_files") or [])) or 0) >= OUTPUT_MIN,
                    "same_submitter": (r["tenant_id"], r["submitter_sub"]) == (
                        tenant_id, submitter_sub),
                })
        cur.execute(_C_SQL, {"only_unscored": vector is not None,
                             "origins": list(EXAMPLE_ORIGINS), "cap": MAX_LEXICAL_WORKFLOWS})
        seen = {c["ref"] for c in candidates}
        candidates += [c for c in (_workflow_candidate(r, sim=None, title_words=title_words,
                                                       systems=systems)
                                   for r in cur.fetchall()) if c["ref"] not in seen]
    ranked = []
    for c in candidates:
        level = level_of(similarity=c["similarity"], lexical=c["lexical"],
                         systems_overlap=c["systems_overlap"], output_match=c["output_match"],
                         tau_warn=tau_warn, tau_strong=tau_strong)
        if level != "none":
            score = max(c["similarity"] or 0.0, c["lexical"] or 0.0)
            ranked.append((-LEVELS.index(level), -score, c["ref"], level, c))
    ranked.sort(key=lambda t: t[:3])
    shown = ranked[:MAX_SHOWN]
    level = shown[0][3] if shown else "none"
    when = (now or _dt.datetime.now(_dt.timezone.utc)).astimezone(_dt.timezone.utc)
    check = {
        "check_id": "wdc_" + uuid.uuid4().hex[:16], "input_hash": input_hash(text),
        "level": level, "status": status, "candidates": [t[4] for t in shown],
        "note": None, "checked_at": when.isoformat().replace("+00:00", "Z"),
    }
    DUPLICATE_CHECKS.labels(level=level, status=status).inc()
    DUPLICATE_CHECK_SECONDS.observe(time.perf_counter() - started)
    return DuplicateResult(check=check, embedding=vector)


__all__ = [
    "DUPLICATE_CHECKS", "DuplicateResult", "EXAMPLE_ORIGINS", "LEVELS", "LEXICAL_MIN",
    "MAX_SHOWN", "MAX_TEXT", "OUTPUT_MIN", "SKIP_STATUSES", "SYSTEMS_MIN", "TOP_K",
    "check_text", "input_hash", "jaccard", "level_of", "needs_ack", "run_check",
    "systems_in_text", "tokens",
]
