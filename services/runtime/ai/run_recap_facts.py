"""The fact pack of a KB chat run recap (spec ``kb-chat-run-recap`` R-1, R-2, R-3).

Harness component: **Context**. The pack is the ONLY thing the recap model sees, built by
code from the run's own rows (``runs`` + ``run_steps`` + the pinned definition), so what the
model may say is bounded before it is called. PURE: no I/O, no clock, no model.

* :func:`group_of` — which runs get a recap: ``success`` (succeeded / partially_failed, not a
  refused approval) or ``failure`` (failed / degraded). Cancelled, rejected and runs still
  going get none (B, OQ-1: their code-owned copy is already the whole story).
* :func:`allowed_actions` — the closed set of next actions for this run (R-3). The sentence
  for each is code-owned copy (``kb_persona.RECAP_ACTION_COPY``); the model only picks one.
* :func:`build` — the pack: deterministic (same rows ⇒ same bytes), capped
  (:data:`MAX_FACT_BYTES`), secret-looking keys masked, URLs / IPv4 in errors scrubbed.
* :func:`output_values` — every value under ``steps[*].outputs``: the only place a URL or an
  identifier-shaped code in a recap may come from (``run_recap.verify``).

Generic: no workflow, system or use-case name appears here.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Iterable, Mapping

SUCCESS_STATUSES = frozenset({"succeeded", "partially_failed"})
FAILURE_STATUSES = frozenset({"failed", "degraded"})
#: Every action a recap may carry, in display order (``none`` = no action line).
ACTIONS = ("none", "open_run", "retry_later", "contact_owner", "recheck")

#: Caps (R-2). Bytes are UTF-8 of ``json.dumps(pack, ensure_ascii=False)`` — the prompt form.
MAX_FACT_BYTES = 6144
MAX_LEAVES_PER_STEP = 20
MAX_STRING_CHARS = 200
MAX_ERROR_CHARS = 500
MAX_ARRAY_SAMPLE = 3
#: Error length kept once the pack is over budget and outputs are already gone.
_TIGHT_ERROR_CHARS = 200

#: An output key whose value is never shown (to the model or anyone): the value becomes
#: :data:`MASKED`. Matched anywhere in the key, case-insensitive.
_SECRET_KEY = re.compile(r"token|secret|password|passwd|cookie|authorization|api_key",
                         re.IGNORECASE)
MASKED = "[ẩn]"
LINK = "[link]"
ADDRESS = "[địa chỉ]"
#: A URL (scheme://… or www.…); shared with ``run_recap.verify`` so both sides cut alike.
URL_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9+.-]*://\S+|\bwww\.\S+")
_IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
#: A cluster / intranet host name (``db.agentos-infra.svc.cluster.local:5432``) ⇒ ADDRESS.
_INTERNAL_HOST = re.compile(
    r"\b(?:[a-z0-9-]+\.)+(?:svc|local|internal|lan|corp|intra)(?:\.[a-z0-9-]+)*\b(?::\d{2,5})?",
    re.IGNORECASE)
#: A credential written into a string: ``Bearer <x>`` and ``<secret-ish key>=<x>`` ⇒ MASKED.
_BEARER = re.compile(r"\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE)
_SECRET_PAIR = re.compile(
    r"([\w-]*(?:token|secret|password|passwd|cookie|authorization|api[_-]?key)[\w-]*)"
    r"(\s*[:=]\s*)[\"']?[^\s\"',;&]+", re.IGNORECASE)
#: Step rows that did not fail: their outputs are facts (R-2 "bước thành công").
_FAILED_STEP = "failed"


def group_of(run: Mapping[str, Any]) -> str | None:
    """``"success"`` | ``"failure"`` | ``None`` (cancelled, rejected, not ended)."""
    status = str(run.get("status") or "")
    if status in SUCCESS_STATUSES and str(run.get("outcome") or "") != "rejected":
        return "success"
    if status in FAILURE_STATUSES:
        return "failure"
    return None


def allowed_actions(group: str, *, recheck: bool) -> tuple[str, ...]:
    """The closed action set of a run in ``group`` (R-3). ``recheck`` =
    ``chat_run_followup.recheck_offered`` for the run."""
    out: tuple[str, ...] = ("none", "open_run")
    if group == "failure":
        out += ("retry_later", "contact_owner")
    if recheck:
        out += ("recheck",)
    return out


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit]


def _mask_secrets(text: str) -> str:
    """Credentials written inside a string (``Bearer …``, ``token=…``) ⇒ :data:`MASKED`."""
    return _SECRET_PAIR.sub(lambda m: f"{m.group(1)}{m.group(2)}{MASKED}",
                            _BEARER.sub(lambda m: f"{m.group(1)} {MASKED}", text))


def scrub_error(text: Any, limit: int = MAX_ERROR_CHARS) -> str | None:
    """An error as the pack carries it: ``TYPE: `` prefix kept, credentials ⇒ ``[ẩn]``, every
    URL ⇒ ``[link]``, every IPv4 / cluster host ⇒ ``[địa chỉ]``, whitespace collapsed, cut to
    ``limit``. Empty ⇒ ``None``. An error is the tool's own words: nothing internal in it may
    reach the model or, through it, the chat."""
    raw = " ".join(str(text or "").split())
    if not raw:
        return None
    scrubbed = _mask_secrets(URL_RE.sub(LINK, raw))
    return _cut(_IPV4.sub(ADDRESS, _INTERNAL_HOST.sub(ADDRESS, scrubbed)), limit)


def _scalar(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    return _cut(_mask_secrets(str(value)), MAX_STRING_CHARS)


def _leaves(value: Any, path: str, out: dict[str, Any]) -> None:
    """Scalar leaves of ``value`` into ``out`` under dotted paths (module docstring)."""
    if len(out) >= MAX_LEAVES_PER_STEP:
        return
    if isinstance(value, Mapping):
        for key, item in sorted(value.items(), key=lambda kv: str(kv[0])):
            name = str(key)
            if name.startswith("_"):
                continue
            child = f"{path}.{name}" if path else name
            if _SECRET_KEY.search(name):
                if len(out) < MAX_LEAVES_PER_STEP:
                    out[child] = MASKED
                continue
            _leaves(item, child, out)
            if len(out) >= MAX_LEAVES_PER_STEP:
                return
        return
    if isinstance(value, (list, tuple)):
        out[f"{path}[]"] = len(value)
        for index, item in enumerate(value[:MAX_ARRAY_SAMPLE]):
            _leaves(item, f"{path}[{index}]", out)
            if len(out) >= MAX_LEAVES_PER_STEP:
                return
        return
    out[path or "value"] = _scalar(value)


def step_outputs(outputs: Any) -> dict[str, Any]:
    """The capped leaf map of one step's ``outputs_json``."""
    out: dict[str, Any] = {}
    if outputs not in (None, "", [], {}):
        _leaves(outputs, "", out)
    return out


