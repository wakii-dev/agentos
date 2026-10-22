"""Device steps the person bound to the SAME recording → a proposal to make them ONE map
step (spec ``teach-recorded-workflow-e2e`` R-2 / R-7, D-2; ADR map-step fan-out addendum
2026-10-22).

Harness mapping (rules §0): **Context** (the evidence is DATA — the recording id a step is
bound to, ``teach_step_recordings``, applied to the proposal cards by
``_provisional_recording_binding``; never the similarity of two step names) +
**Governance** (the fold is a PROPOSAL the person accepts, never applied silently: the team
already on screen may carry the person's edits, and two steps replaying one recording with
different fixed values is also a legitimate shape).

* :func:`fold_proposals` — read-time, from the bound cards: ≥ 2 device steps (not already a
  map body) whose recording is the same real recording ⇒ one ``map_fold`` proposal card
  whose rows are the per-step fixed values that differ.
* :func:`stamp_bound_recordings` — on acceptance: the analysis sources behind those steps
  carry ``bound_recording_id``; the ordinary deterministic compose then folds them into one
  map (``_device_map.fold_iterate_groups``, group ``r:<recording id>``).

Pure + deterministic, no I/O. Nothing here is specific to any business process.
"""
from __future__ import annotations

from typing import Any

from services.runtime.specs.fetch_sources import DEVICE_ACCESS_METHOD, is_pending_recording

from ._device_map import rows_from_fixed
from ._device_source import fixed_params_of, is_device_source

#: ``kind`` of a proposal card (shares the ``rule_questions`` card vocabulary).
MAP_FOLD_KIND = "map_fold"


class MapFoldNotApplicable(ValueError):
    """An accepted proposal no longer matches the analysis (a source was renamed or
    removed since the proposal was shown) — fail loud, the person re-reads the draft."""


def _device_op(card: dict[str, Any]) -> dict[str, Any] | None:
    spec = card.get("skill_spec") if isinstance(card.get("skill_spec"), dict) else {}
    return next((op for op in spec.get("operations") or []
                 if isinstance(op, dict) and op.get("kind") == "fetch"
                 and (op.get("params") or {}).get("access_method") == DEVICE_ACCESS_METHOD),
                None)


def _recording_of(card: dict[str, Any], op: dict[str, Any], bound: dict[str, str]) -> str:
    """The real recording a device card replays: its step's ``teach_step_recordings`` row
    (the step key is ``config_draft.step_key``, else the card id), else its own op."""
    cfg = card.get("config_draft") if isinstance(card.get("config_draft"), dict) else {}
    step_key = cfg.get("step_key") or card.get("id")
    rid = (bound.get(step_key) if isinstance(step_key, str) else None) \
        or (op.get("params") or {}).get("recording_id") or cfg.get("recording_id")
    return rid if isinstance(rid, str) and rid and not is_pending_recording(rid) else ""


def fold_proposals(skills: Any, bound: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """``map_fold`` proposal cards for device steps bound to one recording (card order).
    ``bound`` = ``{step_key: recording_id}`` of the teach session (may be empty)."""
    groups: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for card in skills if isinstance(skills, list) else []:
        if not isinstance(card, dict) or (card.get("config_draft") or {}).get("map_step_id"):
            continue
        op = _device_op(card)
        rid = _recording_of(card, op, bound or {}) if op else ""
        if rid:
            groups.setdefault(rid, []).append((card, op))
    out: list[dict[str, Any]] = []
    for rid, members in groups.items():
        if len(members) < 2:
            continue
        ids = [str(c.get("id")) for c, _ in members]
        names = [str((c.get("sources") or [c.get("id")])[0]) for c, _ in members]
        fixed = [fixed_params_of((op.get("params") or {}).get("dynamic_params"))
                 for _, op in members]
        raw = rows_from_fixed(names, fixed)
        rows = [{"label": v["label"], "values": {raw["key"]: v["value"], **v["extra"]}}
                for v in raw["values"]] if raw else []
        listed = ", ".join(f"'{n}'" for n in names)
        out.append({
            "kind": MAP_FOLD_KIND, "reason": "shared_recording", "op_index": None,
            "recording_id": rid, "step_ids": ids, "sources": names,
            "map_step_id": f"{ids[0]}_map", "rows": rows,
            "question": (f"Các bước {listed} dùng chung một bản ghi. Gộp thành MỘT bước lặp "
                         f"chạy cho từng dòng ({len(rows) or len(ids)} dòng)?")[:300]})
    return out


def stamp_bound_recordings(analysis: dict[str, Any],
                           accepted: list[dict[str, Any]]) -> dict[str, Any]:
    """The analysis with ``bound_recording_id`` on the device sources of each ``accepted``
    proposal (matched by the source name the card was composed from). Raises
    :class:`MapFoldNotApplicable` when a proposal's sources are not all there."""
    sources = list(analysis.get("data_sources") or [])
    for proposal in accepted:
        wanted = set(proposal.get("sources") or [])
        hits = [i for i, ds in enumerate(sources)
                if is_device_source(ds) and str(ds.get("name") or "") in wanted]
        if len(wanted) < 2 or len(hits) != len(wanted):
            raise MapFoldNotApplicable(str(proposal.get("recording_id") or ""))
        for i in hits:
            sources[i] = {**sources[i], "bound_recording_id": str(proposal["recording_id"])}
    return {**analysis, "data_sources": sources}


__all__ = ["MAP_FOLD_KIND", "MapFoldNotApplicable", "fold_proposals",
           "stamp_bound_recordings"]
