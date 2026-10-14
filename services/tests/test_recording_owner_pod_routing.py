"""Tests for owner-pod WS routing (spec recording-owner-pod-ws-routing).

Covers the two unit-testable seams of the root fix:
  * ``recording_live_store`` carries ``owner_pod`` through try_admit / set_routing /
    register and reads it back via get / get_with_freshness (the routing key the
    WS/stop/discard handlers read on a local miss).
  * ``_owner_proxy.is_proxied`` loop-guard marker parsing (one-hop guarantee).

The pod-to-pod WS/HTTP relay itself is exercised E2E on kind (replicas=3); here we
lock the data + decision seams that make the relay target correct.
"""
from __future__ import annotations

import pytest

from services.runtime import recording_live_store as live
from services.api._owner_proxy import is_proxied


def test_try_admit_stores_owner_pod(pg_store):
    ok = live.try_admit(
        pg_store, recording_id="rec_own1", session_id="sess_1", agent_id="a1",
        tenant_id="t1", owner="u1", kind="record", cap=5, owner_pod="10.0.0.5:8000",
    )
    assert ok is True
    row = live.get(pg_store, "rec_own1", tenant_id="t1")
    assert row is not None
    assert row["owner_pod"] == "10.0.0.5:8000"


def test_set_routing_preserves_owner_pod_when_none(pg_store):
    live.try_admit(
        pg_store, recording_id="rec_own2", session_id="s", agent_id="a", tenant_id="t1",
        owner="u", kind="record", cap=5, owner_pod="10.0.0.6:8000",
    )
    # A routing note without owner_pod must NOT clear the admission-time value.
    live.set_routing(pg_store, "rec_own2", pool_endpoint="ws://pool:80/", context_ref=None)
    row = live.get(pg_store, "rec_own2", tenant_id="t1")
    assert row["owner_pod"] == "10.0.0.6:8000"
    assert row["pool_endpoint"] == "ws://pool:80/"


def test_set_routing_updates_owner_pod_when_given(pg_store):
    live.try_admit(
        pg_store, recording_id="rec_own3", session_id="s", agent_id="a", tenant_id="t1",
        owner="u", kind="record", cap=5, owner_pod="10.0.0.7:8000",
    )
    live.set_routing(pg_store, "rec_own3", pool_endpoint="ws://pool:80/",
                     context_ref=None, owner_pod="10.0.0.8:8000")
    row = live.get(pg_store, "rec_own3", tenant_id="t1")
    assert row["owner_pod"] == "10.0.0.8:8000"


def test_get_with_freshness_exposes_owner_pod(pg_store):
    live.try_admit(
        pg_store, recording_id="rec_own4", session_id="s", agent_id="a", tenant_id="t1",
        owner="u", kind="record", cap=5, owner_pod="10.0.0.9:8000",
    )
    row = live.get_with_freshness(pg_store, "rec_own4", tenant_id="t1", idle_seconds=600)
    assert row is not None
    assert row["owner_pod"] == "10.0.0.9:8000"
    assert row["stale"] is False


def test_register_carries_owner_pod(pg_store):
    live.register(
        pg_store, recording_id="rec_own5", session_id="s", agent_id="a", tenant_id="t1",
        owner="u", kind="record", owner_pod="10.0.0.10:8000",
    )
    row = live.get(pg_store, "rec_own5", tenant_id="t1")
    assert row["owner_pod"] == "10.0.0.10:8000"


@pytest.mark.parametrize("value,expected", [
    ("1", True), ("true", True), ("True", True),
    (None, False), ("", False), ("0", False), ("false", False), ("x", False),
])
def test_is_proxied_marker(value, expected):
    assert is_proxied(value) is expected
