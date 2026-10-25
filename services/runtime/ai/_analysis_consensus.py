"""k-sample CONSENSUS over the analyzer's structured facts (spec teach-recorded-workflow-e2e
R-2 / R-9; golden round 6, §13.3 variance group V).

Why: ``temperature=0`` did not make the analysis reproducible on the serving endpoint — two
golden runs on one image extracted different facts for 15/23 requirements (a source as an
upload in one run and an output in the next, an ``iterate`` list present / absent, a rule
with / without its structured evidence), and the deterministic composer turned each variant
into a different team (offline re-compose: same analysis ⇒ same draft, 23/23). The model is
not made "more accurate" here (no prompt change): the harness asks it ``k`` times and keeps
only what a MAJORITY of the answers say.

Harness mapping (rules §0): **Validation** (a fact enters the analysis only with majority
support — deterministic vote, fail-loud counts) + **Context** (facts are normalised to what
the composer reads — names and wording are NOT facts, so differently worded answers that
say the same thing agree) + **Observability** (every sample is its own ``ai_invocations``
row with ``metadata.consensus_sample``; counters ``agentos_analysis_consensus_facts_total``).

Fact keys (name- and wording-free; ``n`` = occurrence of the same key in one answer):

* data source — identity ``(role, access_method, n)``; detail = per-item list (``iterate``
  key + values), fixed values, run-param keys, catalog tool, recording group, site host;
* operation — identity ``(kind, sentence of the person's text its quote points at, n)``;
  detail (rule kinds) = the structured rule evidence (``_op_grounding.rule_evidence`` —
  the gate's own reader): type, columns, operator, values, direction, group-by, function,
  output name, normalizers; an aggregate is read as the ONE aggregate it compiles to
  (``_rule_params.merged_aggregate``: group-by set + measures), so one item per measure,
  measures in one item and a sketch-level group-by are the same detail;
* approval gate — ``(sentence of its quote | role, n)``; system action — ``(tool, host, n)``;
  business-rule check — the check itself; notify — ``requested`` and each recipient.

Vote (``valid`` = answers that parsed; ``need`` = ``valid // 2 + 1``): an identity is kept
with ≥ ``need`` answers; its detail is the majority detail. No majority (a tie) ⇒ never
guessed: a rule operation is kept for the PERSON to answer (``open_question`` ⇒ the op gate
holds it ⇒ ``rule_questions``, R-9); any other split fact is dropped and a clarification
asked. The output is the answer that agrees most with the majority (content hash on a tie),
minority facts removed, majority facts it lacks taken from the holder with the smallest
content digest (never the submission order) — so a unanimous run returns a real answer
verbatim and any order of the same answers gives the same analysis. Pure + deterministic except
:func:`sample_concurrently` (threads); nothing here names a business process.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Iterable

from prometheus_client import Counter

from ._op_grounding import CONSENSUS_BY, RULE_OP_KINDS, fold, question_for, rule_evidence
from ._rule_params import merged_aggregate
from ._text_provenance import instruction_text
from .skill_labels import NOTIFY_CONFIRM_QUESTION

logger = logging.getLogger(__name__)

#: Answers requested per analysis (odd ⇒ no presence tie when every answer parses).
DEFAULT_SAMPLES = 3
#: Upper bound of the tenant override (cost: one LLM call per sample).
MAX_SAMPLES = 5
#: ``tenant_config`` key overriding :data:`DEFAULT_SAMPLES` (integer 1..MAX; 1 = off).
TENANT_KEY = "analyzer.consensus_samples"

#: The sample index of the analyzer call running in this context (``ai_invocations``).
CURRENT_SAMPLE: contextvars.ContextVar[int | None] = contextvars.ContextVar(
    "analysis_consensus_sample", default=None)

CONSENSUS_FACTS_TOTAL = Counter(
    "agentos_analysis_consensus_facts_total",
    "Analysis facts by consensus verdict (kept · dropped · replaced · added · asked)",
    ["verdict"],
)

#: Key carrying the vote counts on a consensus answer until grounding files them.
VOTES_KEY = "consensus_votes"

_SENTENCE_RE = re.compile(r"[.!?;\n]+")
_SECTIONS = ("data_sources", "detailed_operations", "human_gates", "system_actions")


def samples_for(tenant_id: str, store: Any = None) -> int:
    """Samples for ``tenant_id``: the tenant override, else :data:`DEFAULT_SAMPLES`. An
    unreadable or malformed override falls back to the default (logged)."""
    if not tenant_id:
        return DEFAULT_SAMPLES
    try:
        from ..tenant_config_store import get_value
        if store is None:
            from ..store import Store
            store = Store()
        raw = get_value(store, tenant_id, TENANT_KEY)
    except Exception:  # noqa: BLE001 - unreadable override ⇒ the documented default, logged
        logger.warning("consensus samples unreadable for tenant %s", tenant_id, exc_info=True)
        return DEFAULT_SAMPLES
    try:
        value = int(str(raw).strip()) if raw is not None else DEFAULT_SAMPLES
    except ValueError:
        logger.warning("tenant %s: %s=%r is not an integer", tenant_id, TENANT_KEY, raw)
        return DEFAULT_SAMPLES
    return value if 1 <= value <= MAX_SAMPLES else DEFAULT_SAMPLES


def sample_concurrently(sample: Callable[[], Any], k: int) -> tuple[list[Any], list[Exception]]:
    """Run ``sample`` ``k`` times concurrently (each in a copy of the caller's context with
    :data:`CURRENT_SAMPLE` set). Results are in SUBMISSION order (never completion order).
    Returns ``(results, errors)``; an answer that raised is left out of ``results``."""
    def one(i: int) -> Any:
        CURRENT_SAMPLE.set(i)
        return sample()

    if k <= 1:
        try:
            return [sample()], []
        except Exception as exc:  # noqa: BLE001 - handed back to the caller, who re-raises
            return [], [exc]
    with ThreadPoolExecutor(max_workers=k, thread_name_prefix="analysis-sample") as pool:
        futures = [pool.submit(contextvars.copy_context().run, one, i) for i in range(k)]
    results: list[Any] = []
    errors: list[Exception] = []
    for future in futures:
        exc = future.exception()
        if exc is None:
            results.append(future.result())
        elif isinstance(exc, Exception):
            errors.append(exc)
        else:  # pragma: no cover - KeyboardInterrupt / SystemExit are not ours to keep
            raise exc
    return results, errors


# ── fact keys ───────────────────────────────────────────────────────────────

def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _sentences(text: str) -> list[str]:
    return [fold(s) for s in _SENTENCE_RE.split(instruction_text(text))]


def _where(quote: Any, sentences: list[str]) -> Any:
    """The sentence of the person's text a quote points at (its first segment), else the
    quote's folded words — wording around the same request agrees."""
    segment = next((fold(s) for s in re.split(r"…|\.\.\.", str(quote or "")) if fold(s)), "")
    if not segment:
        return None
    hit = next((i for i, s in enumerate(sentences) if f" {segment} " in f" {s} "), None)
    return ("s", hit) if hit is not None else ("q", segment)


