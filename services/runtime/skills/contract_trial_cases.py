"""Contract cases — the deterministic trial of a library definition that calls no MCP tool.

Factory Stage 1 (spec R-20: "test hợp đồng" before ``mark_tested``). Harness: **Validation**
(a definition is run on a synthetic case through the SAME binder and interpreter a workflow
uses; any mismatch is :class:`~.contract_trial.ContractTrialError`, fail-loud).

ONE trial for every interpreter-run or compile-only definition (no per-definition code,
rules §3.2). The case is DATA, shipped beside the library pack in
``workforce_seed/packs/trials/<pack_id>.json``::

    {"cases": [{"skill_id": "...", "version": "1.0.0",
                "params":   {<usage parameter>: <value>},        # bound by bind_usage
                "inputs":   {<declared input>: rows | text | object},
                "expect":   {<declared output>: rows | value},    # subset match
                "simulated": ["<op id>"],                        # LLM ops that ran on the mock
                "compile":  {"type": "handoff", "inputs": {...}}, # compile-only ops
                "templates": {"<run input>": {"sheet": "...", "header": [...]}
                              | {"docx": ["paragraph with {{marker}}", ...]}},
                "objects":  {"minio://<bucket>/<key>": {"text": "..."} | {"base64": "..."}},
                "fetch_data": {"<fetch op id>": rows},                # a source snapshot
                "refuse":   [{"params": {...}, "match": "<validator path>"}],
                "clock":    {"at": "<ISO with offset>", "tz": "<IANA zone>"}}]}  # frozen run clock

* ``params`` are bound exactly like a usage (``skill_library.apply_params`` + the ONE
  skill-spec validator); every ``refuse`` entry must be refused there (malformed usage
  values fail at bind, never at run);
* the interpreter runs with ``trial=True``: an ``llm_generate`` / ``extract`` op NEVER calls
  a model (it returns its fail-closed mock and records itself in ``_llm_simulated``) — the
  case pins the prompt/field wiring and the grounding validation, not model quality;
* ``templates`` (S2a) builds a synthetic workbook (one sheet, one header row) per run input
  a report ``template`` deliverable fills — the run's ``template_files`` seam, no real file;
  ``{"docx": [paragraph, …]}`` builds a minimal Word form instead (hr-16, ``template_docx_fill``);
* ``objects`` (S2b) are the synthetic files behind the object-store refs a ``read_ref`` op
  reads (``extra["ref_objects"]``, trial only — a trial never opens the object store);
* ``fetch_data`` (#1851) is the snapshot a ``fetch`` op returns (``extra["fetch_data"]``,
  what the run's resolvers thread in — a trial never reaches the source); rows may be ``[]``
  (a capability whose "nothing found" is the answer);
* a ``report`` output is compared through its public projection (``public_dict``: format,
  columns, row_count, deliverables) plus ``rows`` (its frame);
* an op the interpreter never runs (``workflow_call``) is compiled through its ONE build
  seam (``activities.handoff_compile.compile_handoff_step``) and compared with ``compile``.

Synthetic, PII-free data only (rules §9).
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from .versioning import gate_signature

#: Where the cases live: one file per library pack (not ``*.json`` of ``packs/``, so the
#: loader and the template generator never read it as a pack).
CASES_DIR = Path(__file__).resolve().parents[1] / "workforce_seed" / "packs" / "trials"
#: Ops no interpreter runs: their trial is the compiled step.
COMPILED_OPS = frozenset({"workflow_call"})
_CASE_KEYS = frozenset({"skill_id", "version", "params", "inputs", "expect", "simulated",
                        "compile", "refuse", "templates", "objects", "clock",
                        "fetch_data"})


def _error(where: str, message: str) -> Exception:
    from .contract_trial import ContractTrialError

    return ContractTrialError(f"{where}: {message}")


@lru_cache(maxsize=1)
def _index() -> dict[tuple[str, str], dict]:
    out: dict[tuple[str, str], dict] = {}
    for path in sorted(CASES_DIR.glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        for case in doc.get("cases") or []:
            key = (str(case.get("skill_id")), str(case.get("version")))
            unknown = set(case) - _CASE_KEYS
            if unknown or key in out:
                raise _error(f"{path.name} {key[0]}@{key[1]}",
                             f"unknown keys {sorted(unknown)}" if unknown else "listed twice")
            out[key] = case
    return out


def case_for(entry: dict) -> dict | None:
    """The contract case of ``entry`` (``skill_id`` + ``version``), or ``None``."""
    return _index().get((str(entry.get("skill_id")), str(entry.get("version"))))


def _normal(value: Any) -> Any:
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "isoformat") and not isinstance(value, str):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _normal(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normal(v) for v in value]
    return value


def _matches(want: Any, got: Any) -> bool:
    """``want`` ⊆ ``got``: dict keys recursively, lists element-wise (same length)."""
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and _matches(v, got[k])
                                             for k, v in want.items())
    if isinstance(want, list):
        return (isinstance(got, list) and len(want) == len(got)
                and all(_matches(w, g) for w, g in zip(want, got, strict=True)))
    return want == got


def _frame_inputs(inputs: dict) -> dict:
    import pandas as pd

    return {name: pd.DataFrame(v) if isinstance(v, list) and all(isinstance(r, dict) for r in v)
            else v for name, v in (inputs or {}).items()}


def _as_data(value: Any) -> Any:
    import pandas as pd

    if isinstance(value, pd.DataFrame):
        return _normal(value.to_dict("records"))
    if hasattr(value, "public_dict"):  # a report artifact: its ONE public projection
        public = dict(value.public_dict())
        frame = public.pop("frame", None)
        public["rows"] = _as_data(frame) if frame is not None else []
        return _normal(public)
    return _normal(value)


def _docx_form(paragraphs: list) -> bytes:
    """A minimal Word form: one body paragraph per text (``{{marker}}`` cells inside)."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f'<w:p><w:r><w:t xml:space="preserve">{escape(str(t))}</w:t></w:r></w:p>'
                   for t in paragraphs)
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()

