"""Stage 3C: pre-flight session liveness check (R-09)."""
from __future__ import annotations

import time

import jwt as pyjwt

from services.runtime.session_preflight import (
    collect_session_keys, check_liveness, collect_session_capabilities,
    derive_required_sessions, required_sessions_for_inputs,
)


def test_collect_session_capabilities_maps_fetch_fields():
    inputs = {
        "cqt_session_key": "sess_cqt",
        "cqt_session_keys": ["sess_cqt2", ""],
        "bi_session_key": "sess_bi",
        "einvoice_session_key": "sess_einv",
        "auth_key": "sess_recording",  # NOT a fetch field → excluded
    }
    assert collect_session_capabilities(inputs) == {
        "sess_cqt": "fetch.cqt",
        "sess_cqt2": "fetch.cqt",
        "sess_bi": "fetch.bi",
        "sess_einv": "fetch.einvoice",
    }


def test_collect_session_capabilities_recurses_defn():
    defn = {"steps": [{"inputs": {"bi_session_key": "sess_bi"}}]}
    assert collect_session_capabilities({}, defn) == {"sess_bi": "fetch.bi"}


def test_collect_session_capabilities_empty():
    assert collect_session_capabilities({"url": "x", "count": 3}) == {}


def test_collect_keys_from_inputs_and_defn():
    inputs = {"cqt_session_key": "sess_A", "nested": {"session_ref": "sess_B"},
              "bi_session_keys": ["sess_C", ""]}
    defn = {"steps": [{"id": "s1", "config": {"auth_key": "sess_D"}},
                      {"id": "s2", "inputs": {"einvoice_session_key": "sess_E"}}]}
    keys = collect_session_keys(inputs, defn)
    assert keys == {"sess_A", "sess_B", "sess_C", "sess_D", "sess_E"}


def test_collect_keys_ignores_non_session_fields():
    assert collect_session_keys({"url": "https://x", "count": 3}) == set()


# ── derive_required_sessions (workflow detail → run-new gating) ──────────────

def test_derive_required_sessions_tax_recon_templates():
    """A tax-recon-style definition declares cqt/bi/einvoice session-key fields as
    TEMPLATE inputs (``${...}``). Derivation matches on the FIELD NAME (not a
    concrete value) → all three canonical source_systems, deduped."""
    defn = {
        "steps": [
            {"id": "fetch_cqt", "inputs": {
                "cqt_session_key": "${cqt_session_key || session_key}",
                "cqt_session_keys": "${cqt_session_keys}",
            }},
            {"id": "fetch_bi", "inputs": {"bi_session_key": "${bi_session_key}"}},
            {"id": "fetch_einv", "inputs": {"einvoice_session_key": "${einvoice_session_key}"}},
        ]
    }
    got = derive_required_sessions(defn)
    assert {s["source_system"] for s in got} == {"cqt_portal", "bi_report", "einvoice"}
    # Deduped: cqt scalar + list collapse to a single cqt_portal entry.
    assert len(got) == 3
    assert all(set(s.keys()) == {"source_system"} for s in got)


def test_derive_required_sessions_node_graph_none():
    """A generic team-built node-graph (nodes/edges, no session-key fields) → []
    so the run-new page does NOT gate it on portal sessions."""
    defn = {
        "nodes": [
            {"id": "n1", "type": "worker", "config": {"capability_id": "summarize"}},
            {"id": "n2", "type": "tool", "config": {"url": "https://x", "count": 3}},
        ],
        "edges": [{"from": "n1", "to": "n2"}],
    }
    assert derive_required_sessions(defn) == []


def test_derive_required_sessions_concrete_value_also_matches():
    """Field-name match is value-agnostic: a concrete vault key counts too."""
    assert derive_required_sessions({"cqt_session_key": "sess_live_123"}) == [
        {"source_system": "cqt_portal"}
    ]


def test_derive_required_sessions_partial_subset():
    """A workflow declaring ONLY bi → exactly [{bi_report}] (not the full trio),
    so the run-new page gates on bi alone and never demands cqt/einvoice logins."""
    defn = {"steps": [{"id": "bi", "inputs": {"bi_session_key": "${bi_session_key}"}}]}
    assert derive_required_sessions(defn) == [{"source_system": "bi_report"}]