def _host(url: Any) -> str:
    match = re.match(r"^[a-z][a-z0-9+.-]*://([^/:?#]+)", str(url or "").strip().lower())
    return match.group(1).rstrip(".") if match else ""


def _source_key(ds: dict, _sentences: list[str]) -> tuple[Any, Any]:
    role = str(ds.get("role") or "input").strip().lower()
    access = "" if role == "output" else str(ds.get("access_method") or "").strip().lower()
    it = ds.get("iterate") if isinstance(ds.get("iterate"), dict) else None
    items = sorted(fold((v or {}).get("value")) for v in (it or {}).get("values") or []
                   if isinstance(v, dict))
    fixed = ds.get("fixed_params") if isinstance(ds.get("fixed_params"), dict) else {}
    detail = (
        (fold(it.get("key")), tuple(items)) if it else None,
        tuple(sorted((fold(k), fold(v)) for k, v in fixed.items())),
        tuple(sorted(fold((p or {}).get("key")) for p in ds.get("params") or []
                     if isinstance(p, dict))),
        fold(ds.get("tool")), bool(ds.get("recording_group")), _host(ds.get("target_url")))
    return (role, access), detail


def _op_key(op: dict, sentences: list[str]) -> tuple[Any, Any]:
    kind = str(op.get("kind") or "").strip().lower()
    detail = None
    merged = merged_aggregate(op) if kind in RULE_OP_KINDS else None
    if merged is not None:   # one canonical aggregate, whatever the answer's item layout
        detail = ("aggregate", _canon(sorted(fold(g) for g in merged["group_by"])),
                  _canon(sorted([fold(a["field"]), a["func"], fold(a["as"])]
                                for a in merged["aggregations"])))
    elif kind in RULE_OP_KINDS:
        detail = tuple(sorted(_canon([e["type"], sorted(fold(c) for c in e["columns"]),
                                      e["operator"], sorted(fold(_canon(v)) for v in e["values"]),
                                      e.get("keep"), sorted(fold(c) for c in e["group_by"]),
                                      e["function"], [fold(c) for c in e["as"]],
                                      sorted(e["normalizers"]),
                                      sorted(fold(c) for c in e["value_columns"]),
                                      [fold(c) for c in e["var_name"] + e["value_name"]]])
                              for e in rule_evidence(op)))
    return (kind, _where(op.get("quote"), sentences)), detail