def _labels(definition: Mapping[str, Any] | None) -> dict[str, str]:
    steps = definition.get("steps") if isinstance(definition, Mapping) else None
    out: dict[str, str] = {}
    for step in steps or ():
        if isinstance(step, Mapping) and step.get("id"):
            sid = str(step["id"])
            out[sid] = str(step.get("title") or step.get("name") or sid)
    return out


def _size(pack: Mapping[str, Any]) -> int:
    return len(json.dumps(pack, ensure_ascii=False).encode("utf-8"))


def _fit(pack: dict[str, Any]) -> dict[str, Any]:
    """Over :data:`MAX_FACT_BYTES`: drop outputs from the LAST step backwards, then cut
    every error to 200 chars, then (only if still over) drop steps from the end, so the cap
    always holds. ``truncated`` says the model saw part of the run."""
    if _size(pack) <= MAX_FACT_BYTES:
        return pack
    pack["truncated"] = True
    for step in reversed(pack["steps"]):
        if step["outputs"]:
            step["outputs"] = {}
            if _size(pack) <= MAX_FACT_BYTES:
                return pack
    if pack["run_error"]:
        pack["run_error"] = _cut(pack["run_error"], _TIGHT_ERROR_CHARS)
    for step in pack["steps"]:
        if step["error"]:
            step["error"] = _cut(step["error"], _TIGHT_ERROR_CHARS)
    while _size(pack) > MAX_FACT_BYTES and pack["steps"]:
        pack["steps"].pop()
    return pack


def build(run: Mapping[str, Any], steps: Iterable[Mapping[str, Any]],
          definition: Mapping[str, Any] | None, *, workflow_name: str,
          recheck: bool) -> dict[str, Any] | None:
    """The fact pack of ``run`` (module docstring), or ``None`` when it gets no recap."""
    group = group_of(run)
    if group is None:
        return None
    labels = _labels(definition)
    rows = []
    for row in steps or ():
        step_id = str(row.get("step_id") or "")
        status = str(row.get("status") or "")
        outputs = row.get("outputs_json") if row.get("outputs_json") is not None \
            else row.get("outputs")
        rows.append({"step": _cut(labels.get(step_id, step_id), MAX_STRING_CHARS),
                     "status": status,
                     "outputs": {} if status == _FAILED_STEP else step_outputs(outputs),
                     "error": scrub_error(row.get("error"))})
    pack = {"workflow": _cut(str(workflow_name or ""), MAX_STRING_CHARS),
            "outcome": group, "run_status": str(run.get("status") or ""),
            "run_error": scrub_error(run.get("error")), "steps": rows,
            "allowed_actions": list(allowed_actions(group, recheck=recheck)),
            "truncated": False}
    return _fit(pack)


def output_values(facts: Mapping[str, Any]) -> set[str]:
    """``str()`` of every value under ``steps[*].outputs``."""
    return {str(value) for step in facts.get("steps") or () if isinstance(step, Mapping)
            for value in (step.get("outputs") or {}).values()}


__all__ = [
    "ACTIONS", "ADDRESS", "FAILURE_STATUSES", "LINK", "MASKED", "MAX_ARRAY_SAMPLE",
    "MAX_ERROR_CHARS", "MAX_FACT_BYTES", "MAX_LEAVES_PER_STEP", "MAX_STRING_CHARS",
    "SUCCESS_STATUSES", "URL_RE", "allowed_actions", "build", "group_of", "output_values",
    "scrub_error", "step_outputs",
]
