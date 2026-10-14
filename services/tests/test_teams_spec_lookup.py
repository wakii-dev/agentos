"""find_agent_spec must resolve a spec whose agent_id is the SLUG of a hyphenated
proposal id (e.g. composer emits ``agent-01`` → spec is ``agent_01``). Regression:
a team whose composer produced hyphenated ids reported "Spec not found" on every
agent because the spec agent_id (schema-slugged) never matched the raw lookup id.
"""
from __future__ import annotations

from services.api._teams_spec import find_agent_spec


def _sess_with_spec(spec_agent_id: str) -> dict:
    return {
        "agent_specs": [{"agent_id": spec_agent_id, "name": "An Bảo", "version": 1}],
        "team_proposal": {"agents": [{"id": "agent-01", "name": "An Bảo"}]},
    }


def test_find_spec_by_raw_id():
    sess = _sess_with_spec("agent_01")
    assert find_agent_spec(sess, "agent_01") is not None


def test_find_spec_by_hyphenated_proposal_id_matches_slugged_spec():
    # UI looks up by the raw proposal id "agent-01"; the spec is stored as "agent_01".
    sess = _sess_with_spec("agent_01")
    spec = find_agent_spec(sess, "agent-01")
    assert spec is not None and spec["agent_id"] == "agent_01"


def test_find_spec_in_embedded_card_is_also_slug_tolerant():
    sess = {
        "agent_specs": [],
        "team_proposal": {"agents": [
            {"id": "agent-02", "name": "An Hà", "agent_spec": {"agent_id": "agent_02", "version": 1}},
        ]},
    }
    assert find_agent_spec(sess, "agent-02") is not None


def test_unknown_agent_returns_none():
    assert find_agent_spec(_sess_with_spec("agent_01"), "agent-99") is None


# ── chat-edit (_find_spec) is slug-tolerant ──────────────────────────────────
def test_find_spec_for_directive_matches_hyphenated_id():
    from services.api.routes_teams_directives import _find_spec
    specs = [{"agent_id": "agent_01", "name": "An Bảo", "version": 1}]
    # UI sends the raw proposal id; the spec is slugged
    assert _find_spec(specs, "agent-01") is not None
    assert _find_spec(specs, "agent_01") is not None
    assert _find_spec(specs, "agent-99") is None


# ── form Save (prepare_spec_edit) writes the CANONICAL slug id ────────────────
def _valid_spec(agent_id: str) -> dict:
    return {
        "agent_id": agent_id, "name": "An Bảo", "archetype": "transform", "version": 1,
        "inputs": [{"name": "src", "type": "table"}],
        "outputs": [{"name": "out", "type": "table"}],
        "operations": [{"id": "op0", "kind": "transform", "input_ref": "src",
                        "params": {"rules": [{"type": "dedupe"}]}}],
        "acceptance_criteria": [{"id": "AC-schema", "kind": "output_schema", "expect": "ok"}],
        "provenance": {"source_br": []},
    }


def test_prepare_spec_edit_hyphen_id_saves_with_canonical_slug():
    from services.api._teams_spec import prepare_spec_edit
    # Existing spec is stored under the slug "agent_01"; the PATCH path id is the
    # raw "agent-01". Assigning the raw id would fail the schema pattern — the edit
    # must reuse the canonical slug so Save succeeds and replaces the right spec.
    sess = {
        "agent_specs": [_valid_spec("agent_01")],
        "team_proposal": {"agents": [{"id": "agent-01", "name": "An Bảo"}]},
    }
    out = prepare_spec_edit(sess, "agent-01", _valid_spec("ignored-client-id"))
    assert out["status"] == "ok", out
    assert out["spec"]["agent_id"] == "agent_01"   # canonical, not raw "agent-01"
    assert out["version"] == 2                       # bumped from prior
    # replaced in place (no duplicate appended)
    ids = [s["agent_id"] for s in out["agent_specs"]]
    assert ids == ["agent_01"], ids