def test_derive_required_sessions_ignores_unrelated_keys():
    """Lookalike keys (session_id correlation id, auth_key recording ref) must NOT
    false-match a portal source_system."""
    defn = {"steps": [{"session_id": "corr-123", "auth_key": "rec-key",
                       "config": {"session_token": "x"}}]}
    assert derive_required_sessions(defn) == []


def test_derive_required_sessions_empty_and_nonmapping():
    assert derive_required_sessions({}) == []
    assert derive_required_sessions(None) == []
    assert derive_required_sessions("raw-string") == []  # non-dict/list scalar → []
    assert derive_required_sessions([1, "x", None]) == []  # list of non-dicts → []
    assert derive_required_sessions({"session_ref": "x", "auth_key": "y"}) == []  # not portal fields


# ── issue #8 Defect B: capability/activity is the PRIMARY (authoritative) signal ──

def test_derive_required_sessions_by_capability_with_generic_key():
    """A step declaring ``capability: fetch.cqt`` whose session-key input is the
    GENERIC templated ``${session_key}`` (not a typed ``cqt_session_key``) must
    STILL be detected — the field-name fallback can't see it, the capability can.
    This is the exact 'said not needed but is needed' silent-failure case."""
    defn = {"steps": [
        {"id": "fetch", "capability": "fetch.cqt",
         "inputs": {"session_key": "${session_key}"}},
    ]}
    assert derive_required_sessions(defn) == [{"source_system": "cqt_portal"}]


def test_derive_required_sessions_by_capability_id_field():
    """Team node-graphs use ``capability_id`` (not ``capability``) — both resolve."""
    defn = {"nodes": [
        {"id": "n1", "type": "worker", "config": {"capability_id": "fetch.bi"},
         "inputs": {"session_ref": "${session_ref}"}},
    ]}
    assert derive_required_sessions(defn) == [{"source_system": "bi_report"}]


def test_derive_required_sessions_by_activity_name():
    """A v1-style step naming only the bound ``activity`` (no explicit capability)
    resolves via the activity→capability map. fetch_einvoice_sources → einvoice."""
    defn = {"steps": [{"id": "e", "activity": "fetch_einvoice_sources",
                       "inputs": {"auth_key": "${auth_key}"}}]}
    assert derive_required_sessions(defn) == [{"source_system": "einvoice"}]


def test_derive_required_sessions_capability_all_three():
    """All three fetch capabilities with templated generic keys → full set, deduped."""
    defn = {"steps": [
        {"capability": "fetch.cqt", "inputs": {"session_key": "${session_key}"}},
        {"capability": "fetch.bi", "inputs": {"session_key": "${session_key}"}},
        {"capability": "fetch.einvoice", "inputs": {"session_key": "${session_key}"}},
    ]}
    got = derive_required_sessions(defn)
    assert {s["source_system"] for s in got} == {"cqt_portal", "bi_report", "einvoice"}
    assert len(got) == 3


def test_derive_required_sessions_generic_capability_no_session_gate():
    """A generic team workflow whose only capability is NON-fetch (e.g. summarize)
    and which carries a bare ``auth_key``/``session_ref`` MUST still → [] (no
    over-gating; those generic fields belong to recording replay)."""
    defn = {
        "nodes": [
            {"id": "n1", "type": "worker", "config": {"capability_id": "summarize"},
             "inputs": {"session_ref": "rec-key", "auth_key": "rec-key-2"}},
            {"id": "n2", "type": "tool", "config": {"url": "https://x"}},
        ],
        "edges": [{"from": "n1", "to": "n2"}],
    }
    assert derive_required_sessions(defn) == []


