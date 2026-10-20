"""Device-recording source → a "work on the person's machine" fetch skill (spec
``tax-reconciliation-onboarding`` R-3).

Harness mapping (rules §0): **Context** (the analysis ``data_source`` is grounded into
the ONE device op shape the build understands) + **Validation** (the LLM's free-form
values are repaired deterministically before they reach a spec).

A data source the analysis tags ``access_method == "device_recording"`` is fetched by
replaying a Cowork recording in the person's OWN browser (open a web portal, log in,
download a file). The skill is the ordinary ``fetch`` skill type; its single op is the
stage-1b contract (``docs/_handoff/tax-reconciliation-onboarding-stage-1b-done.md``
§2.4)::

    {"kind": "fetch", "params": {"source": "recording",
      "access_method": "device_recording",
      "recording_id": "rec_pending_<skill_id>",       # until a recording is attached
      "dynamic_params": {"<name>": "<fixed value>"}}}  # this step's fixed params

The proposal card carries ``config_draft.step_key`` (= the skill id): the key Cowork
records against (``POST /devices/recordings {teach_session_id, step_key}``) and the
key ``_provisional_recording_binding.bind_teach_step_recordings`` binds by.

Several steps that replay the SAME recording with different fixed params (one portal,
one value per step) are separate data sources sharing a ``recording_group``; the
composer orders them so the fan-in pass merges the group (:func:`order_for_fan_in`).

Pure + deterministic, no I/O. Nothing here is specific to any business process.
"""
from __future__ import annotations

from typing import Any

from services.runtime.specs.fetch_sources import DEVICE_ACCESS_METHOD, pending_recording_id

from ._intake_personas import persona_name
from ._skill_factory import NO_CODE_GEN

#: ``source_descriptor`` kind for a device-recording source.
DEVICE_SOURCE_KIND = "device"

_MAX_PARAM_KEY = 64
_MAX_PARAM_VALUE = 512


def fixed_params_of(raw: Any) -> dict[str, str]:
    """The ``{name: value}`` string map a device op's ``dynamic_params`` must be.

    Repair, never guess: string keys (trimmed, ≤ 64 chars) with scalar values become
    strings; booleans, nested values, empty keys/values are DROPPED (a value that is not
    a plain fixed value cannot be typed into a web form). A non-dict yields ``{}``."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or isinstance(value, bool):
            continue
        name = key.strip()
        if not name or len(name) > _MAX_PARAM_KEY:
            continue
        if isinstance(value, (int, float)):
            text = str(value)
        elif isinstance(value, str):
            text = value.strip()
        else:
            continue
        if text and len(text) <= _MAX_PARAM_VALUE:
            out[name] = text
    return out


def is_device_source(ds: Any) -> bool:
    """True for an analysis ``data_source`` read by a replay on the person's machine."""
    return (isinstance(ds, dict)
            and str(ds.get("access_method") or "").strip().lower() == DEVICE_ACCESS_METHOD)


def device_descriptor_fields(ds: dict[str, Any]) -> dict[str, Any]:
    """Device-only fields of a source descriptor (merged by ``source_descriptor``)."""
    fields: dict[str, Any] = {"kind": DEVICE_SOURCE_KIND}
    fixed = fixed_params_of(ds.get("fixed_params"))
    if fixed:
        fields["fixed_params"] = fixed
    return fields


def build_device_skill(index: int, descriptor: dict[str, Any]) -> tuple[dict, dict]:
    """A DEVICE input source → ``(skill_spec, node)`` with the one device fetch op."""
    from ._intake_build_parts import slugify  # lazy: _intake_build_parts imports widely

    name = str(descriptor.get("name") or f"source {index}")
    skill_id = slugify(name, fallback=f"src_device_{index}")
    params: dict[str, Any] = {
        "source": "recording",
        "access_method": DEVICE_ACCESS_METHOD,
        "recording_id": pending_recording_id(skill_id),
    }
    fixed = fixed_params_of(descriptor.get("fixed_params"))
    if fixed:
        params["dynamic_params"] = fixed
    target_url = str(descriptor.get("target_url") or "")
    if target_url.startswith(("https://", "http://")):
        params["target_url"] = target_url
    persona = persona_name("fetch", context=name)
    spec = {
        "skill_id": skill_id,
        "name": persona,
        "skill_type": "fetch",
        "mission": f"Trên máy của bạn: mở '{name}', đăng nhập và tải file (ghi trên Cowork 1 lần).",
        "inputs": [],
        "outputs": [{"name": f"{skill_id}_data", "type": "table"}],
        "operations": [{"id": f"op_fetch_{skill_id}", "kind": "fetch", "params": params}],
        "acceptance_criteria": [],
        "code_gen": dict(NO_CODE_GEN),
        "version": 1,
    }
    node = {"id": skill_id, "data": {"label": persona, "desc": name}, "type": "fetch"}
    return spec, node


def device_card_config(spec: dict[str, Any]) -> dict[str, Any]:
    """``config_draft`` keys of a device step's proposal card (``{}`` otherwise)."""
    from .device_step import device_fetch_ops

    if not device_fetch_ops(spec):
        return {}
    return {"step_key": str(spec.get("skill_id") or ""), "access_method": DEVICE_ACCESS_METHOD}


def order_for_fan_in(sources: list[Any]) -> list[Any]:
    """Stable order putting sources that SHARE a ``recording_group`` after the others.

    The composer reconciles ``sources[0]`` against a merge of the rest when there are
    more than two inputs; a group of steps replaying one recording is that "rest" (it is
    one logical source split by fixed params). Without a shared group the order is
    unchanged, so every existing analysis composes exactly as before."""
    counts: dict[str, int] = {}
    for ds in sources:
        group = _group(ds)
        if group:
            counts[group] = counts.get(group, 0) + 1
    if not any(n > 1 for n in counts.values()):
        return list(sources)
    return sorted(sources, key=lambda ds: counts.get(_group(ds), 0) > 1)


def _group(ds: Any) -> str:
    return str(ds.get("recording_group") or "").strip().lower() if isinstance(ds, dict) else ""


__all__ = [
    "DEVICE_SOURCE_KIND",
    "build_device_skill",
    "device_card_config",
    "device_descriptor_fields",
    "fixed_params_of",
    "is_device_source",
    "order_for_fan_in",
]
