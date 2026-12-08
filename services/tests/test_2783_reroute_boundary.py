"""#2783 (spec ams-inc-12-pim-type-check, D-6) — the INC-12 sibling reroute as a
continuation boundary.

W1-01 → 12_x → 12_y → W1-02 already reaches ``MAX_DEPTH``; the reroute steps
(``s06h_reroute_handoff`` / ``s04e_reroute_handoff``) declare ``allow_reentry``
so the sibling run roots a new hand-off segment and its W1-02 → W1-04 reply
still fits. Helpers and the PG ``store`` fixture come from ``test_dwf_handoff``.
"""
from __future__ import annotations

from services.tests.test_dwf_handoff import _handoff, _hop, _refused, _run, _wf, store  # noqa: F401


def test_sibling_reroute_boundary_lets_the_child_conclude(store, tmp_path):
    """W1-01 → 12_x →(allow_reentry) 12_y → W1-02 → W1-04 fits: the boundary roots a
    new segment, so the rerouted run's W1-02 → W1-04 hand stays inside MAX_DEPTH."""
    w01, c121, c122, w02, w04 = (
        _wf(store, w) for w in ("wf_ams_w1_01", "wf_ams_inc_12_1", "wf_ams_inc_12_2",
                                "wf_ams_w1_02", "wf_ams_w1_04"))
    r = _run(store, w01, tmp_path)
    r = _hop(store, r, c121, tmp_path)
    r = _hop(store, r, c122, tmp_path, allow_reentry=True)   # the reroute boundary
    r = _hop(store, r, w02, tmp_path)                       # 12_y's conclusion card
    assert _hop(store, r, w04, tmp_path)                    # W1-02 → W1-04 fits the segment


def test_sibling_reroute_without_the_flag_exceeds_depth(store, tmp_path):
    """Red path: no boundary ⇒ W1-01 → 12_x → 12_y → W1-02 is already MAX_DEPTH."""
    w01, c121, c122, w02 = (
        _wf(store, w) for w in ("wf_ams_w1_01", "wf_ams_inc_12_1", "wf_ams_inc_12_2",
                                "wf_ams_w1_02"))
    r = _run(store, w01, tmp_path)
    r = _hop(store, r, c121, tmp_path)
    r = _hop(store, r, c122, tmp_path)                      # no boundary
    r = _hop(store, r, w02, tmp_path)                       # chain of 4 (segment-max)
    _refused(lambda: _handoff(store, r, _wf(store, "wf_ams_w1_04")),
             "HandoffDepthExceeded")


def test_sibling_reroute_reentry_keeps_item_dedup(store, tmp_path):
    """``allow_reentry`` only stamps the child's ``_handoff.reentry`` — the same
    (target, item_key) hand still dedups, so a W1-01 rescan can not mint a twin run."""
    w01, c121, c122 = (_wf(store, w)
                       for w in ("wf_ams_w1_01", "wf_ams_inc_12_1", "wf_ams_inc_12_2"))
    r = _hop(store, _hop(store, _run(store, w01, tmp_path), c121, tmp_path),
             c122, tmp_path, allow_reentry=True, item_key="FADS-1:reroute")
    again = _run(store, c121, tmp_path, parent=_run(store, w01, tmp_path))  # rescan → new 12_x
    out = _handoff(store, again, c122, allow_reentry=True, item_key="FADS-1:reroute")
    assert out["run_id"] == r and out["reused"] is True
