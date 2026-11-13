"""Which uploaded FILE is which data source — ONE deterministic binder (AD-5).

Spec: ``docs/specs/v3-teach-byot.html`` (AD-5) · gap found by ``docs/_handoff/v3-e2e-ui-done.md``
§5 OQ-1.

The gap. A taught job starts with the user dropping sample files, so the Portal stores
them under ITS slot ids (``upload_1``, ``upload_2`` — the team does not exist yet, so
there is no source name to key them by). The team is composed later from the analysis,
where each ``data_source`` is a BUSINESS label ("Sao kê ngân hàng") and the composer
derives the upload input name from it (``slugify(name) + "_upload"``). Two vocabularies
that can only coincide by luck — so every consumer that needs "the sample of THIS
source" (trial fixtures, real-run upload refs, per-skill column truth) missed, and the
user got ``MISSING_SAMPLE_FOR_SOURCE`` on a file they had just uploaded.

Why this module instead of a per-consumer rescue: it is a **Context** gap (rules §0
component 1 — ground the step in real data), so it is fixed once at the generic tier
and reused. Three consumers call :func:`bind_upload_inputs`:

* ``services/api/_teams_trial_fixtures`` — Mode-A trial row samples,
* ``services/runtime/ai/trial_fetch_inputs`` — Mode-B / real-run upload refs,
* ``services/api/teams_draft_read_helpers`` — the per-skill column set (so a skill
  reading file A is judged against A's header, never the union of every file).

Rules (evidence only, NEVER position). Each rule binds a pair only when the evidence is
UNIQUE on both sides; anything ambiguous is left unbound for the caller to surface:

1. **slot id stated outright** — the input/source name IS a slot id.
2. **source-named slot** — slot ``intake:<source>`` whose ``slugify(source)_upload``
   equals the input name (the structured-intake convention, unchanged).
3. **filename quoted** — exactly one slot whose filename (or its stem) appears in the
   source's own words (name/description), and that slot matches no other input.
3b. **filename ↔ source name overlap, by a margin** — the user names files after the
   thing they contain, so "Sao kê ngân hàng" ↔ ``…-sao-ke.csv`` shares two words while
   the ledger file shares one. Both sides are real user data; a tie binds nothing.
4. **forced residual** — exactly one unbound input and exactly one unbound slot: there
   is nothing to confuse it with, so the pairing is not a guess.

Deliberately NOT a rule: "take them in order". With ≥2 sources that silently feeds
source #2 the columns of source #1 (TD-0053) and the error surfaces far away as a bogus
"column absent". An unbound input stays unbound — the trial then names the source and
asks for its file (fail-loud / degrade-to-resolvable, rules §0 invariant 4).

Pure + deterministic, no I/O: same ``(specs, samples)`` always yields the same binding,
which is why nothing here needs to be persisted (a durable copy would also go stale the
moment the user renames a source).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from ._intake_build_parts import slugify

#: Session keys holding the persisted sample inventory, in precedence order.
_SAMPLE_KEYS = ("intake_spec", "sample_columns")


@dataclass(frozen=True)
class UploadedSample:
    """One uploaded sample file, as the session persisted it.

    ``slot_id`` is the durable identity (the key of ``sample_columns`` AND of
    ``upload_bindings``, so the object-store ref for a real run resolves through the
    same id). ``columns`` is THIS file's header — never a union across files.
    """

    slot_id: str
    filename: str
    columns: tuple[str, ...]


def _norm(text: Any) -> str:
    """Accent-folded, lower-cased, alphanumeric-only form for evidence comparison."""
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _slot_source_name(slot_id: str) -> str:
    """The source name a ``intake:<source>`` slot was keyed by (else the slot id)."""
    return slot_id[len("intake:"):] if slot_id.startswith("intake:") else slot_id


def read_uploaded_samples(sess: dict[str, Any] | None) -> list[UploadedSample]:
    """The session's uploaded samples, in stable slot order.

    Reads the SAME two places the trial fixtures read (``intake_spec.sample_columns``
    then the legacy top-level ``sample_columns``) and the new ``files[]`` shape as well
    as the legacy one-file-per-slot shape. A slot with no readable header is skipped —
    it cannot ground anything. ``upload_bindings`` fills in a filename when the slot
    itself carries none (the Portal records the name there). Never raises.
    """
    if not isinstance(sess, dict):
        return []
    raw: Any = None
    spec = sess.get("intake_spec")
    if isinstance(spec, dict):
        raw = spec.get("sample_columns")
    if not isinstance(raw, dict) or not raw:
        raw = sess.get("sample_columns")
    if not isinstance(raw, dict):
        return []
    bindings = sess.get("upload_bindings") if isinstance(sess.get("upload_bindings"), dict) else {}

    out: list[UploadedSample] = []
    for slot_id, slot in raw.items():
        if not isinstance(slot, dict):
            continue
        entries = slot.get("files")
        entries = entries if isinstance(entries, list) else [slot]
        columns: list[str] = []
        filename = ""
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if not filename and entry.get("filename"):
                filename = str(entry["filename"])
            for col in entry.get("columns") or []:
                text = str(col)
                if text and text not in columns:
                    columns.append(text)
        if not filename:
            filename = str(slot.get("filename") or "")
        if not filename:
            bound = bindings.get(slot_id)
            if isinstance(bound, dict):
                filename = str(bound.get("filename") or "")
        if not columns:
            continue
        out.append(UploadedSample(str(slot_id), filename, tuple(columns)))
    return out


def samples_from_upload_bindings(
    bindings: dict[str, Any] | None,
) -> list[UploadedSample]:
    """Uploaded samples as seen from ``upload_bindings`` — slot id + filename, NO header.

    The object-store side of the same inventory: ``upload_bindings`` is keyed by the SAME
    slot id as ``sample_columns`` and carries the filename, which is all the binder's
    identity rules need (``columns`` stays empty — nobody asks a binding for a header).
    Lets a consumer that only has the bindings (the Mode-B trial resolver) reuse ONE
    binder instead of inventing a second matching rule."""
    out: list[UploadedSample] = []
    for slot_id, binding in (bindings or {}).items():
        if not isinstance(binding, dict):
            continue
        out.append(UploadedSample(
            str(slot_id), str(binding.get("filename") or ""), (),
        ))
    return out


def upload_inputs(skill_specs: list[dict[str, Any]] | None) -> list[tuple[dict, dict]]:
    """``(spec, input_decl)`` for every ``source="upload"`` input of a ``form_upload``
    skill — the sources that need a file. Order follows ``skill_specs``."""
    pairs: list[tuple[dict, dict]] = []
    for spec in skill_specs or []:
        if not isinstance(spec, dict) or spec.get("skill_type") != "form_upload":
            continue
        for decl in spec.get("inputs") or []:
            if isinstance(decl, dict) and decl.get("source") == "upload" and decl.get("name"):
                pairs.append((spec, decl))
    return pairs


def _evidence_text(spec: dict, decl: dict) -> str:
    """The source's OWN words — what a filename must appear in to count as evidence."""
    return " ".join([
        str(decl.get("description") or ""), str(decl.get("name") or ""),
        str(spec.get("mission") or ""), str(spec.get("name") or ""),
    ])


