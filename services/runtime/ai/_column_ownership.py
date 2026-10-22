"""Where each analysis rule runs, decided by DATA FLOW (spec ``teach-recorded-workflow-e2e``
R-2 / R-9, D-2): the columns a rule names, against the columns each input stream owns.

Harness mapping (rules §0): **Context** (a rule is grounded in the real headers of the
streams — the files the person uploaded, the headers they wrote, the columns a source
declares — not in the model's free-text ``applies_to``) + **Validation** (a rule that
cannot be placed from that evidence degrades to a question back to the person, R-9 —
never a silent placement on the joined data).

The decision, per single-input rule (``transform`` / ``aggregate`` / ``detect``) when the
team has ≥ 2 input streams:

1. **Columns.** The columns the rule names (structured ``params_sketch`` names, and known
   column names written in its words) are looked up in the ownership map:

   * all owned by exactly ONE stream ⇒ that stream, BEFORE the first multi-input op;
   * spread over several streams (no single stream has them all), or created after the
     fan-in ⇒ after it (the rule needs the combined data);
   * several streams own them all ⇒ a tie the model's ``applies_to`` may break among
     those streams, else a question;
   * a column no stream has (every stream's header known) ⇒ a question.

2. **No column evidence** (nothing named, or no header known): the ``applies_to`` hint
   resolved by evidence (an exact alias, else ≥ 2 shared words with ONE stream's
   aliases — :func:`sample_source_binding.best_overlap`) names the stream; a rule the
   analysis sketched after a real fan-in works on the combined data; anything else is a
   question (nothing says which stream it reads).

A stream's ALIASES are every name the analysis may use for it: the source name, the names
of the per-item sources folded into its map (``_device_map.fold_iterate_groups``), its
recording group, the map's item key / label / item labels. A ``merge`` whose parts all
resolve to ONE stream is that map's collector (not a fan-in) and is dropped — the map
already concatenates its items; a ``merge`` beside a ``reconcile`` combines nothing either
(the reconcile is the fan-in; the chain drops the merge). A rule the analysis repeated once per folded item is one
rule on the map.

Pure + deterministic, no I/O. Nothing here names a business process.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable

from .sample_source_binding import UploadedSample, best_overlap

#: Single-input kinds placed on a stream or after the fan-in.
PREP_KINDS: frozenset[str] = frozenset({"transform", "aggregate", "detect"})
#: Kinds that combine several inputs.
FAN_IN_KINDS: frozenset[str] = frozenset({"merge", "reconcile"})
#: ``params_sketch`` keys whose values NAME existing columns (the rule reads them).
_READ_KEYS = frozenset({
    "column", "columns", "group_by", "key", "keys", "old_name", "source_column", "by",
    "sort_by", "field", "dedupe_key", "partition_by"})
#: ``params_sketch`` keys whose values NAME columns the rule creates.
_CREATE_KEYS = frozenset({"new_name", "as", "output_column", "target_column"})
#: A column name found only in the rule's WORDS counts when it cannot be an ordinary word:
#: two words or more, or one long word.
_TEXT_MIN_WORDS, _TEXT_MIN_CHARS = 2, 6


def norm(text: Any) -> str:
    """Accent-folded, lower-cased, single-spaced alphanumeric words (column identity)."""
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").replace("đ", "d").replace("Đ", "d")
    return " ".join(re.findall(r"[a-z0-9]+", s.lower()))


@dataclass
class Stream:
    """One input stream of the team: a source (or a map over a source) and its columns."""

    name: str
    aliases: list[str] = field(default_factory=list)
    members: list[str] = field(default_factory=list)   # folded per-item source names
    columns: set[str] = field(default_factory=set)     # normalised column names
    complete: bool = False                              # columns are a real header
    header: list[str] = field(default_factory=list)     # that header, as spelled


@dataclass
class Placement:
    """Where every sketched op of the analysis goes."""

    on_stream: dict[str, list[tuple[int, dict]]] = field(default_factory=dict)
    main_ops: list[Any] = field(default_factory=list)   # the analysis ops for the main chain
    questions: list[dict[str, Any]] = field(default_factory=list)


def stream_aliases(ds: dict[str, Any]) -> list[str]:
    """Every name the analysis may use for this source / map (see module docstring)."""
    out = [str(ds.get("name") or "")]
    out += [str(n) for n in ds.get("folded_names") or []]
    out.append(str(ds.get("recording_group") or ""))
    it = ds.get("iterate") if isinstance(ds.get("iterate"), dict) else {}
    out += [str(it.get("key") or ""), str(it.get("label") or "")]
    for item in it.get("values") or []:
        if isinstance(item, dict):
            out.append(str(item.get("label") or ""))
    return [a for a in dict.fromkeys(a.strip() for a in out) if a]


def resolve(subject: Any, streams: list[Stream]) -> str | None:
    """The stream ``subject`` names: an exact alias, else the ONE stream whose aliases share
    ≥ 2 words with it by a margin (the binder's evidence rule). ``None`` when nothing or
    several streams are named."""
    want = norm(subject)
    if not want:
        return None
    exact = {s.name for s in streams if any(norm(a) == want for a in s.aliases)}
    if len(exact) == 1:
        return next(iter(exact))
    joined = {" ".join(s.aliases): s.name for s in streams}
    hit = best_overlap(subject, list(joined))
    return joined.get(hit) if hit else None


def _member_hint(subject: Any, stream: Stream) -> str | None:
    """The folded per-item source ``subject`` names exactly, if any."""
    want = norm(subject)
    return next((m for m in stream.members if norm(m) == want), None)


def bind_headers(streams: list[Stream], samples: Iterable[UploadedSample],
                 bound: dict[str, UploadedSample]) -> None:
    """Fill each stream's column set (in place). ``bound`` — the samples the ONE upload
    binder (``sample_source_binding.bind_upload_inputs``) already paired, by stream name.
    Every other sample is paired by its file name with the ONE stream whose aliases it
    names (:func:`resolve`); several files naming one map stream are its per-item
    downloads (one header). A real header makes a stream's set ``complete``."""
    claimed = {sample.slot_id for sample in bound.values()}
    pairs = [(next((s for s in streams if s.name == name), None), sample)
             for name, sample in bound.items()]
    for sample in samples:
        if sample.slot_id in claimed or not sample.columns:
            continue
        target = resolve(sample.filename.rsplit(".", 1)[0], streams)
        pairs.append((next((s for s in streams if s.name == target), None), sample))
    for stream, sample in pairs:
        if stream is None:
            continue
        stream.columns |= {norm(c) for c in sample.columns if norm(c)}
        stream.header += [c for c in sample.columns if c not in stream.header]
        stream.complete = True


def declared_columns(streams: list[Stream], sources: list[dict[str, Any]],
                     ops: list[Any]) -> None:
    """Columns the analysis itself declares for a stream (in place): a source's
    ``columns`` (a header written by the person — complete), and the ``fields`` /
    ``columns`` a ``fetch`` op that names the stream reads (partial evidence)."""
    by_name = {s.name: s for s in streams}
    for ds in sources:
        cols = ds.get("columns")
        stream = by_name.get(str(ds.get("name") or ""))
        if stream is not None and isinstance(cols, list) and cols:
            stream.columns |= {norm(c) for c in cols if isinstance(c, str) and norm(c)}
            stream.complete = True
    for op in ops:
        if not isinstance(op, dict) or _kind(op) not in ("fetch", "extract"):
            continue
        stream = by_name.get(resolve(op.get("applies_to"), streams) or "")
        sketch = op.get("params_sketch") if isinstance(op.get("params_sketch"), dict) else {}
        names = [f.get("name") if isinstance(f, dict) else f
                 for f in (sketch.get("fields") or []) + (sketch.get("columns") or [])]
        if stream is not None:
            stream.columns |= {norm(n) for n in names if isinstance(n, str) and norm(n)}


def _kind(op: Any) -> str:
    return str(op.get("kind") or "").strip().lower() if isinstance(op, dict) else ""


def _walk(value: Any, keys: frozenset[str], out: list[str]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if str(k).lower() in keys:
                out += [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str)]
            else:
                _walk(v, keys, out)
    elif isinstance(value, list):
        for v in value:
            _walk(v, keys, out)


def named_columns(op: dict[str, Any], vocabulary: set[str]) -> tuple[set[str], set[str]]:
    """``(columns the op reads, columns it creates)`` — normalised. Read = the names under
    a column key of ``params_sketch`` / the ``rule`` evidence object, plus every known column (``vocabulary``) written in
    the op's words that cannot be an ordinary word (multi-word or long)."""
    reads: list[str] = []
    creates: list[str] = []
    for evidence in (op.get("params_sketch"), op.get("rule")):   # rule = structured evidence
        _walk(evidence, _READ_KEYS, reads)
        _walk(evidence, _CREATE_KEYS, creates)
    read = {norm(c) for c in reads if norm(c)}
    text = f" {norm(op.get('description'))} {norm(json.dumps(op.get('params_sketch'), ensure_ascii=False))} "
    for col in vocabulary:
        if (len(col.split()) >= _TEXT_MIN_WORDS or len(col) >= _TEXT_MIN_CHARS) \
                and f" {col} " in text:
            read.add(col)
    return read, {norm(c) for c in creates if norm(c)}


def _collector_of(op: dict[str, Any], streams: list[Stream]) -> str | None:
    """The stream a ``merge`` only concatenates (its parts all name ONE stream)."""
    sketch = op.get("params_sketch") if isinstance(op.get("params_sketch"), dict) else {}
    parts = sketch.get("expected_parts")
    parts = parts if isinstance(parts, list) else []
    named = {resolve(p, streams) for p in parts if isinstance(p, str)}
    return next(iter(named)) if len(named) == 1 and None not in named else None


def _question(idx: int, op: dict[str, Any], reason: str, candidates: list[str]) -> dict[str, Any]:
    rule = " ".join(str(op.get("description") or "").split())[:300]
    where = " hay ".join(f"'{c}'" for c in candidates) if candidates else ""
    ask = (f"Quy tắc '{rule or _kind(op)}' áp dụng cho dữ liệu nào"
           + (f": {where}, hay sau khi ghép các nguồn?" if where else "?"))
    return {"op_index": idx, "kind": _kind(op), "question": ask[:300], "rule": rule,
            "reason": reason, "candidates": candidates}


def _owners(col: str, streams: list[Stream]) -> set[str]:
    return {s.name for s in streams if col in s.columns}


def _by_columns(reads: set[str], streams: list[Stream], created: set[str]
                ) -> tuple[str, set[str]] | None:
    """``(verdict, candidate streams)`` from column evidence, ``None`` when there is none.
    verdict: ``stream`` (one owner) · ``main`` (needs the combined data) · ``tie`` ·
    ``unknown`` (a column no stream has, every header known)."""
    if not reads:
        return None
    if reads & created:
        return "main", set()
    owners = {c: _owners(c, streams) for c in reads}
    if not any(owners.values()):
        if streams and all(s.complete for s in streams):
            return "unknown", set()
        return None                     # nothing known about these names — no evidence
    incomplete = {s.name for s in streams if not s.complete}
    for c, own in owners.items():
        if not own:
            if not incomplete:
                return "unknown", set()
            owners[c] = set(incomplete)  # only a stream whose header is unknown may have it
    common = set.intersection(*owners.values())
    if len(common) == 1:
        return "stream", common
    if not common:
        return "main", set()
    return "tie", common


def place_ops(analysis: dict[str, Any], streams: list[Stream]) -> Placement:
    """Place every ``detailed_operations`` entry (see module docstring). With fewer than two
    streams every op stays on the main chain (one stream IS the main chain)."""
    ops = list(analysis.get("detailed_operations") or [])
    out = Placement()
    if len(streams) < 2:
        out.main_ops = ops
        return out
    vocabulary = set().union(*(s.columns for s in streams))
    created_after: set[str] = set()                  # columns that exist only after a fan-in
    seen: dict[tuple[str, str, str], str] = {}       # (stream, kind, sketch) → member
    after_fan_in = False
    # A reconcile IS the fan-in: the chain drops every merge beside it
    # (``work_chain._normalize_analysis_kinds``), so such a merge combines nothing.
    reconciles = any(_kind(op) == "reconcile" for op in ops)
    for idx, op in enumerate(ops):
        kind = _kind(op)
        if kind in FAN_IN_KINDS:
            if kind == "merge" and _collector_of(op, streams):
                continue                             # the map's own collector
            after_fan_in = after_fan_in or kind == "reconcile" or not reconciles
            out.main_ops.append(op)
            continue
        if kind not in PREP_KINDS:
            out.main_ops.append(op)
            continue
        reads, creates = named_columns(op, vocabulary)
        verdict = _by_columns(reads, streams, created_after)
        hint = resolve(op.get("applies_to"), streams)
        target: str | None = None
        if verdict is None:
            if hint:
                target = hint
            elif not after_fan_in:
                out.questions.append(_question(idx, op, "no_evidence", [s.name for s in streams]))
                continue
        elif verdict[0] == "stream":
            target = next(iter(verdict[1]))
        elif verdict[0] == "tie":
            if hint in verdict[1]:
                target = hint
            else:
                out.questions.append(_question(idx, op, "ambiguous", sorted(verdict[1])))
                continue
        elif verdict[0] == "unknown":
            out.questions.append(_question(idx, op, "unknown_columns", []))
            continue
        if target is None:
            out.main_ops.append(op)
            created_after |= creates
            vocabulary |= creates
            continue
        stream = next(s for s in streams if s.name == target)
        member = _member_hint(op.get("applies_to"), stream)
        sig = (target, kind, json.dumps(op.get("params_sketch"), sort_keys=True, ensure_ascii=False))
        if member and sig in seen and seen[sig] != member:
            continue                                 # the same rule, once per folded item
        if member:
            seen.setdefault(sig, member)
        stream.columns |= creates
        vocabulary |= creates
        out.on_stream.setdefault(target, []).append((idx, op))
    return out


__all__ = ["FAN_IN_KINDS", "PREP_KINDS", "Placement", "Stream", "bind_headers",
           "declared_columns", "named_columns", "norm", "place_ops", "resolve",
           "stream_aliases"]
