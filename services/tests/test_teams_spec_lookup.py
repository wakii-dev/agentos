"""find_skill_spec must resolve a spec whose skill_id is the SLUG of a hyphenated
proposal id (e.g. composer emits ``worker-01`` → spec is ``worker_01``). Regression:
a team whose composer produced hyphenated ids reported "Spec not found" on every
worker because the spec skill_id (schema-slugged) never matched the raw lookup id.
"""
from __future__ import annotations

from services.api._teams_spec import find_skill_spec


def _sess_with_spec(spec_worker_id: str) -> dict:
    return {
        "skill_specs": [{"skill_id": spec_worker_id, "name": "An Bảo", "version": 1}],
        "team_proposal": {"skills": [{"id": "worker-01", "name": "An Bảo"}]},
    }


def test_find_spec_by_raw_id():
    sess = _sess_with_spec("worker_01")
    assert find_skill_spec(sess, "worker_01") is not None


def test_find_spec_by_hyphenated_proposal_id_matches_slugged_spec():
    # UI looks up by the raw proposal id "worker-01"; the spec is stored as "worker_01".
    sess = _sess_with_spec("worker_01")
    spec = find_skill_spec(sess, "worker-01")
    assert spec is not None and spec["skill_id"] == "worker_01"


def test_find_spec_in_embedded_card_is_also_slug_tolerant():
    sess = {
        "skill_specs": [],
        "team_proposal": {"skills": [
            {"id": "worker-02", "name": "An Hà", "skill_spec": {"skill_id": "worker_02", "version": 1}},
        ]},
    }
    assert find_skill_spec(sess, "worker-02") is not None


def test_unknown_worker_returns_none():
    assert find_skill_spec(_sess_with_spec("worker_01"), "worker-99") is None


# ── chat-edit (_find_spec) is slug-tolerant ──────────────────────────────────
def test_find_spec_for_directive_matches_hyphenated_id():
    from services.api.routes_teams_directives import _find_spec
    specs = [{"skill_id": "worker_01", "name": "An Bảo", "version": 1}]
    # UI sends the raw proposal id; the spec is slugged
    assert _find_spec(specs, "worker-01") is not None
    assert _find_spec(specs, "worker_01") is not None
    assert _find_spec(specs, "worker-99") is None


# ── form Save (prepare_spec_edit) writes the CANONICAL slug id ────────────────
def _valid_spec(skill_id: str) -> dict:
    return {
        "skill_id": skill_id, "name": "An Bảo", "skill_type": "transform", "version": 1,
        "inputs": [{"name": "src", "type": "table"}],
        "outputs": [{"name": "out", "type": "table"}],
        "operations": [{"id": "op0", "kind": "transform", "input_ref": "src",
                        "params": {"rules": [{"type": "dedupe"}]}}],
        "acceptance_criteria": [{"id": "AC-schema", "kind": "output_schema", "expect": "ok"}],
        "provenance": {"source_br": []},
    }


def test_prepare_spec_edit_hyphen_id_saves_with_canonical_slug():
    from services.api._teams_spec import prepare_spec_edit
    # Existing spec is stored under the slug "worker_01"; the PATCH path id is the
    # raw "worker-01". Assigning the raw id would fail the schema pattern — the edit
    # must reuse the canonical slug so Save succeeds and replaces the right spec.
    sess = {
        "skill_specs": [_valid_spec("worker_01")],
        "team_proposal": {"skills": [{"id": "worker-01", "name": "An Bảo"}]},
    }
    out = prepare_spec_edit(sess, "worker-01", _valid_spec("ignored-client-id"))
    assert out["status"] == "ok", out
    assert out["spec"]["skill_id"] == "worker_01"   # canonical, not raw "worker-01"
    assert out["version"] == 2                       # bumped from prior
    # replaced in place (no duplicate appended)
    ids = [s["skill_id"] for s in out["skill_specs"]]
    assert ids == ["worker_01"], ids
