"""teach_recorded_steps.py — what the person records, and how they type its parameters.

Lane fixture builders for ``teach_recorded_e2e.py`` (generic shape, rules §3.2): a portal
step that signs in, reads the "signed in as" badge, types a date range, searches and
downloads; and a report step that types the same range and downloads. Exactly what the
Cowork recorder emits (``RECORDED_STEP_SCHEMA``): the sign-in phase up to
``__login_phase_end`` with the password and the captcha masked (``sensitive``, no value —
the recorder never keeps them), plus THREE noise steps the deterministic hints must find
(``devices/step_noise.py``): a repeated hover, a double click, a click after the download.
"""
from __future__ import annotations

import json
from typing import Any

PORTAL_HOST = "portal.mock.test"
REPORT_HOST = "report.mock.test"
RECORDED_FROM, RECORDED_TO = "01/09/2026", "30/09/2026"
#: Selectors of the noise steps — the hints must name exactly these three.
NOISE = {("hover", "#help-tip"): "repeated_passive", ("click", "#search"): "duplicate_click",
         ("click", "#close-banner"): "after_last_download"}


def css(value: str) -> list[dict]:
    return [{"strategy": "css", "value": value}]


def _sign_in(base: str, username: str) -> list[dict]:
    return [
        {"action": "navigate", "url": f"{base}/login"},
        {"action": "input", "selectors": css("#username"), "value": username},
        {"action": "input", "selectors": css("#password"), "value": None, "sensitive": True},
        {"action": "input", "selectors": css("#captcha"), "value": None, "sensitive": True},
        {"action": "click", "selectors": css("#login-submit"), "submits": True},
        {"action": "__login_phase_end"},
    ]


def _numbered(steps: list[dict]) -> list[dict]:
    return [{"seq": i, **s} for i, s in enumerate(steps)]


def portal_steps(base: str, username: str, *, download_selector: str = "#download-file") \
        -> list[dict]:
    return _numbered([
        *_sign_in(base, username),
        {"action": "navigate", "url": f"{base}/documents"},
        {"action": "hover", "selectors": css("#help-tip")},           # noise (repeated)
        {"action": "hover", "selectors": css("#help-tip")},
        {"action": "input", "selectors": css("#date-from"), "value": RECORDED_FROM},
        {"action": "input", "selectors": css("#date-to"), "value": RECORDED_TO},
        {"action": "click", "selectors": css("#search")},
        {"action": "click", "selectors": css("#search")},             # noise (double)
        {"action": "hover", "selectors": css("#current-account")},    # account check
        {"action": "click", "selectors": css(download_selector)},
        {"action": "download", "filename_pattern": "*.xlsx"},
        {"action": "click", "selectors": css("#close-banner")},       # noise (after file)
    ])


def report_steps(base: str, username: str) -> list[dict]:
    return _numbered([
        *_sign_in(base, username),
        {"action": "navigate", "url": f"{base}/report"},
        {"action": "input", "selectors": css("#date-from"), "value": RECORDED_FROM},
        {"action": "input", "selectors": css("#date-to"), "value": RECORDED_TO},
        {"action": "click", "selectors": css("#search")},
        {"action": "click", "selectors": css("#download-file")},
        {"action": "download", "filename_pattern": "*.csv"},
    ])


def seq_of(steps: list[dict], action: str, selector: str, *, last: bool = False) -> int:
    hits = [s["seq"] for s in steps if s.get("action") == action
            and any(sel.get("value") == selector for sel in s.get("selectors") or [])]
    if not hits:
        raise LookupError(f"no {action} {selector} in the saved steps")
    return hits[-1] if last else hits[0]


def date_param(key: str, label: str, relative: str, step_seq: int) -> dict:
    return {"key": key, "label": label, "type": "date", "format": "dd/MM/yyyy",
            "required": True, "mode": "relative", "default": {"relative": relative},
            "bind": {"step_seq": step_seq, "field": "value"}}


def param_schema(steps: list[dict], *, iterate: dict | None, expectations: dict) -> dict:
    """The typed schema the person saves (R-5): 2 date params (relative = last month,
    Q2) bound to the date fields, and — for the per-row step — the list key as an
    ``enum`` ``iterate`` param whose value is CHECKED against the signed-in badge (R-8)."""
    params = [date_param("date_from", "Từ ngày", "M-1:SOM", seq_of(steps, "input", "#date-from")),
              date_param("date_to", "Đến ngày", "M-1:EOM", seq_of(steps, "input", "#date-to"))]
    if iterate is not None:
        params.append({"key": iterate["key"], "label": iterate["label"], "type": "enum",
                       "enum_values": iterate["values"], "required": True, "mode": "iterate",
                       "check": {"step_seq": seq_of(steps, "hover", "#current-account"),
                                 "op": "equals"}})
    return {"schema_version": 2, "params": params, "expectations": expectations}


def kept_without_noise(steps: list[dict], hinted: set[int]) -> list[dict]:
    """The list the person saves after deleting the hinted steps (original ``seq`` kept,
    as the editor sends it)."""
    return [s for s in steps if s["seq"] not in hinted]