def _filename_forms(sample: UploadedSample) -> tuple[str, ...]:
    """Normalised filename + stem (``…/sao-ke.csv`` → ``saoke``) for evidence matching."""
    name = sample.filename
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return tuple({f for f in (_norm(name), _norm(stem)) if len(f) >= 4})


#: Word fragments that carry no identity: file-format noise and "file/data" filler.
#: Dropped before token overlap so they cannot create a false match. No test-suite
#: vocabulary (``e2e``/``ui``/``test``/``demo``, TD-0504): a user's "UI report" or
#: "demo store" file is real evidence, and production code must not know its tests.
_NOISE_TOKENS = frozenset({
    "csv", "xls", "xlsx", "xlsm", "pdf", "txt", "json", "zip", "file", "files", "tep",
    "data", "du", "lieu", "bang", "upload", "uploads", "sample", "mau", "copy", "final",
    "tmp",
})


def _tokens(text: Any) -> set[str]:
    """Accent-folded word tokens of ``text``, minus format/filler noise.

    Both sides of the comparison are REAL user data — the filename the user uploaded and
    the name the source carries — so an overlap is evidence, not a guess."""
    folded = unicodedata.normalize("NFD", str(text or ""))
    folded = "".join(c for c in folded if unicodedata.category(c) != "Mn").lower()
    return {
        tok for tok in re.split(r"[^a-z0-9]+", folded)
        if len(tok) >= 2 and tok not in _NOISE_TOKENS and not tok.isdigit()
    }


