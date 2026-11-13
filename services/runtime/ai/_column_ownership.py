"""Where each analysis rule runs, decided by DATA FLOW (spec ``teach-recorded-workflow-e2e``
R-2 / R-9, D-2): the columns a rule names, against the columns each input stream owns.

Harness mapping (rules §0): **Context** (a rule is grounded in the real headers of the
streams — the files the person uploaded, the headers they wrote, the columns a source
declares — not in the model's free-text ``applies_to``) + **Validation** (a rule that
cannot be placed from that evidence degrades to a question back to the person, R-9 —
never a silent placement on the joined data).

The decision, per single-input rule (``transform`` / ``aggregate`` / ``detect``) when the
team has ≥ 2 input streams:

0. **Key rules.** A ``transform`` whose every rule item is a ``normalize`` naming only
   columns of the KEY a later ``reconcile`` compares, AND whose values are all names of
   the executor's key normalizers (``operations._key_normalize.KEY_NORMALIZERS``), is that
   reconcile's key normalisation: folded into the reconcile — its normalizers are written
   into the reconcile's ``params_sketch.key_normalize`` (the composer applies them at run
   time, BOTH sides) and its wording joins the reconcile's. A key normalisation the
   executor cannot run as stated is NOT folded (review CMP-2) and not made a step that does
   something else: it is ASKED (``key_rule_unmapped``), naming what the comparison already
   normalises — never kept as wording the person reads as applied.

1. **Columns.** The columns the rule names are looked up in the ownership map. STRUCTURED
   evidence first: the names under a column key of ``params_sketch`` / ``rule``, and every
   structured value / expression operand that IS a known column (exact — a derive's
   ``A + B - C``, a column compared with another). Known column names written in the rule's
   WORDS count only when the structure names no column:

   * all owned by exactly ONE stream ⇒ that stream, BEFORE the first multi-input op;
   * spread over several streams (no single stream has them all), or created after the
     fan-in ⇒ after it (the rule needs the combined data);
   * several streams own them all ⇒ a tie the model's ``applies_to`` may break among
     those streams, else a question;
   * a stream whose header is UNKNOWN may hold any column: when ``applies_to`` names such a
     stream it wins over a known owner (an unknown header is no evidence of absence);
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

from services.runtime.operations._key_normalize import KEY_NORMALIZERS

from ._op_grounding import CREATE_KEYS, rule_evidence
from .sample_source_binding import UploadedSample, best_overlap

#: Single-input kinds placed on a stream or after the fan-in.
PREP_KINDS: frozenset[str] = frozenset({"transform", "aggregate", "detect"})
#: Kinds that combine several inputs.
FAN_IN_KINDS: frozenset[str] = frozenset({"merge", "reconcile"})
#: ``params_sketch`` keys whose values NAME existing columns (the rule reads them).
_READ_KEYS = frozenset({
    "column", "columns", "group_by", "key", "keys", "old_name", "source_column", "by",
    "sort_by", "field", "dedupe_key", "partition_by"})
#: ``params_sketch`` keys whose values NAME columns the rule creates (one list, shared
#: with the op gate's compose-time re-check).
_CREATE_KEYS = CREATE_KEYS
#: ``params_sketch`` / ``rule`` keys whose values are OPERANDS (a literal, another column,
#: an expression): an operand that is exactly a known column is a column the rule reads.
_OPERAND_KEYS = frozenset({"values", "value", "expression", "formula"})
#: ``reconcile`` sketch keys naming the key it compares (a composite is ``A + B``).
_KEY_KEYS = frozenset({"key", "keys", "on", "join_key", "match_key"})
#: Operator / separator characters between the operands of a structured expression.
_OPERAND_SPLIT_RE = re.compile(r"[+\-*/×÷=<>()^,;&|%]")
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
    # reconcile op index → the key-normalisation rules folded into it (step 0)
    key_rules: dict[int, list[tuple[int, dict]]] = field(default_factory=dict)


def stream_aliases(ds: dict[str, Any]) -> list[str]:
    """Every name the analysis may use for this source / map (see module docstring)."""
    out = [str(ds.get("name") or "")]
    out += [str(n) for n in ds.get("folded_names") or []]
    out += [str(n) for n in ds.get("sample_names") or []]   # ``_sample_sources``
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


def _pieces(strings: Iterable[str]) -> set[str]:
    """Every normalised string and every operand of it (split at operator characters)."""
    return {n for s in strings for n in map(norm, [s, *_OPERAND_SPLIT_RE.split(s)]) if n}


def named_columns(op: dict[str, Any], vocabulary: set[str]) -> tuple[set[str], set[str]]:
    """``(columns the op reads, columns it creates)`` — normalised. STRUCTURED evidence wins:
    the names under a column key of ``params_sketch`` / the ``rule`` object, plus every
    operand of a structured value / expression that is exactly a known column
    (``vocabulary`` — no word-length floor inside a structure). Only when the structure names
    no column are known columns written in the op's WORDS read (multi-word or long ones)."""
    reads: list[str] = []
    creates: list[str] = []
    operands: list[str] = []
    for evidence in (op.get("params_sketch"), op.get("rule")):   # rule = structured evidence
        _walk(evidence, _READ_KEYS, reads)
        _walk(evidence, _CREATE_KEYS, creates)
        _walk(evidence, _OPERAND_KEYS, operands)
    read = {norm(c) for c in reads if norm(c)} | (_pieces(reads + operands) & vocabulary)
    if not read:
        text = f" {norm(op.get('description'))} {norm(json.dumps(op.get('params_sketch'), ensure_ascii=False))} "
        read = {col for col in vocabulary
                if (len(col.split()) >= _TEXT_MIN_WORDS or len(col) >= _TEXT_MIN_CHARS)
                and f" {col} " in text}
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


