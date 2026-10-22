"""A pasted sample header is evidence of COLUMNS, not a data source (spec
``teach-recorded-workflow-e2e`` R-2 / D-2; final measurement regression group S).

Harness mapping (rules §0): **Context** (the header the person pasted grounds the columns
of a source they declared — a download, a tool, an upload — it is not one more source to
fetch and merge) + **Validation** (the decision reads only structure: how each source is
acquired, and where the file name was written; the person can say otherwise — a question
is attached, degrade-to-resolvable).

The rule, on a grounded analysis whose person wrote header lines
(``grounding.headers = [{file, columns, instructed}]``, ``_analysis_grounding``):

* a source ACQUIRES its data when it is read on the person's machine, through a tool, an
  API, or from an address (``access_method`` device_recording / mcp / api / portal, a
  ``tool``, a ``target_url`` / ``url``); an upload or a source with no method does not;
* an input source that acquires nothing and that DECLARES a written header file — its
  ``filename`` / ``name`` is that label, or any of its fields writes that file name
  (``file_tokens``: the model may name the sample only in the description — final
  measurement 3, group S1) — that the person never named on an INSTRUCTION line
  (``instructed`` false — only the pasted header line carries it) is that header's
  sample, not a source — when the
  sources that DO acquire data are enough for the process: at least one, and at least two
  when the analysis combines sources (a ``merge`` / ``reconcile`` op — a process that
  compares two files keeps its second file);
* the sample is removed; with exactly ONE acquiring source, that source takes the sample's
  columns (when it declares none) and its names as aliases (``sample_names`` — a rule's
  ``applies_to`` naming the sample still finds its stream); one question per sample tells
  the person, who can say it is a separate upload.

Pure + deterministic. Nothing here names a business process.
"""
from __future__ import annotations

from typing import Any

from ._op_grounding import fold
from ._text_provenance import file_tokens

#: ``access_method`` values that read data themselves (not a file the person hands in).
_ACQUIRING = frozenset({"device_recording", "mcp", "api", "portal", "web_ui", "browser",
                        "browser_recording", "database"})


def acquires(ds: dict[str, Any]) -> bool:
    """True when the source reads its data itself (module docstring)."""
    method = str(ds.get("access_method") or "").strip().lower()
    return method in _ACQUIRING or bool(ds.get("tool") or ds.get("target_url") or ds.get("url"))


def _declared_files(ds: dict[str, Any]) -> set[str]:
    """The file names the source DECLARES — written in any of its text fields (name, file
    name, description…), read by the one file-token parser (``_text_provenance``)."""
    return {t for v in ds.values() if isinstance(v, str) for t in file_tokens(v)}


def _names_file(ds: dict[str, Any], file: str) -> bool:
    """True when the source declares ``file``: its ``filename`` / ``name`` IS that label, or
    any of its fields writes that file name (a label with an extension — a file token; a
    bare label is matched on the name fields only, never as a word of a description)."""
    want = fold(file)
    if not want:
        return False
    own = [fold(ds.get("filename")), fold(ds.get("name"))]
    if any(o == want or f" {want} " in f" {o} " for o in own if o):
        return True
    token = file_tokens(file)
    return bool(token) and token[0] == file.strip().casefold() \
        and token[0] in _declared_files(ds)


def fold_sample_sources(analysis: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """``(analysis without sample-only sources, one question per folded sample)``."""
    grounding = analysis.get("grounding") if isinstance(analysis.get("grounding"), dict) else {}
    files = [h for h in grounding.get("headers") or []
             if isinstance(h, dict) and h.get("file") and not h.get("instructed")]
    sources = list(analysis.get("data_sources") or [])
    inputs = [i for i, ds in enumerate(sources)
              if isinstance(ds, dict) and ds.get("role") != "output"]
    acquiring = [i for i in inputs if acquires(sources[i])]
    fan_in = any(isinstance(op, dict) and str(op.get("kind") or "").strip().lower()
                 in ("merge", "reconcile") for op in analysis.get("detailed_operations") or [])
    if not files or len(acquiring) < (2 if fan_in else 1):
        return analysis, []
    samples = {i: h for i in inputs if i not in acquiring
               for h in files if _names_file(sources[i], str(h["file"]))}
    if not samples:
        return analysis, []
    questions: list[dict[str, Any]] = []
    target = acquiring[0] if len(acquiring) == 1 else None
    for i, header in samples.items():
        name = str(sources[i].get("name") or header["file"])
        if target is not None:
            owner = dict(sources[target])
            owner["sample_names"] = list(dict.fromkeys(
                [*(owner.get("sample_names") or []), name, str(header["file"])]))
            if not owner.get("columns"):
                owner["columns"] = [str(c) for c in header.get("columns") or []]
            sources[target] = owner
        of = f" của nguồn “{sources[target].get('name')}”" if target is not None else ""
        questions.append({
            # A note, not a question: the team IS built (the file read as the source's
            # sample); like ``write_target_cards`` it says how it was read (REV3-7).
            "op_index": None, "kind": "sample_source", "reason": "sample_not_source",
            "blocking": False, "rule": name[:300],
            "question": (f"File “{name[:80]}” em hiểu là file mẫu{of} (để biết các cột), "
                         "không phải một nguồn riêng. Nếu anh chị tải file này lên mỗi lần "
                         "chạy như một nguồn khác, anh chị nói giúp em.")[:300]})
    kept = [ds for i, ds in enumerate(sources) if i not in samples]
    return {**analysis, "data_sources": kept}, questions


__all__ = ["acquires", "fold_sample_sources"]
