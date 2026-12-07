"""#2259 T-6 — every hand-off into WF-W1-02 carries an item key and asks for ONE card.

Offline, no DB. W1-02 shows one approval card per ``(tenant, target, item_key)``
(``activities/handoff.live_handoff``, spec ams-w1-02-single-card R-1 / R-5 / D-5). A hand-off
step without ``item_key`` is never de-duplicated: every run adds one more card. A step
without ``single_card`` + ``business_keys`` keeps the old "reuse the first card whatever
changed" behaviour. The scan is generic over EVERY pack file (finished packs, generator
drafts, authoring overlays, hand-written fragments), so a new use case that hands to W1-02
cannot slip through without the keys.

Red when reverted: any step with ``params.target_workflow == wf_ams_w1_02`` lacking
``item_key`` (a per-ticket ``${...}`` expression), ``single_card: true`` or a non-empty
``business_keys`` naming inputs the step really hands over; an ``item_version`` on a
``workflow_handoff`` skill older than 1.2.0 (the first version that declares it).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
TARGET = "wf_ams_w1_02"
HANDOFF = "workflow_handoff"
#: ``item_version`` is declared from workflow_handoff 1.2.0 (#2190); item_key from 1.1.0.
MIN_SKILL = (1, 2, 0)
#: Hand-offs into W1-02 of the finished packs at #2259 — the scan must find at least these
#: (#2219 moved wf_ams_inc_19_1 from W3 to W2: W2 21, W3 6).
MIN_FINISHED = {"ams-w1-ticket-coordination.json": 2,
                "ams-w2-order-payment-investigation.json": 21,
                "ams-w3-finance-reconciliation.json": 6,
                "ams-w4-channel-integration-check.json": 7}  # 8→7: INC-06.1 moved W4→W2 (d6edbdce #2025)


def _hand_offs(node, path: str = ""):
    """``(path, step)`` of every dict whose ``params.target_workflow`` is W1-02."""
    if isinstance(node, dict):
        params = node.get("params")
        if isinstance(params, dict) and params.get("target_workflow") == TARGET:
            yield path, node
        for key, value in node.items():
            yield from _hand_offs(value, f"{path}.{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _hand_offs(value, f"{path}[{index}]")


@lru_cache(maxsize=1)
def _all() -> tuple[tuple[str, str, dict], ...]:
    found = []
    for file in sorted(PACKS.rglob("*.json")):
        text = file.read_text(encoding="utf-8")
        if TARGET not in text:
            continue
        for path, step in _hand_offs(json.loads(text)):
            found.append((file.relative_to(PACKS).as_posix(), f"{path}({step.get('id', '')})", step))
    return tuple(found)


def _skill_version(step: dict) -> tuple[int, ...] | None:
    ref = step.get("skill_ref")
    if not isinstance(ref, dict) or ref.get("skill_id") != HANDOFF:
        return None
    return tuple(int(part) for part in str(ref.get("version") or "0").split("."))


def test_the_scan_is_not_vacuous():
    finished = {}
    for file, _, _ in _all():
        if "/" not in file:
            finished[file] = finished.get(file, 0) + 1
    for pack, minimum in MIN_FINISHED.items():
        assert finished.get(pack, 0) >= minimum, (pack, finished.get(pack, 0), minimum)
    assert any(file.startswith("drafts/") for file, _, _ in _all())
    assert any(file.startswith("authoring/fragments/") for file, _, _ in _all())


def test_every_handoff_into_w1_02_has_a_per_ticket_item_key():
    bad = [f"{file}{where}" for file, where, step in _all()
           if "${" not in str(step["params"].get("item_key") or "")]
    assert bad == [], f"no per-ticket item_key (a constant key would block every ticket): {bad}"


def test_every_handoff_into_w1_02_asks_for_a_single_card_with_business_keys():
    bad = []
    for file, where, step in _all():
        params = step["params"]
        keys = params.get("business_keys")
        inputs = params.get("handoff_inputs")
        if step.get("id") == "s07r_refused_handoff" and params.get("handoff_inputs", {}).get("reply_only"):
            # Reply-only refusal notifications do not create a reusable card.
            continue
        if params.get("single_card") is not True:
            bad.append(f"{file}{where}: single_card is not true")
        elif not (isinstance(keys, list) and keys and all(isinstance(k, str) and k for k in keys)):
            bad.append(f"{file}{where}: business_keys is not a non-empty list of names")
        elif isinstance(inputs, dict) and not set(keys) <= set(inputs):
            # a name the step never hands over would compare as "" forever (silent-same)
            bad.append(f"{file}{where}: business_keys {sorted(set(keys) - set(inputs))} "
                       "not in handoff_inputs")
    assert bad == [], bad


def test_item_version_is_only_passed_to_a_skill_that_declares_it():
    bad = []
    for file, where, step in _all():
        version = _skill_version(step)
        if version is not None and version < MIN_SKILL:
            bad.append(f"{file}{where}: workflow_handoff@{'.'.join(map(str, version))} "
                       "does not declare item_version / the keys; pin 1.2.0 or later")
    assert bad == [], bad
