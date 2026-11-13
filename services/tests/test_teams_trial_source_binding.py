"""Canonical portal propagation from taught fetch recordings to dataset sinks."""
from __future__ import annotations

from contextlib import nullcontext

import pytest

from services.api._teams_trial_binding import bind_recording_sources_into_graph
from services.api._teams_contract import _build_definition_for_validation


def _fetch_card(skill_id: str, recording_id: str) -> dict:
    return {
        "id": skill_id,
        "skill_spec": {
            "operations": [{
                "kind": "fetch",
                "params": {
                    "source": "recording", "access_method": "browser_recording",
                    "recording_id": recording_id,
                },
            }],
        },
    }


class _SourceStore:
    def __init__(self, sources: dict[str, str]):
        self.sources = sources
        self.lookups: list[tuple] = []

    def _conn(self):
        return nullcontext(object())

    def _fetchone(self, _connection, sql, params):
        self.lookups.append(params)
        assert "ar.tenant_id = ?" in sql
        assert "s.tenant_id = ?" in sql
        recording_id, recording_tenant, session_tenant = params
        assert recording_tenant == session_tenant
        source = self.sources.get(recording_id)
        return {"source_system": source} if source else None


def test_recording_source_system_is_bound_to_direct_dataset_sink():
    team = {"skills": [
        _fetch_card("fetch_orders", "rec_orders"),
        {"id": "dataset_sink_0", "config_draft": {"portal": "Tên hiển thị"}},
    ]}
    graph = {
        "nodes": [
            {"id": "fetch_orders", "data": {}},
            {"id": "dataset_sink_0", "type": "dataset_sink", "data": {
                "stepType": "dataset_sink", "config": {"portal": "Tên hiển thị"},
            }},
        ],
        "edges": [{"source": "fetch_orders", "target": "dataset_sink_0"}],
    }
    store = _SourceStore({"rec_orders": "portal_orders"})

    bind_recording_sources_into_graph(team, graph, store=store, tenant_id="tenant-a")

    assert graph["nodes"][1]["data"]["config"]["portal"] == "portal_orders"
    assert team["skills"][1]["config_draft"]["portal"] == "portal_orders"
    assert store.lookups == [("rec_orders", "tenant-a", "tenant-a")]


def test_ambiguous_recording_sources_do_not_guess_dataset_portal():
    team = {"skills": [
        _fetch_card("fetch_a", "rec_a"),
        _fetch_card("fetch_b", "rec_b"),
        {"id": "dataset_sink_0", "config_draft": {"portal": "original"}},
    ]}
    graph = {
        "nodes": [
            {"id": "fetch_a", "data": {}},
            {"id": "fetch_b", "data": {}},
            {"id": "dataset_sink_0", "data": {
                "_activity": "dataset_store", "config": {"portal": "original"},
            }},
        ],
        "edges": [
            {"source": "fetch_a", "target": "dataset_sink_0"},
            {"source": "fetch_b", "target": "dataset_sink_0"},
        ],
    }

    bind_recording_sources_into_graph(
        team, graph,
        store=_SourceStore({"rec_a": "portal_a", "rec_b": "portal_b"}),
        tenant_id="tenant-a",
    )

    assert graph["nodes"][2]["data"]["config"]["portal"] == "original"
    assert team["skills"][2]["config_draft"]["portal"] == "original"


def test_two_fetches_on_same_portal_are_still_ambiguous():
    team = {"skills": [
        _fetch_card("fetch_a", "rec_a"),
        _fetch_card("fetch_b", "rec_b"),
        {"id": "dataset_sink_0", "config_draft": {"portal": "original"}},
    ]}
    graph = {
        "nodes": [
            {"id": "fetch_a", "data": {}},
            {"id": "fetch_b", "data": {}},
            {"id": "dataset_sink_0", "data": {
                "_activity": "dataset_store", "config": {"portal": "original"},
            }},
        ],
        "edges": [
            {"source": "fetch_a", "target": "dataset_sink_0"},
            {"source": "fetch_b", "target": "dataset_sink_0"},
        ],
    }

    bind_recording_sources_into_graph(
        team, graph,
        store=_SourceStore({"rec_a": "portal_shared", "rec_b": "portal_shared"}),
        tenant_id="tenant-a",
    )

    assert graph["nodes"][2]["data"]["config"]["portal"] == "original"
    assert team["skills"][2]["config_draft"]["portal"] == "original"