def _workbooks(templates: dict) -> dict[str, bytes]:
    """Synthetic template files: ``{run input: {sheet, header}}`` → xlsx bytes,
    ``{run input: {docx: [paragraph…]}}`` → a minimal .docx."""
    import io

    from openpyxl import Workbook

    out = {}
    for name, spec in (templates or {}).items():
        if "docx" in spec:
            out[str(name)] = _docx_form(spec["docx"])
            continue
        book = Workbook()
        sheet = book.active
        sheet.title = str(spec["sheet"])
        sheet.append([str(h) for h in spec["header"]])
        buffer = io.BytesIO()
        book.save(buffer)
        out[str(name)] = buffer.getvalue()
    return out

def _objects(objects: dict) -> dict[str, bytes]:
    """Synthetic object-store files of a case: ``{ref: {text} | {base64}}`` → bytes."""
    import base64

    return {str(ref): (base64.b64decode(spec["base64"]) if "base64" in spec
                       else str(spec["text"]).encode("utf-8"))
            for ref, spec in (objects or {}).items()}


def _run(spec: dict, case: dict, where: str) -> None:
    import asyncio

    import pandas as pd

    from services.api.config_run_limits import pinned_test_ticket_env

    from ..specs.interpreter import Interpreter

    extra: dict[str, Any] = {"run_id": "trial", "step_id": "trial", "trial": True,
                             "_llm_simulated": [],
                             "template_files": _workbooks(case.get("templates") or {}),
                             "ref_objects": _objects(case.get("objects") or {}),
                             "fetch_data": {str(k): pd.DataFrame(v) for k, v
                                            in (case.get("fetch_data") or {}).items()}}
    if case.get("clock"):  # the frozen run clock a real run stamps (trial_runner shape)
        from ..run_param_check import PARAM_CLOCK_KEY

        extra["run_inputs"] = {PARAM_CLOCK_KEY: dict(case["clock"])}
    # A contract case is the declared-params contract (prod semantics): freeze the
    # "test ticket environment" signal like the clock, so the result is the same on every
    # cluster (#1995 — comment_staleness read test_stale_hours where prefixes were set).
    with pinned_test_ticket_env(False):
        result = asyncio.run(Interpreter().run_skill_spec(
            spec, _frame_inputs(case.get("inputs") or {}), extra=extra))
    for name, want in (case.get("expect") or {}).items():
        if name not in result.outputs:
            raise _error(where, f"no output {name!r} (got {sorted(result.outputs)})")
        got = _as_data(result.outputs[name])
        if not _matches(want, got):
            raise _error(where, f"output {name!r} = {got!r}, expected {want!r}")
    simulated = sorted(extra.get("_llm_simulated") or [])
    if simulated != sorted(case.get("simulated") or []):
        raise _error(where, f"simulated LLM ops {simulated} ≠ {sorted(case.get('simulated') or [])}"
                     " (a trial must never call a model)")


def _compile(spec: dict, case: dict, where: str) -> None:
    from ..activities.handoff_compile import compile_handoff_step

    step = compile_handoff_step({"id": "trial", "type": "ai_generated",
                                 "config": {"skill_spec": spec}})
    want = case.get("compile") or {}
    if not want or not _matches(want, step):
        raise _error(where, f"compiled step {step!r} does not match {want!r}")


def case_trial(entry: dict, case: dict) -> str:
    """Trial ``entry`` on its contract ``case``; return the gate signature it unlocks."""
    from ..workforce_seed.skill_library import LibraryError
    from .contract_trial import bind_usage

    where = f"{entry['skill_id']}@{entry['version']}"
    for bad in case.get("refuse") or []:
        try:
            bind_usage(entry, bad.get("params") or {})
        except LibraryError as exc:
            if str(bad.get("match") or "") not in str(exc):
                raise _error(where, f"refused for another reason: {exc}") from exc
        else:
            raise _error(where, f"malformed usage {bad.get('params')!r} was accepted")
    spec = bind_usage(entry, case.get("params") or {})
    kinds = {str(op.get("kind")) for op in spec.get("operations") or []}
    if kinds & COMPILED_OPS:
        _compile(spec, case, where)
    else:
        _run(spec, case, where)
    signature = gate_signature(entry["spec"])
    if not signature:
        raise _error(where, "no op-chain to sign")
    return str(signature)


__all__ = ["CASES_DIR", "COMPILED_OPS", "case_for", "case_trial"]