def best_overlap(subject: Any, names: list[str]) -> str | None:
    """The name in ``names`` sharing ≥ 2 tokens with ``subject`` and strictly more than
    any other — the binder's evidence rule (also how the composer resolves an op's
    ``applies_to``); a tie or a weak overlap names nothing."""
    want = _tokens(subject)
    scored = sorted(((len(want & _tokens(n)), n) for n in names if n), reverse=True)
    if scored and scored[0][0] >= 2 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][1]
    return None


def _overlap_candidates(
    pairs: list[tuple[dict, dict]], by_slot: dict[str, UploadedSample],
    bound: dict[str, UploadedSample], claimed: set[str],
) -> dict[str, set[str]]:
    """Candidate slots per unbound input, by filename↔source-name token overlap.

    A candidate is offered ONLY when it wins by a margin: at least two shared tokens and
    strictly more than any other file. "Sao kê ngân hàng" ↔ ``…-sao-ke.csv`` shares
    {sao, ke} while the ledger file shares only {ke}, so the pairing is decided by the
    user's own words on both sides — never by upload order. A tie offers nothing, and
    :func:`_accept_unique` then drops it."""
    candidates: dict[str, set[str]] = {}
    for spec, decl in pairs:
        input_name = str(decl["name"])
        if input_name in bound:
            continue
        subject = _tokens(f"{spec.get('name') or ''} {decl.get('name') or ''}")
        scored = sorted(
            ((len(subject & _tokens(sample.filename)), sample.slot_id)
             for sample in by_slot.values() if sample.slot_id not in claimed),
            reverse=True,
        )
        if len(scored) >= 1 and scored[0][0] >= 2 and (
                len(scored) == 1 or scored[0][0] > scored[1][0]):
            candidates[input_name] = {scored[0][1]}
    return candidates


def _accept_unique(
    candidates: dict[str, set[str]], bound: dict[str, UploadedSample],
    by_slot: dict[str, UploadedSample], claimed: set[str],
) -> None:
    """Accept only MUTUALLY unique candidate pairs (one input ↔ one slot).

    ``candidates`` maps input name → candidate slot ids. A slot wanted by two inputs,
    or an input wanting two slots, is evidence that does not identify anything — it is
    dropped, not broken by a coin flip."""
    slot_demand: dict[str, int] = {}
    for slots in candidates.values():
        for slot_id in slots:
            slot_demand[slot_id] = slot_demand.get(slot_id, 0) + 1
    for input_name, slots in candidates.items():
        if len(slots) != 1:
            continue
        slot_id = next(iter(slots))
        if slot_demand.get(slot_id) != 1 or slot_id in claimed:
            continue
        bound[input_name] = by_slot[slot_id]
        claimed.add(slot_id)