def test_unresolved_second_fetch_keeps_sink_unchanged():
    team = {"skills": [
        _fetch_card("fetch_bound", "rec_bound"),
        _fetch_card("fetch_unbound", "rec_unbound"),
        {"id": "dataset_sink_0", "config_draft": {"portal": "original"}},
    ]}
    graph = {
        "nodes": [
            {"id": "fetch_bound", "data": {}},
            {"id": "fetch_unbound", "data": {}},
            {"id": "dataset_sink_0", "data": {
                "_activity": "dataset_store", "config": {"portal": "original"},
            }},
        ],
        "edges": [
            {"source": "fetch_bound", "target": "dataset_sink_0"},
            {"source": "fetch_unbound", "target": "dataset_sink_0"},
        ],
    }

    bind_recording_sources_into_graph(
        team, graph,
        store=_SourceStore({"rec_bound": "portal_bound"}),
        tenant_id="tenant-a",
    )

    assert graph["nodes"][2]["data"]["config"]["portal"] == "original"
    assert team["skills"][2]["config_draft"]["portal"] == "original"


def test_publish_boundary_rejects_ambiguous_recording_source():
    team = {"skills": [
        _fetch_card("fetch_a", "rec_a"),
        _fetch_card("fetch_b", "rec_b"),
    ]}
    graph = {
        "nodes": [
            {"id": "fetch_a", "data": {}},
            {"id": "fetch_b", "data": {}},
            {"id": "dataset_sink_0", "data": {
                "_activity": "dataset_store", "config": {"portal": "display"},
            }},
        ],
        "edges": [
            {"source": "fetch_a", "target": "dataset_sink_0"},
            {"source": "fetch_b", "target": "dataset_sink_0"},
        ],
    }

    with pytest.raises(ValueError, match="ambiguous"):
        bind_recording_sources_into_graph(
            team, graph,
            store=_SourceStore({"rec_a": "portal_a", "rec_b": "portal_b"}),
            tenant_id="tenant-a", require_complete=True,
        )


def test_publish_boundary_rejects_recording_without_canonical_source():
    team = {"skills": [_fetch_card("fetch_a", "rec_a")]}
    graph = {
        "nodes": [
            {"id": "fetch_a", "data": {}},
            {"id": "dataset_sink_0", "data": {
                "_activity": "dataset_store", "config": {"portal": "display"},
            }},
        ],
        "edges": [{"source": "fetch_a", "target": "dataset_sink_0"}],
    }

    with pytest.raises(ValueError, match="unresolved"):
        bind_recording_sources_into_graph(
            team, graph, store=_SourceStore({}), tenant_id="tenant-a",
            require_complete=True,
        )


def test_publish_boundary_rejects_untaught_recording_source():
    team = {"skills": [_fetch_card("fetch_a", "rec_pending_fetch_a")]}
    graph = {
        "nodes": [
            {"id": "fetch_a", "data": {}},
            {"id": "dataset_sink_0", "data": {
                "_activity": "dataset_store", "config": {"portal": "display"},
            }},
        ],
        "edges": [{"source": "fetch_a", "target": "dataset_sink_0"}],
    }

    with pytest.raises(ValueError, match="unresolved"):
        bind_recording_sources_into_graph(
            team, graph, store=_SourceStore({}), tenant_id="tenant-a",
            require_complete=True,
        )


def test_definition_boundary_binds_canonical_source_before_compile(monkeypatch):
    graph = {
        "nodes": [{"id": "dataset_sink_0", "data": {
            "_activity": "dataset_store", "activity_backed": True,
            "config": {"portal": "Display label"},
        }}],
        "edges": [],
    }
    observed: dict = {}

    def _bind(_team, candidate_graph, **kwargs):
        assert kwargs["tenant_id"] == "tenant-a"
        assert kwargs["team_session_id"] == "ts-a"
        assert kwargs["require_source_binding"] is True
        candidate_graph["nodes"][0]["data"]["config"]["portal"] = "portal_a"

    def _build(candidate_graph, *_args, **_kwargs):
        observed["portal"] = candidate_graph["nodes"][0]["data"]["config"]["portal"]
        return {"steps": [{"id": "dataset_sink_0"}], "edges": []}

    monkeypatch.setattr(
        "services.api._teams_trial_binding.bind_recording_context", _bind,
    )
    monkeypatch.setattr(
        "services.runtime.ai.spec_workflow.build_workflow_definition", _build,
    )

    definition, issues = _build_definition_for_validation({
        "session_id": "ts-a", "name": "Team", "current_graph": graph,
        "team_proposal": {"skills": []}, "skill_specs": [],
    }, "tenant-a", source_store=object())

    assert issues == []
    assert definition is not None
    assert observed["portal"] == "portal_a"