def test_derive_required_sessions_real_templates_full_set():
    """Regression guard against the SHIPPED templates: BOTH v1 (activity-only) and
    v2 (explicit capability) tax-recon templates yield the full cqt/bi/einvoice
    set. A generic DMSP-style node-graph yields []."""
    import json
    from pathlib import Path
    tpl_dir = Path(__file__).resolve().parent.parent.parent / "templates"
    for name in ("finance.tax_reconciliation.v1.json",
                 "finance.tax_reconciliation.v2.json"):
        defn = json.loads((tpl_dir / name).read_text(encoding="utf-8"))
        got = {s["source_system"] for s in derive_required_sessions(defn)}
        assert got == {"cqt_portal", "bi_report", "einvoice"}, f"{name} → {got}"

    # Generic node-graph (no fetch capability, no typed session field) → [].
    generic = {
        "nodes": [{"id": "n1", "type": "worker",
                   "config": {"capability_id": "summarize"}}],
        "edges": [],
    }
    assert derive_required_sessions(generic) == []


# ── required_sessions_for_inputs (GUARD-AWARE run-start gate) ─────────────────

def test_required_sessions_for_inputs_guarded_upload_mode_empty():
    """Issue #8 P0: a fetch step guarded by ``live_mode == true`` contributes NO
    required session in upload mode (live_mode false / absent) — it auto-skips at
    runtime. This is what stops the gate over-firing a 409 on the DEFAULT path."""
    defn = {"steps": [
        {"id": "fetch_cqt", "capability": "fetch.cqt", "guard": "live_mode == true",
         "inputs": {"cqt_session_key": "${cqt_session_key || session_key}"}},
    ]}
    assert required_sessions_for_inputs(defn, {"live_mode": False}) == []
    assert required_sessions_for_inputs(defn, {}) == []


def test_required_sessions_for_inputs_guarded_live_mode_gates():
    """Counterpart: the SAME guarded step in live mode contributes its portal."""
    defn = {"steps": [
        {"id": "fetch_cqt", "capability": "fetch.cqt", "guard": "live_mode == true",
         "inputs": {"cqt_session_key": "${cqt_session_key || session_key}"}},
    ]}
    assert required_sessions_for_inputs(defn, {"live_mode": True}) == [
        {"source_system": "cqt_portal"}]


def test_required_sessions_for_inputs_unguarded_always_gates():
    """A fetch step with NO guard gates regardless of live_mode (it always runs)."""
    defn = {"steps": [{"id": "f", "capability": "fetch.bi", "inputs": {}}]}
    assert required_sessions_for_inputs(defn, {"live_mode": False}) == [
        {"source_system": "bi_report"}]


def test_required_sessions_for_inputs_real_templates_upload_vs_live():
    """SHIPPED tax-recon templates (both v1 activity-only + v2 explicit capability):
    upload mode → [] (every fetch step guarded by live_mode==true auto-skips);
    live mode → full cqt/bi/einvoice set (preserved)."""
    import json
    from pathlib import Path
    tpl_dir = Path(__file__).resolve().parent.parent.parent / "templates"
    for name in ("finance.tax_reconciliation.v1.json",
                 "finance.tax_reconciliation.v2.json"):
        defn = json.loads((tpl_dir / name).read_text(encoding="utf-8"))
        assert required_sessions_for_inputs(defn, {"live_mode": False}) == [], name
        assert required_sessions_for_inputs(defn, {}) == [], name
        live = {s["source_system"]
                for s in required_sessions_for_inputs(defn, {"live_mode": True})}
        assert live == {"cqt_portal", "bi_report", "einvoice"}, f"{name} → {live}"


def test_required_sessions_for_inputs_generic_graph_empty():
    """No over-gating: a generic node-graph stays [] in any mode."""
    generic = {"nodes": [{"id": "n1", "type": "worker",
                          "config": {"capability_id": "summarize"}}], "edges": []}
    assert required_sessions_for_inputs(generic, {"live_mode": True}) == []
    assert required_sessions_for_inputs(generic, {"live_mode": False}) == []


class _FakeVault:
    def __init__(self, metas: dict):
        self._metas = metas

    def _read_meta(self, key, tenant_id=None):
        return self._metas.get(key)


