"""``POST /v2/setup/teach/{sid}/apply-fix`` behaviour pinned across the TD-0556 move.

The handler body moved from ``routes_v2_setup_build`` (route LOC budget) to
``_v2_setup_persist.apply_fix_and_persist``; these tests drive the ROUTE function so
the wiring (session gate → persisted intake → engine → persist) stays intact.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from services.api import routes_v2_setup_build as build
from services.api._intake_routes_helpers import _INTAKE_SPEC_KEY
from services.api._v2_setup_contracts import ApplyFixBody


class _Store:
    def __init__(self):
        self.updates: list[dict] = []

    def update(self, session_id, **fields):
        self.updates.append({"session_id": session_id, **fields})


def _run(monkeypatch, sess, engine_result=None):
    store = _Store()
    monkeypatch.setattr(build, "_require_intake_session",
                        lambda sid, p: ("t1", store, sess))
    import services.api._v2_setup_derive as derive
    import services.runtime.ai.intake_from_columns as engine

    monkeypatch.setattr(derive, "build_engine_inputs_from_slots",
                        lambda s, slots, exp: ([{"name": "in", "columns": ["a"]}],
                                               {"columns": ["b"]}))
    calls: list[tuple] = []

    def _fake_apply(inputs, expected, portals, intake, cluster_id, **kw):
        calls.append((intake, cluster_id, kw))
        return engine_result or {"ok": False, "error": "X"}

    monkeypatch.setattr(engine, "apply_fix_on_team", _fake_apply)
    out = asyncio.run(build.v2_apply_fix(
        "s1", ApplyFixBody(cluster_id="c1", params={"k": 1}),
        SimpleNamespace(username="u")))
    return out, calls, store


def test_without_a_persisted_team_it_fails_loud(monkeypatch):
    out, calls, store = _run(monkeypatch, {"v2_setup": {}})
    assert out["ok"] is False and out["error"] == "NO_PERSISTED_TEAM"
    assert calls == [] and store.updates == []


def test_it_applies_the_fix_to_the_persisted_intake(monkeypatch):
    sess = {_INTAKE_SPEC_KEY: {"intake": {"output": []}},
            "v2_setup": {"input_slots": ["s"], "expected_slot": "e", "columns": []}}
    out, calls, _store = _run(monkeypatch, sess)
    assert calls == [({"output": []}, "c1",
                      {"params": {"k": 1}, "tenant_id": "t1", "locale": "vi"})]
    # an engine ``ok: False`` envelope is forwarded verbatim, nothing persisted
    assert out == {"ok": False, "error": "X"}
