"""#2212 — the hand-off to WF-W1-02 carries the Monitor's USERNAME, never the display name
(specs ams-inc-03-1-aegis + ams-inc-03-2-aegis; TADS-67103, run_f7e64abee3e642e7).

The Jira connector answers ``monitor`` = the display name ("Nguyễn …") and ``monitor_name`` =
the Jira username. W1-02 ``s04b_monitor_email`` (``jira_get_user_access``) takes the value as
``username`` (``^[A-Za-z0-9._@-]{1,128}$``), so INC-03.1 / INC-03.2 handing over ``.monitor``
failed W1-02 on every paid / not_paid / mixed ticket.

Offline, no DB. Generic: every pack under ``packs/*.json`` is scanned, not only INC-03.

Red when reverted: ``s06i_handoff`` of INC-03.1 / INC-03.2 back on ``jira_get_issue.monitor?``
(the scan and the resolve test), the versions back on 2.2.2 / 2.1.2 (the version test).
"""
from __future__ import annotations

import re
from collections.abc import Iterator

import pytest

from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    PACKS,
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _load,
    _steps,
)

W1_02 = "wf_ams_w1_02"
# the connector's display name: ``jira_get_issue.monitor`` and nothing longer
# (``monitor_name`` / ``monitor_email`` do not match: ``_`` is a word character)
DISPLAY_NAME = re.compile(r"jira_get_issue\.monitor\b")
USERNAME = re.compile(r"^[A-Za-z0-9._@-]{1,128}$")  # W1-02 s04b_monitor_email ``username``
PACK_FILES = sorted(PACKS.glob("*.json"))
CONNECTOR_ANSWER = {"monitor": "Nguyễn Văn Mẫu", "monitor_name": "monitor.mau01"}


def _handoff_inputs(node) -> Iterator[dict]:
    """Every ``handoff_inputs`` that carries a ``monitor`` to ``wf_ams_w1_02``."""
    if isinstance(node, dict):
        inputs = node.get("handoff_inputs")
        if node.get("target_workflow") == W1_02 and isinstance(inputs, dict) \
                and "monitor" in inputs:
            yield inputs
        for value in node.values():
            yield from _handoff_inputs(value)
    elif isinstance(node, list):
        for value in node:
            yield from _handoff_inputs(value)


def _monitor_exprs(pack: dict) -> list[tuple[str, str]]:
    """``(workflow id, monitor expression)`` for every W1-02 hand-off in the pack."""
    workflows = pack.get("workflows")
    scopes = ([(str(w.get("id")), w) for w in workflows if isinstance(w, dict)]
              if isinstance(workflows, list) else [("<pack>", pack)])
    return [(wf_id, str(inputs["monitor"])) for wf_id, node in scopes
            for inputs in _handoff_inputs(node)]


@pytest.mark.parametrize("path", PACK_FILES, ids=lambda p: p.name)
def test_no_w1_02_handoff_passes_the_monitor_display_name(path):
    bad = [(wf, expr) for wf, expr in _monitor_exprs(_load(path)) if DISPLAY_NAME.search(expr)]
    assert not bad, f"{path.name}: monitor must be the username (monitor_name), got {bad}"


def test_the_scan_sees_the_inc_03_handoffs():
    # fail-loud: a walker that silently matches nothing would make the scan above vacuous
    seen = {wf for path in PACK_FILES for wf, _ in _monitor_exprs(_load(path))}
    assert set(WORKFLOWS) <= seen, seen
    assert len(seen) >= 10, seen    # the other W2 use cases hand over the same way


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_inc_03_hands_w1_02_the_username_the_connector_returns(wf):
    from services.runtime.workflow_resolve import _resolve

    expr = _steps(W2, wf)["s06i_handoff"]["params"]["handoff_inputs"]["monitor"]
    assert expr == "${s00a_jira_get_issue.monitor_name?}"
    got = _resolve(expr, {"s00a_jira_get_issue": CONNECTOR_ANSWER}, fail_loud=True)
    assert got == "monitor.mau01"
    assert USERNAME.match(got)
    assert not USERNAME.match(CONNECTOR_ANSWER["monitor"])    # the old value: W1-02 refuses it


def _find(node, key: str):
    if isinstance(node, dict):
        if key in node:
            return node[key]
        for value in node.values():
            found = _find(value, key)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find(value, key)
            if found is not None:
                return found
    return None


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_authoring_overlay_matches_the_finished_pack(wf):
    step = _find(_load(W2_OVERLAY)["workflows"][wf], "s06i_handoff")
    assert step["params"]["handoff_inputs"]["monitor"] == "${s00a_jira_get_issue.monitor_name?}"


def test_the_versions_and_the_changelog_follow_the_change():
    w2 = {w["id"]: w["version"] for w in _load(W2)["workflows"]}
    assert (w2["wf_ams_inc_03_1"], w2["wf_ams_inc_03_2"]) == ("2.22.0", "2.21.0")  # #3089 R-24 (mã ngắn 5+7); #2823 R-5b source; #2823 T-13; #2823 T-5c; #2823; #2500; #2489; #2426 (detail re-read, partial); #2420 (aegis image shrink); #2415 (near code ⇒ Monitor, other picture named, reply template); #2367 (code in name); #2383 (code by its 23-digit shape, epic, team comment); #2368 (code from the picture's OCR text); #2360; #2354 (picture usable by its read); #2323 (cross_text bound); #2305 (pictures read on the image); #2304 (image kind by rule); #2266 (evidence per order); #2259 (single_card; 2.4.1 = #2253 intent on ci); #2217, #2231, #2252
    overlay = _load(W2_OVERLAY)["workflows"]
    assert (overlay["wf_ams_inc_03_1"]["version"], overlay["wf_ams_inc_03_2"]["version"]) \
        == ("2.22.0", "2.21.0")  # #3089 R-24 (mã ngắn 5+7); #2823 R-5b source; #2823 T-13; #2823 T-5c; #2823; #2500; #2489; #2420; #2415; #2367 (code in name); #2383; #2368; #2360; #2354; #2323; #2305; #2304; #2266; #2259; #2253; #2252
    for path in (W2, W2_OVERLAY):
        assert "#2212" in path.read_text(encoding="utf-8"), path.name