def noise_of(suggestions: Any, steps: list[dict]) -> dict[int, str]:
    """``{seq: reason}`` of the server's hints (shape-tolerant: list of {seq, reason})."""
    out: dict[int, str] = {}
    for item in suggestions or []:
        if isinstance(item, dict) and isinstance(item.get("seq"), int):
            out[item["seq"]] = str(item.get("reason") or "")
    return out


def expected_noise(steps: list[dict]) -> dict[int, str]:
    """Which seqs the deterministic rules must hint, computed from the fixture itself."""
    out: dict[int, str] = {}
    by_key = [((s.get("action"), (s.get("selectors") or [{}])[0].get("value")), s["seq"])
              for s in steps]
    for (key, seq), (nxt, _nseq) in zip(by_key, by_key[1:] + [((None, None), None)]):
        if key == ("hover", "#help-tip") and nxt == key:
            out[seq] = NOISE[key]
    clicks = [seq for key, seq in by_key if key == ("click", "#search")]
    if len(clicks) == 2:
        out[clicks[1]] = NOISE[("click", "#search")]
    after = [seq for key, seq in by_key if key == ("click", "#close-banner")]
    out.update({seq: NOISE[("click", "#close-banner")] for seq in after})
    return out


def load_rules(path) -> dict[str, dict]:
    """``{rule_id: {"kind", "params", "sentence"}}`` parsed from a GENERATED rules table
    (``services/tests/fixtures/teach_recorded/**/rules.md``) — the rule the person confirmed
    in the teach chat (R-9), applied through the spec form like any edit of the person."""
    import re

    text = open(path, encoding="utf-8").read()
    sentences = {m.group(1): m.group(2).strip() for m in re.finditer(
        r"^\| ([A-Z]\d) \| ([^|]+) \|", text, flags=re.M)}
    out: dict[str, dict] = {}
    for m in re.finditer(r"### ([A-Z]\d) · `(\w+)`\s+```json\s+(.*?)```", text, flags=re.S):
        out[m.group(1)] = {"kind": m.group(2), "params": json.loads(m.group(3)),
                           "sentence": sentences.get(m.group(1), m.group(1))}
    return out


def expected_draft(analysis: dict, structure: dict, rule_groups: dict) -> dict:
    """The draft shape the composer must build from ``analysis`` (the variant's analysis
    double), by the rules documented in ``sites_config.json`` ``draft_structure``:
    ``{"maps", "single", "streams": {"map"|"single": [op kinds in analysis order]},
    "server", "top"}``. Fails loud when the lane's rule groups do not fit the shape
    (one group per cleaning step of a stream)."""
    inputs = [s for s in analysis.get("data_sources") or [] if s.get("role") == "input"]
    mapped = [s for s in inputs if s.get("iterate")]
    single = [s for s in inputs if not s.get("iterate")]
    if len(mapped) != 1 or len(single) != 1:
        raise ValueError(f"lane needs 1 mapped + 1 single source, got {len(mapped)}+{len(single)}")
    ops = analysis.get("detailed_operations") or []
    clean = set(structure["clean_kinds"])
    streams = {name: [o["kind"] for o in ops if o.get("kind") in clean
                      and o.get("applies_to") == src["name"]]
               for name, src in (("map", mapped[0]), ("single", single[0]))}
    main = [o["kind"] for o in ops if not o.get("applies_to")
            and o.get("kind") in set(structure["main_chain_kinds"])]
    notify = 1 if (analysis.get("notify") or {}).get("requested") else 0
    server = len(mapped) + sum(1 for kinds in streams.values() if kinds) + len(main) + notify
    for name, key in (("map", "portal"), ("single", "report")):
        want = 1 if streams[name] else 0
        if len(rule_groups[key]) != want:
            raise ValueError(f"rules.{key} has {len(rule_groups[key])} group(s); the {name} "
                             f"stream composes {want} cleaning step(s) (ops {streams[name]})")
    return {"maps": len(mapped), "single": len(single), "streams": streams,
            "server": server, "top": len(mapped) + len(single) + server}


def rule_ops(first: dict, ids: list[str], rules: dict) -> list[dict]:
    """The prep / reconcile step's operations for the confirmed rules ``ids`` (T-5): the
    wiring the composer chose stays (input_ref / left_ref / right_ref); the rule's own params
    replace the guessed ones; several rules chain op → op by ``input_ref``."""
    wiring = {k: v for k, v in (first.get("params") or {}).items() if k.endswith("_ref")}
    ops, prev = [], first.get("input_ref")
    for n, r in enumerate(ids):
        op_id = first.get("id") if n == 0 else f"{first.get('id')}_{n}"
        op = {"id": op_id, "kind": rules[r]["kind"],
              "params": {**rules[r]["params"], **wiring}, "description": rules[r]["sentence"]}
        if prev is not None:
            op["input_ref"] = prev
        if first.get("source_br"):
            op["source_br"] = first["source_br"]
        ops.append(op)
        prev = op_id
    return ops