def bind_upload_inputs(
    skill_specs: list[dict[str, Any]] | None, samples: list[UploadedSample] | None,
) -> dict[str, UploadedSample]:
    """``{upload input name: the sample file it reads}`` — the deterministic link.

    Only unambiguous pairs appear; an input with no evidence is simply absent (callers
    must surface that, never substitute another source's file). See the module docstring
    for the rule order.
    """
    pairs = upload_inputs(skill_specs)
    by_slot = {s.slot_id: s for s in samples or []}
    if not pairs or not by_slot:
        return {}

    bound: dict[str, UploadedSample] = {}
    claimed: set[str] = set()

    # Rule 1 + 2 — an identity match needs no uniqueness arbitration.
    for spec, decl in pairs:
        input_name = str(decl["name"])
        for slot_id, sample in by_slot.items():
            if slot_id in claimed:
                continue
            canonical = f"{slugify(_slot_source_name(slot_id), fallback='')}_upload"
            if input_name in (slot_id, canonical) or _norm(spec.get("name")) == _norm(slot_id):
                bound[input_name] = sample
                claimed.add(slot_id)
                break

    # Rule 3 — the source's own words name exactly one of the uploaded files.
    candidates: dict[str, set[str]] = {}
    for spec, decl in pairs:
        input_name = str(decl["name"])
        if input_name in bound:
            continue
        text = _norm(_evidence_text(spec, decl))
        hits = {
            sample.slot_id for sample in by_slot.values()
            if sample.slot_id not in claimed
            and any(form in text for form in _filename_forms(sample))
        }
        if hits:
            candidates[input_name] = hits
    _accept_unique(candidates, bound, by_slot, claimed)

    # Rule 3b — the FILENAME and the SOURCE NAME share words, by a margin.
    _accept_unique(
        _overlap_candidates(pairs, by_slot, bound, claimed), bound, by_slot, claimed,
    )

    # Rule 4 — one input left, one file left: nothing to confuse it with.
    remaining_inputs = [str(d["name"]) for _s, d in pairs if str(d["name"]) not in bound]
    remaining_slots = [s for s in by_slot.values() if s.slot_id not in claimed]
    if len(remaining_inputs) == 1 and len(remaining_slots) == 1:
        bound[remaining_inputs[0]] = remaining_slots[0]

    return bound


def columns_by_skill(
    skill_specs: list[dict[str, Any]] | None, samples: list[UploadedSample] | None,
) -> dict[str, list[str]]:
    """``{skill_id: that source's OWN header}`` for every bound upload skill.

    Feeds ``intake_column_provenance.skill_input_columns`` so a skill's column set is
    the header of the file it actually reads. The union of all headers (the previous
    input) made a column of file B look available to the skill reading file A, which is
    exactly the kind of silently-wrong answer §0 forbids.
    """
    bound = bind_upload_inputs(skill_specs, samples)
    if not bound:
        return {}
    out: dict[str, list[str]] = {}
    for spec, decl in upload_inputs(skill_specs):
        sample = bound.get(str(decl["name"]))
        skill_id = str(spec.get("skill_id") or "")
        if sample is None or not skill_id:
            continue
        merged = out.setdefault(skill_id, [])
        for col in sample.columns:
            if col not in merged:
                merged.append(col)
    return out



def source_columns_by_input(skill_specs: list[dict[str, Any]] | None,
                            sess: dict[str, Any] | None) -> dict[str, list[str]]:
    """``{declared upload input name: THAT file's real header}`` — the ROOT frames the
    per-step column gate walks from (TD-0568 / spec v3-stage3-unblock câu 11). Same
    evidence-only binding as every other consumer; an unbound input is simply absent, so
    the gate falls back to the permissive union for that branch (fail-open)."""
    bound = bind_upload_inputs(skill_specs or [], read_uploaded_samples(sess))
    return {name: list(sample.columns) for name, sample in bound.items()}

__all__ = [
    "source_columns_by_input",
    "UploadedSample",
    "best_overlap",
    "bind_upload_inputs",
    "columns_by_skill",
    "read_uploaded_samples",
    "upload_inputs",
]
