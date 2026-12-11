"""#2532 — W1-01 must never be refused at the SR-05.1 hand-off door.

CI 2026-11-27, ticket TADS-67750 (a real-shape KSNH table): run ``wf_ams_w1_01`` failed with
``HandoffInputInvalid: thiếu đầu vào bắt buộc 'shop_info'``. SR-05.1 declared ``shop_info``
required + object, while W1-01 hands ``${s02_detect.extraction.data.shop_info?}`` — a TEXT the
intake extracts verbatim and leaves empty when the ticket has only the table. The goldens run
SR-05.1 directly, so they never pass that door; this test reads both sides of the contract.
Offline: the shipped packs (W1 + W6) and the intake library.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1, W6, INTAKE = (PACKS / f for f in ("ams-w1-ticket-coordination.json", "ams-w6-access-config-admin.json",
                                     "library-ams-intake.json"))
TARGET = "wf_ams_sr_05_1"
_OPTIONAL_REF = re.compile(r"^\$\{[^}]*\?\}$")  # `${…?}`: may resolve to nothing


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _handoff() -> dict:
    w1 = next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_01")
    return next(s for s in w1["definition"]["steps"] if s["id"] == "s07c_action")["params"]


def _target_inputs() -> dict[str, dict]:
    wf = next(w for w in _load(W6)["workflows"] if w["id"] == TARGET)
    return {i["name"]: i for i in wf["definition"]["inputs"]}


def _intake_types() -> dict[str, str]:
    """{field: type} the W1-01 intake extraction declares (``s02_detect.extraction.data.<field>``)."""
    found: dict[str, str] = {}

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("name"), str) and isinstance(node.get("type"), str) and "instruction" in node:
                found.setdefault(node["name"], node["type"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(_load(INTAKE))
    return found


def test_no_maybe_empty_hand_off_key_is_a_required_input_of_sr_05_1():
    """A key W1-01 hands as `${…?}` can be empty ⇒ SR-05.1 must not require it (fail at the door) —
    unless W1-01 itself guarantees it: a row of ``ams_required_fields`` for SR-05.1 (#2463) makes
    W1-01 ask the requester instead of handing over (``shop_code``)."""
    hand = _handoff()
    assert TARGET in hand["allowed_targets"]
    inputs = _target_inputs()
    guaranteed = {r["field"] for t in _load(W1)["tables"] if t["name"] == "ams_required_fields"
                  for r in t["rows"] if r["use_case"] == "SR-05.1"}
    assert guaranteed == {"shop_code"}
    offenders = [k for k, ref in hand["handoff_inputs"].items()
                 if isinstance(ref, str) and _OPTIONAL_REF.match(ref.strip())
                 and inputs.get(k, {}).get("required") is True and k not in guaranteed]
    assert offenders == [], offenders


def test_shop_info_is_optional_text_like_the_intake_extracts_it():
    shop_info = _target_inputs()["shop_info"]
    assert shop_info["required"] is False
    assert shop_info["type"] == _intake_types()["shop_info"] == "string"
    # SR-05.1 itself never reads it (the KSNH table is read from the ticket description)
    wf = next(w for w in _load(W6)["workflows"] if w["id"] == TARGET)
    assert "shop_info" not in json.dumps(wf["definition"]["steps"])
    assert wf["version"] == "1.11.1"  # 1.10.0: #2924 issue_type_to; 1.5.5: #2580, 1.5.6: #2585, 1.5.7: #2597, 1.7.0: #2610, 1.7.1: #2644, 1.7.2: #2648, 1.8.0: #2651, 1.8.1: #2654, 1.9.0: #2672, 1.9.1: #2672 tóm tắt từng dòng
