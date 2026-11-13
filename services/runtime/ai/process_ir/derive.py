"""Deterministic IR completions the harness owns (spec teach-compose-v2 R-5, R-6, D-5, D-7;
handoff teach-compose-v2-f15 D-F15-1…3).

Harness mapping (rules §0): **Context** — ground the IR in the session's own data records
instead of asking the model to restate them. Three facts the person already gave the
platform as DATA, never as instruction text:

* **which uploaded sample feeds which source** (:func:`bind_samples`) — the session's upload
  inventory is data provenance, not evidence (R-13 governs evidence spans, which stay
  instruction-only). Order: the model's ``sample_file`` when it names an UPLOADED file no
  other source claims; then the ONE evidence-only binder of the platform
  (``sample_source_binding.bind_upload_inputs``, AD-5: slot id stated, the file named in the
  source's own words, filename↔name overlap by a margin, forced residual) — never position.
  Still ambiguous (unbound sources AND unclaimed files) ⇒ a typed ``sample_unbound`` question
  on each unbound source naming the files.
* **an unsourced step input** — an input that names no source and no earlier step, paired
  with an unclaimed upload by the same evidence-only binder (the file named in the readers'
  words, id ↔ file name overlap by a margin, one left ↔ one left): the upload becomes that
  input's ``upload`` source (its evidence = its readers' located spans); anything else
  stays for the validator's typed reference question.
* **the stream a consumer reads** (:func:`rewire_streams`, k9b K3) — an output / step
  consumes the LAST step of its stream: one reading ``X`` while exactly one step downstream
  of ``X`` (and not downstream of the consumer) is a dead end (nothing reads it) reads that
  step instead (audit ``input_rewired``); a step only when it leads to an output (two
  parallel dead ends are never chained). Run on model readings only (propose, a corrected
  element) — never at compile time, so a wiring the teacher confirmed stands; several dead
  ends are asked (``validate``: ``unused_step_output``).
* **the iterate parameter of a map** — ``map_over`` (key + the values the person named) is
  the structural fact; the parameter it iterates is by definition ``mode: iterate``. A
  missing one is added, a mis-moded one re-moded (audit ``adjusted``); an unusable key asks.

Pure + deterministic (same IR + samples ⇒ same result), no LLM, no I/O. Called by
``assemble.prepare_ir`` (persisted with the IR), by ``compose.compose_from_ir`` on every
compose (covers clarify patches) and — binding only — by ``extract`` after the source call so
the step / rule prompts see that file's header.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any, Collection, Mapping, Sequence

from .._intake_build_parts import slugify
from ..sample_source_binding import UploadedSample, bind_upload_inputs
from .enums import PendingReason
from .validate import ADJUSTED, IrIssue, dead_end_steps, downstream, question

#: ``ProcessIrMapSpec.over_param`` / ``RecordingParam.key`` form (contract pattern).
_PARAM_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")


@dataclass(frozen=True)
class Derived:
    ir: dict[str, Any]
    issues: list[IrIssue]


def _inventory(samples: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    """Uploaded files with a header, by file name (the binding vocabulary)."""
    return {str(s["file"]): s for s in samples
            if isinstance(s, Mapping) and s.get("file") and s.get("columns")}


def _own_words(src: Mapping[str, Any]) -> str:
    return " ".join(str(e.get("quote") or "") for e in src.get("evidence") or []
                    if isinstance(e, Mapping))


def bind_samples(sources: Sequence[Mapping[str, Any]], samples: Sequence[Mapping[str, Any]]
                 ) -> dict[str, tuple[str, str]]:
    """``{source id: (uploaded file, how)}`` with ``how`` ∈ ``model`` | ``binder``; only
    unambiguous pairs (a source without evidence is simply absent)."""
    files = _inventory(samples)
    srcs = [s for s in sources if isinstance(s, Mapping) and isinstance(s.get("id"), str)]
    claims: dict[str, list[str]] = {}
    for src in srcs:
        if str(src.get("sample_file") or "") in files:
            claims.setdefault(str(src["sample_file"]), []).append(src["id"])
    out = {sids[0]: (f, "model") for f, sids in claims.items() if len(sids) == 1}
    claimed = {f for f, _ in out.values()}
    rest = [s for s in srcs if s["id"] not in out]
    free = [UploadedSample(f, f, tuple(str(c) for c in s.get("columns") or []))
            for f, s in files.items() if f not in claimed]
    specs = [{"skill_type": "form_upload", "skill_id": s["id"], "name": str(s.get("name") or ""),
              "mission": _own_words(s),
              "inputs": [{"name": s["id"], "source": "upload", "description": ""}]}
             for s in rest]
    for sid, sample in bind_upload_inputs(specs, free).items():
        out[sid] = (sample.slot_id, "binder")
    return out


def split_per_input(steps: Sequence[Mapping[str, Any]], kinds: frozenset[str],
                    labels: Mapping[str, str]) -> list[dict[str, Any]]:
    """Steps of a ONE-table kind (``kinds``: the Rule IR kinds — one rule over one stream;
    the validator's arity is exactly 1) that read N > 1 inputs become N steps, one per input,
    in input order, each with the step's evidence (``"Làm sạch hai bên"`` = clean each side);
    every later step reading the original reads all of them instead (G-S1). Extraction time,
    before the rule calls, so each side gets its own Rule IR over its own columns. Pure."""
    out: list[dict[str, Any]] = []
    taken = {str(s.get("id")) for s in steps}
    renamed: dict[str, list[str]] = {}
    for raw in steps:
        step = copy.deepcopy(dict(raw))
        step["inputs"] = [i for ref in step.get("inputs") or []
                          for i in renamed.get(ref, [ref])]
        inputs = step["inputs"]
        if step.get("kind") not in kinds or len(inputs) < 2:
            out.append(step)
            continue
        ids = []
        for ref in inputs:
            sid, n = f"{step['id']}_{slugify(str(ref), fallback='part')}", 2
            base = sid
            while sid in taken:
                sid, n = f"{base}_{n}", n + 1
            taken.add(sid)
            ids.append(sid)
            name = str(step.get("name") or step["id"])
            out.append({**copy.deepcopy(step), "id": sid, "inputs": [ref],
                        "name": f"{name} — {labels.get(ref, ref)}"})
        renamed[str(step["id"])] = ids
    return out


def _bind(ir: dict[str, Any], files: Mapping[str, Mapping[str, Any]],
          samples: Sequence[Mapping[str, Any]], issues: list[IrIssue]) -> set[str]:
    """Write the binding on the sources; return the uploads no source reads."""
    bound = bind_samples(ir["sources"], samples)
    for src in ir["sources"]:
        got = bound.get(src.get("id"))
        if got is None:
            continue
        file, how = got
        cols = [str(c) for c in files[file].get("columns") or []]
        if src.get("sample_file") != file or src.get("columns") != cols:
            src["sample_file"], src["columns"] = file, cols
            issues.append(IrIssue("sample_bound", src["id"], None, ADJUSTED,
                                  {"file": file, "by": how}))
    return set(files) - {f for f, _ in bound.values()}


def _unresolved(ir: Mapping[str, Any]) -> list[tuple[dict[str, Any], str]]:
    """``(step, input)`` for every input that names no source and no EARLIER step (a
    self-reference included; a forward reference to a later step is an order error the
    validator names, not a missing source)."""
    later = {s.get("id") for s in ir.get("steps") or [] if isinstance(s, Mapping)}
    earlier = {s.get("id") for s in ir.get("sources") or [] if isinstance(s, Mapping)}
    out = []
    for step in ir.get("steps") or []:
        if not isinstance(step, dict):
            continue
        later.discard(step.get("id"))
        out += [(step, inp) for inp in step.get("inputs") or []
                if inp not in earlier and inp not in later]
        earlier.add(step.get("id"))
    return out


def _located(steps: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The located instruction spans of ``steps`` (R-1: a source is never compiled without
    one), de-duplicated in reading order."""
    out: list[dict[str, Any]] = []
    for step in steps:
        for e in step.get("evidence") or []:
            if isinstance(e, Mapping) and isinstance(e.get("start"), int) and dict(e) not in out:
                out.append(copy.deepcopy(dict(e)))
    return out


def _source_from_upload(ir: dict[str, Any], files: Mapping[str, Mapping[str, Any]],
                        unclaimed: set[str], issues: list[IrIssue]) -> set[str]:
    """Every unresolved step input the platform binder pairs with an unclaimed upload
    (``bind_upload_inputs``, AD-5 evidence only: the file named in the readers' own words,
    the input id ↔ file name overlap by a margin, the forced residual) becomes that upload's
    ``upload`` source, evidenced by the located spans of ALL its readers (AD-F15-5). k9 G2: a
    plan with ``sources: []`` and two uploads (``stp_don_dat_hang`` ↔ ``don_dat_hang.csv``)
    used to stay unsourced, and a first reader without a located span blocked the one-file
    case. Anything still unpaired stays for the validator's typed reference question."""
    refs = _unresolved(ir)
    targets = list(dict.fromkeys(inp for _, inp in refs))
    if not targets or not unclaimed:
        return unclaimed
    readers = {t: [step for step, inp in refs if inp == t] for t in targets}
    specs = [{"skill_type": "form_upload", "skill_id": t, "name": t,
              "mission": " ".join(_own_words(r) for r in readers[t]),
              "inputs": [{"name": t, "source": "upload", "description": ""}]} for t in targets]
    free = [UploadedSample(f, f, tuple(str(c) for c in files[f].get("columns") or []))
            for f in sorted(unclaimed)]
    bound = bind_upload_inputs(specs, free)
    taken = {el.get("id") for sec in ("sources", "steps", "outputs", "notifications",
                                       "approvals", "params") for el in ir.get(sec) or []
             if isinstance(el, Mapping)}
    left = set(unclaimed)
    for target in targets:
        sample, evidence = bound.get(target), _located(readers[target])
        if sample is None or not evidence:
            continue
        file = sample.slot_id
        base = "src_" + slugify(PurePath(file).stem, fallback="upload")
        sid, n = base, 2
        while sid in taken:
            sid, n = f"{base}_{n}", n + 1
        taken.add(sid)
        ir["sources"].append({"id": sid, "name": file, "acquire": "upload", "sample_file": file,
                              "columns": [str(c) for c in files[file].get("columns") or []],
                              "evidence": evidence})
        for step in readers[target]:
            step["inputs"] = [sid if i == target else i for i in step.get("inputs") or []]
        issues.append(IrIssue("source_from_upload", sid, None, ADJUSTED,
                              {"file": file, "step": str(readers[target][0].get("id")),
                               "replaced": str(target)}))
        left.discard(file)
    return left


def _ask_unbound(ir: Mapping[str, Any], files: Mapping[str, Mapping[str, Any]],
                 unclaimed: set[str], issues: list[IrIssue]) -> None:
    if not unclaimed:
        return
    names = sorted(unclaimed)
    for src in ir.get("sources") or []:
        if isinstance(src, Mapping) and str(src.get("sample_file") or "") not in files:
            issues.append(question("sample_unbound", str(src.get("id", "")),
                                   PendingReason.SAMPLE_UNBOUND, files=names))


def _complete_maps(ir: dict[str, Any], issues: list[IrIssue]) -> None:
    for src in ir.get("sources") or []:
        spec = src.get("map_over") if isinstance(src, dict) else None
        if not isinstance(spec, Mapping):
            continue
        key = spec.get("over_param")
        if not isinstance(key, str) or not _PARAM_KEY_RE.fullmatch(key):
            issues.append(question("map_param_missing", str(src.get("id", "")),
                                   PendingReason.SCHEMA_INVALID, param=str(key)))
            continue
        param = next((p for p in ir.get("params") or [] if isinstance(p, dict)
                      and isinstance(p.get("param"), dict) and p["param"].get("key") == key),
                     None)
        if param is None:
            evidence = [copy.deepcopy(dict(e)) for e in src.get("evidence") or []
                        if isinstance(e, Mapping)]
            taken = {p.get("id") for p in ir["params"] if isinstance(p, Mapping)}
            pid, n = f"prm_{key.lower()}", 2
            while pid in taken:
                pid, n = f"prm_{key.lower()}_{n}", n + 1
            ir["params"].append({"id": pid, "param": {
                "key": key, "label": key, "type": "text", "required": True,
                "mode": "iterate"}, "evidence": evidence})
            issues.append(IrIssue("map_param_derived", str(src["id"]), None, ADJUSTED,
                                  {"param": key}))
        elif param["param"].get("mode") != "iterate":
            was = str(param["param"].get("mode"))
            param["param"]["mode"] = "iterate"
            param["param"].pop("default", None)  # `iterate`: the value comes from the row
            issues.append(IrIssue("map_param_moded", str(param.get("id", "")), None, ADJUSTED,
                                  {"param": key, "was": was}))


def rewire_streams(ir: dict[str, Any], only: Collection[str] | None = None) -> list[IrIssue]:
    """Point each step input / output (of ``only``, else all) at the one dead-end step of the
    stream it reads (module docstring). Mutates ``ir`` (steps re-ordered when a step moved);
    returns the audit issues."""
    from .wiring_checks import order_steps  # lazy: wiring_checks → assemble → derive

    issues: list[IrIssue] = []
    outs = {str(o.get("id")) for o in ir.get("outputs") or [] if isinstance(o, Mapping)}
    for section, key in (("steps", "inputs"), ("outputs", "input")):
        for el in ir.get(section) or []:
            eid = el.get("id") if isinstance(el, dict) else None
            if eid is None or (only is not None and eid not in only) or (
                    section == "steps" and not downstream(ir, eid) & outs):
                continue
            mine = {eid, *dead_end_steps(ir, eid)}  # never read what it feeds itself
            reads = el.get(key) if section == "steps" else [el.get(key)]
            for i, read in enumerate(list(reads or [])):
                ends = [e for e in dead_end_steps(ir, read) if e not in mine] \
                    if isinstance(read, str) else []
                if len(ends) != 1:
                    continue
                if section == "steps":
                    el[key][i] = ends[0]
                else:
                    el[key] = ends[0]
                issues.append(IrIssue("input_rewired", str(eid), None, ADJUSTED,
                                      {"from": read, "to": ends[0]}))
    if any(i.element_id in {str(s.get("id")) for s in ir.get("steps") or []} for i in issues):
        ir["steps"] = order_steps(ir)["steps"]
    return issues


def derive_ir(ir: Mapping[str, Any], samples: Sequence[Mapping[str, Any]] = ()) -> Derived:
    """The IR completed from the session's data records (module docstring) + audit /
    question issues. Never mutates ``ir``."""
    out = copy.deepcopy(dict(ir))
    for section in ("sources", "steps", "params"):
        out[section] = [el for el in out.get(section) or []]
    issues: list[IrIssue] = []
    files = _inventory(samples)
    unclaimed = _bind(out, files, samples, issues)
    unclaimed = _source_from_upload(out, files, unclaimed, issues)
    _ask_unbound(out, files, unclaimed, issues)
    _complete_maps(out, issues)
    return Derived(out, issues)


__all__ = ["Derived", "bind_samples", "derive_ir", "rewire_streams", "split_per_input"]