def _reconcile_keys(ops: list[Any]) -> dict[int, set[str]]:
    """``{reconcile op index: the key columns it compares}`` (normalised; a composite key
    ``A + B`` is its parts) — from the reconcile's sketched key only."""
    out: dict[int, set[str]] = {}
    for idx, op in enumerate(ops):
        if _kind(op) == "reconcile":
            names: list[str] = []
            _walk(op.get("params_sketch"), _KEY_KEYS, names)
            if names:
                out[idx] = _pieces(names)
    return out


def _key_rule_of(idx: int, op: dict[str, Any], keys: dict[int, set[str]]) -> int | None:
    """The reconcile a key-normalisation rule belongs to (module docstring step 0): a
    ``transform`` whose every rule item is a ``normalize`` naming only columns of the key of
    the first reconcile after it that compares them. ``None`` = not a key rule."""
    evidence = rule_evidence(op) if _kind(op) == "transform" else []
    if not evidence or any(ev["type"] != "normalize" or not ev["columns"] for ev in evidence):
        return None
    cols = {norm(c) for ev in evidence for c in ev["columns"]} - {""}
    return next((j for j in sorted(keys) if j > idx and cols and cols <= keys[j]), None)


#: Display words of the key normalizers (the question names what the comparison does).
_KN_LABELS = {"trim": "bỏ khoảng trắng hai đầu", "strip": "bỏ khoảng trắng hai đầu",
              "upper": "viết hoa", "lower": "viết thường",
              "strip_leading_zeros": "bỏ số 0 ở đầu", "lstrip_zeros": "bỏ số 0 ở đầu",
              "digits_only": "chỉ giữ chữ số", "strip_apostrophe": "bỏ dấu nháy đầu",
              "alnum": "chỉ giữ chữ và số"}


def _executable(op: dict[str, Any]) -> bool:
    """A key rule the executor runs as stated: every value is a key normalizer name."""
    return all(ev["values"] and set(key_normalizers(ev)) == set(map(_kn, ev["values"]))
               for ev in rule_evidence(op))


def _key_question(idx: int, op: dict[str, Any]) -> dict[str, Any]:
    """R-9: a key normalisation the executor cannot run as stated is asked — naming what
    the comparison already does (``_synth_params`` reconcile defaults), never a step that
    does something else and never wording the person reads as applied (CMP-2)."""
    from ._synth_params import _RECONCILE_KEY_NORMALIZE   # the comparison's own defaults

    rule = " ".join(str(op.get("description") or "").split())[:300]
    done = ", ".join(_KN_LABELS.get(n, n) for n in _RECONCILE_KEY_NORMALIZE)
    return {"op_index": idx, "kind": _kind(op), "rule": rule, "reason": "key_rule_unmapped",
            "candidates": [], "question": (
                f"Quy tắc “{rule or 'chuẩn hoá khoá'}”: khi so khớp em đã tự {done} — anh chị "
                "cần chuẩn hoá khoá thêm gì khác không?")[:300]}


def _kn(value: Any) -> str:
    return str(value or "").strip().lower()


def key_normalizers(evidence: dict[str, Any]) -> list[str]:
    """The executor's key normalizers a ``normalize`` evidence item names (its values that
    ARE ``KEY_NORMALIZERS`` names), in order."""
    return [_kn(v) for v in evidence.get("values") or [] if _kn(v) in KEY_NORMALIZERS]


def _with_key_rules(op: dict[str, Any], rules: list[tuple[int, dict]]) -> dict[str, Any]:
    """The reconcile op carrying the key rules folded into it: their normalizers join its
    ``params_sketch.key_normalize`` (applied to BOTH sides at run time — the composer
    reads it, ``team_compose``) and their wording joins its description, each once."""
    names = list(dict.fromkeys(n for _, r in rules for ev in rule_evidence(r)
                               for n in key_normalizers(ev)))
    sketch = dict(op.get("params_sketch")) if isinstance(op.get("params_sketch"), dict) else {}
    sketch["key_normalize"] = list(dict.fromkeys(
        [_kn(v) for v in sketch.get("key_normalize") or [] if _kn(v) in KEY_NORMALIZERS]
        + names))
    said = list(dict.fromkeys(" ".join(str(r.get("description") or "").split())
                              for _, r in rules))
    said = [s for s in said if s]
    desc = " ".join(str(op.get("description") or "").split())
    out = {**op, "params_sketch": sketch}
    if said:
        out["description"] = f"{desc} (Chuẩn hoá khoá khi so: {'; '.join(said)})".strip()
    return out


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
    keys = _reconcile_keys(ops)
    unknown_header = {s.name for s in streams if not s.complete}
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
        owner = _key_rule_of(idx, op, keys)
        if owner is not None and _executable(op):
            out.key_rules.setdefault(owner, []).append((idx, op))
            continue
        if owner is not None:                        # the executor cannot run it as stated
            out.questions.append(_key_question(idx, op))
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
            target = hint if hint in unknown_header else next(iter(verdict[1]))
        elif verdict[0] == "tie":
            if hint in verdict[1] | unknown_header:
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
    if out.key_rules:
        folded = {id(ops[j]): rules for j, rules in out.key_rules.items()}
        out.main_ops = [_with_key_rules(op, folded[id(op)]) if id(op) in folded else op
                        for op in out.main_ops]
    return out


__all__ = ["FAN_IN_KINDS", "PREP_KINDS", "Placement", "Stream", "bind_headers",
           "declared_columns", "key_normalizers", "named_columns", "norm", "place_ops",
           "resolve", "stream_aliases"]