def _gate_key(gate: dict, sentences: list[str]) -> tuple[Any, Any]:
    return (_where(gate.get("quote"), sentences) or fold(gate.get("role")),), None


def _action_key(action: dict, _sentences: list[str]) -> tuple[Any, Any]:
    return (fold(action.get("tool")), _host(action.get("target_url"))), None


_KEYS = {"data_sources": _source_key, "detailed_operations": _op_key,
         "human_gates": _gate_key, "system_actions": _action_key}


def _facts(answer: dict, sentences: list[str]) -> dict[tuple, list[tuple[Any, int, dict]]]:
    """``{(section, identity, n): [(detail, position, item)]}`` of one answer."""
    out: dict[tuple, list[tuple[Any, int, dict]]] = {}
    for section in _SECTIONS:
        seen: dict[Any, int] = {}
        for pos, item in enumerate(answer.get(section) or []):
            if not isinstance(item, dict):
                continue
            ident, detail = _KEYS[section](item, sentences)
            n = seen[ident] = seen.get(ident, -1) + 1
            out[(section, ident, n)] = [(detail, pos, item)]
    for br in answer.get("business_rules") or []:
        if isinstance(br, dict) and isinstance(br.get("check"), dict):
            out.setdefault(("business_rules", _canon(br["check"]), 0), [(None, 0, br)])
    return out


# ── vote ────────────────────────────────────────────────────────────────────

def _majority(values: list[Any], need: int) -> tuple[bool, Any]:
    """``(found, value)`` — the value at least ``need`` answers share."""
    for value in dict.fromkeys(_canon(v) for v in values):
        if sum(_canon(v) == value for v in values) >= need:
            return True, next(v for v in values if _canon(v) == value)
    return False, None


def consensus(answers: Iterable[Any], text: str) -> tuple[dict | None, dict[str, Any]]:
    """The majority analysis of ``answers`` (module docstring) + its stats. ``None`` when no
    answer is an object."""
    valid = [a for a in answers if isinstance(a, dict)]
    stats: dict[str, Any] = {"valid": len(valid), "kept": 0, "dropped": 0, "replaced": 0,
                             "added": 0, "asked": 0, "representative": 0}
    if len(valid) <= 1:
        return (dict(valid[0]) if valid else None), stats
    need = len(valid) // 2 + 1
    sentences = _sentences(text)
    facts = [_facts(a, sentences) for a in valid]
    keys = list(dict.fromkeys(k for f in facts for k in f))
    support = {k: [f[k][0][0] for f in facts if k in f] for k in keys}
    agreed = {k: _majority(support[k], need) for k in keys if len(support[k]) >= need}

    def agreement(f: dict) -> int:
        return sum(1 if k in agreed and (not agreed[k][0] or _canon(agreed[k][1]) ==
                                         _canon(f[k][0][0])) else -1 for k in f)

    # Ties broken by the answer's own content (not its position): any order of the same
    # answers gives the same analysis, wording included.
    rep = max(range(len(valid)), key=lambda i: (agreement(facts[i]), _digest(valid[i])))
    stats["representative"] = rep
    out = dict(valid[rep])
    asks: list[str] = []
    placed: dict[str, list[tuple[tuple[float, int], dict]]] = {}
    for key in keys:
        section, ident = key[0], key[1]
        mine = facts[rep].get(key)
        holders = [f[key][0] for f in facts if key in f]
        rule_op = section == "detailed_operations" and ident[0] in RULE_OP_KINDS
        if key not in agreed:
            tie = 2 * len(holders) == len(valid)
            if tie and rule_op:                       # the person decides (R-9)
                item, verdict = _ask((mine or holders)[0][2]), "asked"
            elif tie and section == "data_sources":
                item, verdict = None, "asked"
                asks.append(_split_question(section, (mine or holders)[0][2]))
            else:                                     # a minority fact: never composed
                item, verdict = None, "dropped"
        else:
            found, detail = agreed[key]
            match = [h for h in holders if found and _canon(h[0]) == _canon(detail)]
            # A fact the representative lacks comes from the holder chosen by CONTENT
            # (digest), never by submission order (review CMP-14).
            donor = mine[0] if mine and (not found or match and mine[0] in match) else \
                min(match or holders, key=lambda h: _digest(h[2]))
            item = donor[2]
            verdict = "kept" if mine and donor is mine[0] else ("replaced" if mine else "added")
            if not found and rule_op:
                item, verdict = _ask(item), "asked"
            elif not found:
                asks.append(_split_question(section, item))
                verdict = "asked"
        if verdict:
            stats[verdict] += 1
        if item is not None:
            placed.setdefault(section, []).append((_anchor(key, facts, rep), item))
    for section in _SECTIONS:
        if section in placed or section in out:
            out[section] = [item for _, item in sorted(placed.get(section, []),
                                                       key=lambda x: x[0])]
    checks = [item for _, item in placed.get("business_rules", [])]
    prose = [b for b in valid[rep].get("business_rules") or []
             if not (isinstance(b, dict) and isinstance(b.get("check"), dict))]
    if prose or checks or "business_rules" in out:
        out["business_rules"] = prose + checks
    _vote_notify(out, valid, need, stats, asks, rep)
    if asks:
        out["clarification_needed"] = list(dict.fromkeys(
            [*(out.get("clarification_needed") or []), *asks]))
    for verdict in ("kept", "dropped", "replaced", "added", "asked"):
        if stats[verdict]:
            CONSENSUS_FACTS_TOTAL.labels(verdict).inc(stats[verdict])
    # The votes travel with the answer; the grounding layer files them under
    # ``grounding.consensus`` (``_analysis_grounding.ground_analysis``) — observable per run.
    # (``representative`` is an index into the submission order — not a fact of the run.)
    out[VOTES_KEY] = {k: v for k, v in stats.items() if k != "representative"}
    return out, stats


