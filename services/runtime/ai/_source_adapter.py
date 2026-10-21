"""Source-skill adapter — a job-analysis ``data_source`` → the intake SOURCE factories.

teams-wizard-coherence P2b: the classic ``analysis`` lane reuses the SAME deterministic
source-skill factories the structured intake builder uses (``build_portal_skill`` /
``build_ingest_skill`` / ``build_api_skill`` — role-named via ``skill_labels``), so a
fetched/uploaded source produces the SAME shape of fetch/upload skill regardless of entry
mode. This thin adapter maps an analysis ``data_source`` (``{name, type, access_method,
description}``) onto the intake source descriptor (``{name, kind, …}``) those factories
consume, and dispatches by kind. Pure + deterministic, no I/O.
"""
from __future__ import annotations

from typing import Any

from ._device_source import (
    DEVICE_SOURCE_KIND,
    build_device_skill,
    device_descriptor_fields,
    is_device_source,
)
from ._intake_build_parts import build_api_skill, build_ingest_skill, build_portal_skill

#: access_method values (analysis ``data_source.access_method``) that mean "log into a web
#: UI and download" — a browser-recording fetch (portal source). Mirrors the
#: ``team_composer_mock``/``operation_synthesizer`` browser detection so the classic lane
#: classifies a portal source the same way it always has.
_PORTAL_ACCESS_METHODS: frozenset[str] = frozenset({"portal", "web_ui", "browser", "browser_recording"})
_DOCUMENT_CUES = ("tài liệu", "document", "pdf", "docx", "markdown", "html", "đọc nguyên văn")


def source_descriptor(ds: dict[str, Any]) -> dict[str, Any]:
    """Map an analysis ``data_source`` → the intake source descriptor the SOURCE factories
    consume. The ``kind`` is derived from the analysis ``type``/``access_method``:

      * ``device`` — ``access_method == "device_recording"``: the same login+download,
        replayed in the person's OWN browser (``_device_source``).
      * ``portal`` — a web-UI/portal login+download (browser recording). Chosen when the
        access_method is portal/web_ui/browser, or the name/description names a portal/web.
      * ``api`` — a REST source (``type == "api"`` and NOT a portal).
      * ``file`` — everything else (an uploaded file, a database export the operator
        uploads). The deterministic, honest default — the run form collects an upload.

    Carries the display ``name``/``description`` (for the persona context + run-form label)
    and the ``url`` for an api source. Never raises — a non-dict yields a bare file source.
    """
    if not isinstance(ds, dict):
        return {"name": "Nguồn dữ liệu", "kind": "file", "description": ""}
    name = str(ds.get("name") or "Nguồn dữ liệu")
    desc = str(ds.get("description") or "")
    method = str(ds.get("access_method") or "").strip().lower()
    type_ = str(ds.get("type") or "").strip().lower()
    is_portal = (
        method in _PORTAL_ACCESS_METHODS
        or "portal" in name.lower()
        or "web" in desc.lower()
    )
    device = device_descriptor_fields(ds) if is_device_source(ds) else {}
    if device:
        kind = device["kind"]  # replayed on the person's machine — never a server portal
    elif is_portal:
        kind = "portal"
    elif type_ == "api":
        kind = "api"
    else:
        kind = "file"
    descriptor: dict[str, Any] = {**device, "name": name, "kind": kind, "description": desc}
    source_key = ds.get("source_key") or ds.get("key")
    if source_key:
        descriptor["source_key"] = str(source_key)
    if ds.get("target_url") or ds.get("url"):
        descriptor["target_url"] = str(ds.get("target_url") or ds.get("url"))
    explicit_content_kind = str(ds.get("content_kind") or "").strip().lower()
    if explicit_content_kind in {"table", "document"}:
        descriptor["content_kind"] = explicit_content_kind
    elif any(cue in f"{name} {desc}".lower() for cue in _DOCUMENT_CUES):
        descriptor["content_kind"] = "document"
    if kind == "api" and ds.get("url"):
        descriptor["url"] = str(ds.get("url"))
    return descriptor


def build_source_skill(index: int, descriptor: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Dispatch a source descriptor to the matching intake SOURCE factory → ``(spec, node)``.

    ``portal`` → :func:`build_portal_skill` (browser-recording fetch + a declared session);
    ``api`` → :func:`build_api_skill`; anything else (``file``/``folder``) →
    :func:`build_ingest_skill` (a wired upload). Normalises the portal factory's 3-tuple
    (which also returns a session) down to ``(spec, node)`` — the session is derivable from
    the definition, so it is not threaded here (same as ``build_from_mapped`` Pass 1)."""
    kind = descriptor.get("kind")
    if kind == DEVICE_SOURCE_KIND:
        return build_device_skill(index, descriptor)
    if kind == "portal":
        spec, node, _session = build_portal_skill(index, descriptor)
        return spec, node
    if kind == "api":
        return build_api_skill(index, descriptor)
    return build_ingest_skill(index, descriptor)


def recording_id_of(skill_spec: dict[str, Any]) -> str | None:
    """The ``recording_id`` of a skill's browser-recording fetch op, if any — carried onto
    ``team_proposal.skills[].config_draft.recording_id`` so a taught recording propagates
    (the SAME contract ``_intake_activate_bridge`` uses for the structured lane)."""
    for op in skill_spec.get("operations") or []:
        if isinstance(op, dict) and op.get("kind") == "fetch":
            rid = (op.get("params") or {}).get("recording_id")
            if rid:
                return str(rid)
    return None


__all__ = ["source_descriptor", "build_source_skill", "recording_id_of"]