def test_check_liveness_classifies_dead():
    now = time.time()
    vault = _FakeVault({
        "live": {"actor": "u", "status": "captured", "expires_at": now + 3600, "revoked": False},
        "expired": {"actor": "u", "status": "captured", "expires_at": now - 10, "revoked": False},
        "revoked": {"actor": "u", "status": "captured", "expires_at": now + 3600, "revoked": True},
        "uncaptured": {"actor": "u", "status": "active", "expires_at": None, "revoked": False},
        # "missing" intentionally absent
    })
    dead = check_liveness(vault, {"live", "expired", "revoked", "uncaptured", "missing"})
    by_key = {d["session_key"]: d["reason"] for d in dead}
    assert "live" not in by_key
    assert by_key == {
        "expired": "expired",
        "revoked": "revoked",
        "uncaptured": "not_captured",
        "missing": "missing",
    }


def test_check_liveness_all_live_returns_empty():
    now = time.time()
    vault = _FakeVault({"a": {"actor": "u", "status": "captured", "expires_at": now + 99, "revoked": False}})
    assert check_liveness(vault, {"a"}) == []


# ── _jwt_ttl_seconds (Q4: TTL derived from captured token exp) ───────────────

def _mint(exp: int | None) -> str:
    claims = {"sub": "u"}
    if exp is not None:
        claims["exp"] = exp
    return pyjwt.encode(claims, "test-secret-key-for-unit-tests-only-32b", algorithm="HS256")


def test_jwt_ttl_future_exp_returns_positive():
    from services.api.routes_sessions import _jwt_ttl_seconds
    tok = _mint(int(time.time()) + 3600)
    ttl = _jwt_ttl_seconds({"jwt": tok})
    assert ttl is not None and 3500 < ttl <= 3600


def test_jwt_ttl_past_exp_returns_one():
    from services.api.routes_sessions import _jwt_ttl_seconds
    assert _jwt_ttl_seconds({"jwt": _mint(int(time.time()) - 10)}) == 1


def test_jwt_ttl_no_exp_returns_none():
    from services.api.routes_sessions import _jwt_ttl_seconds
    assert _jwt_ttl_seconds({"jwt": _mint(None)}) is None


def test_jwt_ttl_non_jwt_cookie_skipped():
    from services.api.routes_sessions import _jwt_ttl_seconds
    # A cookie value with 2 dots that is NOT a JWT (e.g. a CSRF token) → skipped.
    assert _jwt_ttl_seconds({"cookies": [{"name": "csrf", "value": "a.b.c"}]}) is None


def test_jwt_ttl_picks_jwt_from_cookie_value():
    from services.api.routes_sessions import _jwt_ttl_seconds
    tok = _mint(int(time.time()) + 1200)
    ttl = _jwt_ttl_seconds({"cookies": [{"name": "csrf", "value": "x.y"},
                                        {"name": "access", "value": tok}]})
    assert ttl is not None and 1100 < ttl <= 1200


def test_jwt_ttl_non_dict_returns_none():
    from services.api.routes_sessions import _jwt_ttl_seconds
    assert _jwt_ttl_seconds([{"name": "x", "value": "y"}]) is None
    assert _jwt_ttl_seconds("raw-string") is None


def test_jwt_ttl_picks_longest_lived_token():
    """Regression: a short access token listed first must NOT cut the vault TTL when
    a longer-lived session cookie is also captured. Pick the MAX exp, not the first —
    otherwise a session captured at 08:00 reads as expired ~1h later."""
    from services.api.routes_sessions import _jwt_ttl_seconds
    now = int(time.time())
    short = _mint(now + 600)        # 10-min access token (FIRST in the list)
    long_lived = _mint(now + 8 * 3600)  # 8-hour session cookie
    ttl = _jwt_ttl_seconds({"cookies": [
        {"name": "access", "value": short},
        {"name": "session", "value": long_lived},
    ]})
    assert ttl is not None and ttl > 7 * 3600  # took the 8h token, not the 10-min one


def test_jwt_ttl_caps_absurd_exp():
    """A token claiming an unreasonable lifetime is capped at 7 days."""
    from services.api.routes_sessions import _jwt_ttl_seconds
    ttl = _jwt_ttl_seconds({"jwt": _mint(int(time.time()) + 400 * 24 * 3600)})
    assert ttl == 7 * 24 * 3600