def _digest(answer: dict) -> str:
    return hashlib.sha256(_canon(answer).encode()).hexdigest()


def _anchor(key: tuple, facts: list[dict], rep: int) -> tuple[float, int]:
    """Where a kept fact goes: the representative's position; a fact it lacked goes right
    after the nearest earlier fact of its donor answer that the representative has."""
    if key in facts[rep]:
        return float(facts[rep][key][0][1]), 0
    donor = min((f for f in facts if key in f), key=lambda f: _digest(f[key][0][2]))
    pos = donor[key][0][1]
    before = [facts[rep][k][0][1] for k, v in donor.items()
              if k[0] == key[0] and v[0][1] < pos and k in facts[rep]]
    return (max(before) + 0.5 if before else -0.5), pos


def _ask(op: dict) -> dict:
    """A rule op the answers split on: the person decides (R-9), never the vote."""
    return {**op, "open_question": question_for(op, {"code": "consensus_split"}),
            "question_by": CONSENSUS_BY}   # structural: the op gate never releases it


def _split_question(section: str, item: dict) -> str:
    name = " ".join(str(item.get("name") or item.get("role") or "").split())[:80]
    what = {"data_sources": "nguồn dữ liệu"}.get(section, "bước")
    return f"Em chưa chắc về {what} “{name}” — anh chị mô tả cụ thể hơn giúp em?"


def _vote_notify(out: dict, valid: list[dict], need: int, stats: dict, asks: list[str],
                 rep: int) -> None:
    """``requested`` by majority (a split ⇒ no message + a question); a recipient is kept
    only when a majority names it."""
    notes = [a.get("notify") if isinstance(a.get("notify"), dict) else {} for a in valid]
    if not any(notes):
        return
    found, requested = _majority([n.get("requested") is True for n in notes], need)
    if not found:                                   # a split: no message unless asked again
        requested = False
        asks.append(NOTIFY_CONFIRM_QUESTION)
        stats["asked"] += 1
    if not requested:                               # no message: one shape, whoever answered
        out["notify"] = {"requested": False, "recipients": []}
        return
    donor = notes[rep] if notes[rep].get("requested") is True else \
        min((n for n in notes if n.get("requested") is True), key=_digest)
    emails = [str(e).strip().lower() for n in notes for e in n.get("recipients") or []]
    kept = [e for e in dict.fromkeys(emails) if sum(
        e in {str(x).strip().lower() for x in n.get("recipients") or []} for n in notes) >= need]
    stats["dropped"] += len(set(emails)) - len(kept)
    out["notify"] = {**donor, "requested": requested, "recipients": kept}


__all__ = ["CONSENSUS_FACTS_TOTAL", "CURRENT_SAMPLE", "DEFAULT_SAMPLES", "MAX_SAMPLES",
           "TENANT_KEY", "VOTES_KEY", "consensus", "sample_concurrently", "samples_for"]
