"""Process IR → graph: a mapped device source and the elements a RUN INPUT feeds (spec
teach-compose-v2 R-4 / D-5; spec cowork-sheet-row-enrich H4, H6, H7). Split out of
:mod:`.compile_dag` for its size budget (rules §6.2); the compiler calls in here.

Harness mapping (rules §0): **Orchestration** — the same pure, deterministic wiring as the
compiler, through the same factories (``_device_map.build_map_group``,
``_intake_build_parts.build_report_skill_for``):

* :func:`compile_map_source` — a ``device_recording`` Source with ``map_over`` = the map
  group (device body + ``map`` node + ``merge`` concat). Its rows come from a param set
  (``map_over.values``, the list the person confirms) — or, with ``map_over.from_input``
  (an earlier ``upload`` Source) + ``map_over.column``, from that column of the RUN's file
  (H6 ``over = {input, column, key: "sheet_row"}``; the upload is wired upstream of the
  map so the file is read before any machine job). ``map_over.on_item_error`` ∈
  ``fail | collect`` (OQ-2: ``collect`` keeps a failed row as a failure part).
* :func:`stamp_page_reader` — ``Source.page_reader`` (a page-reader profile id, H3) goes
  onto the device fetch op: the captured page becomes its one-row read table (H4).
* :func:`output_template` — ``Output.template = {source, mode, …}`` names the upload
  Source whose file the report writes into; it compiles to the deliverable ``template``
  with ``input`` = that Source's run-input name (``fill`` / ``update_by_key``, H7).

The IR keys read here are platform-composed (``ai/page_read_plan``), never model-filled.
"""
from __future__ import annotations

from typing import Any, Mapping

from .._device_map import build_map_group, param_set_proposal
from .enums import PendingReason

#: ``map_over.on_item_error`` vocabulary (``map_items.ON_ITEM_ERRORS``).
ON_ITEM_ERRORS = ("fail", "collect")
#: ``Output.template`` keys copied verbatim onto the deliverable (``source`` is resolved).
_TEMPLATE_KEYS = ("mode", "sheet", "sheet_pattern", "key", "set", "stamp", "note")


def _label(el: Mapping[str, Any]) -> str:
    return str(el.get("name") or el.get("id") or "")


def run_input_of(node_id: str, specs: list[dict[str, Any]]) -> str | None:
    """The run-form upload field of the skill ``node_id`` (an ``upload`` Source's ingest
    skill declares ONE input with ``source: "upload"``), else ``None``."""
    spec = next((s for s in specs if str(s.get("skill_id")) == node_id), None)
    names = [str(i["name"]) for i in (spec or {}).get("inputs") or []
             if isinstance(i, Mapping) and i.get("source") == "upload" and i.get("name")]
    return names[0] if len(names) == 1 else None


def _fed_by(source_id: Any, streams: Mapping[str, Any], specs: list[dict[str, Any]]
            ) -> tuple[str, str] | None:
    """``(run input name, upstream node)`` of an earlier upload Source, else ``None``."""
    stream = streams.get(str(source_id or ""))
    name = run_input_of(stream.node, specs) if stream is not None else None
    return (name, stream.node) if name else None


def stamp_page_reader(spec: dict[str, Any], src: Mapping[str, Any]) -> None:
    """``Source.page_reader`` onto the device fetch op of ``spec`` (H4)."""
    reader = src.get("page_reader")
    if isinstance(reader, str) and reader:
        for op in spec.get("operations") or []:
            if op.get("kind") == "fetch":
                op.setdefault("params", {})["page_reader"] = reader


def compile_map_source(c: Any, index: int, src: Mapping[str, Any], ds: dict[str, Any],
                       descriptor: dict[str, Any], iterate: dict[str, Any], schema: Any
                       ) -> None:
    """The map group of a mapped device Source, appended to compiler ``c``'s graph."""
    from .compile_steps import Stream

    sid, mapping = str(src["id"]), src.get("map_over") or {}
    on_error = str(mapping.get("on_item_error") or "fail")
    over = None
    if mapping.get("from_input") is not None:
        fed = _fed_by(mapping.get("from_input"), c.streams, c.out.skill_specs)
        column = str(mapping.get("column") or "").strip()
        if fed is None or not column or on_error not in ON_ITEM_ERRORS:
            node = c._pending(src, PendingReason.SCHEMA_INVALID,
                              f"danh sách lấy từ '{mapping.get('from_input')}'",
                              expected_kind="fetch", wire_from=[])
            c.streams[sid] = Stream(f"{sid}_out", node, schema)
            return
        over = {"input": fed[0], "column": column, "key": "sheet_row"}
    group = build_map_group(index, descriptor, iterate, over=over, on_item_error=on_error)
    stamp_page_reader(group.specs[0], src)
    parts = mapping.get("expected_parts") or len(iterate["rows"]) or None
    if parts and over is None:
        group.specs[1]["operations"][0]["params"]["expected_parts"] = int(parts)
    c.out.skill_specs.extend(group.specs)
    c.out.nodes.extend(c._tag(n, sid) for n in group.nodes)
    fan_in = next(n for n in group.nodes if n["id"] == group.output_node)
    fan_in["data"]["map_fan_in"] = True  # a server data node: dry-run on the sample
    c.map_sources.add(sid)
    for e in group.edges:
        c._edge(e["source"], e["target"])
    extra: dict[str, Any] = {"map_step_id": group.map_id,
                             "param_proposals": c._proposals(ds, iterate)}
    if over is not None:  # the rows are the run file's: the file is read first
        c._edge(fed[1], group.map_id)
    else:
        extra["param_set_proposal"] = param_set_proposal(group.map_id, iterate)
    c.out.card_extra[group.body_id] = extra
    if not iterate["rows"] and over is None:
        c.out.rule_questions.append({
            "op_index": None, "kind": "map_items", "reason": "items_missing",
            "rule": _label(src)[:300], "map_step_id": group.map_id, "element_id": sid,
            "question": (f"'{_label(src)}' cần chạy cho những {iterate['label']} nào? "
                         "Anh/chị nhập danh sách (mỗi dòng một mục).")[:300]})
    c.streams[sid] = Stream(group.output_ref, group.output_node, schema)


def output_template(out: Mapping[str, Any], streams: Mapping[str, Any],
                    specs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """``Output.template`` → the deliverable ``template`` (``input`` = the run-input name of
    the upload Source it names). ``None`` when the Output has no template; raises
    ``ValueError`` when the named Source is not an earlier upload (the caller pends it)."""
    raw = out.get("template")
    if not isinstance(raw, Mapping):
        return None
    fed = _fed_by(raw.get("source"), streams, specs)
    if fed is None:
        raise ValueError(f"mẫu ghi '{raw.get('source')}' không phải tệp tải lên")
    return {"input": fed[0], **{k: raw[k] for k in _TEMPLATE_KEYS if k in raw}}


__all__ = ["ON_ITEM_ERRORS", "compile_map_source", "output_template", "run_input_of",
           "stamp_page_reader"]
