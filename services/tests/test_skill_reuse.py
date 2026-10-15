"""Tests for the skill-reuse builder (spec teams-new-skill-reuse).

Two layers:
  * PURE helpers (resolve_scope / _extract_recording_id / _candidate_from_step) —
    no store, run anywhere.
  * ``list_reusable_skills`` against the REAL migrated Postgres (``pg_store``) — seeds
    activated workflows and asserts skill_type + scope filtering (no SQLite, no mock,
    per rules.md §5).
"""
from __future__ import annotations

import pytest

from services.runtime.ai.skill_reuse import (
    resolve_scope,
    list_reusable_skills,
    _candidate_from_step,
    _extract_recording_id,
)


# ── Pure helpers ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,expected", [
    ("platform", "platform"),
    ("tenant", "tenant"),
    ("user", "user"),
    ("PLATFORM", "platform"),
    (" tenant ", "tenant"),
    (None, "tenant"),
    ("", "tenant"),
    ("global", "tenant"),  # legacy literal no longer valid → falls back to tenant
    ("bogus", "tenant"),
])
def test_resolve_scope(raw, expected):
    assert resolve_scope(raw) == expected


def test_extract_recording_id_real():
    ops = [
        {"kind": "fetch", "params": {"source": "recording", "recording_id": "rec_abc123"}},
    ]
    assert _extract_recording_id(ops) == "rec_abc123"


def test_extract_recording_id_pending_is_none():
    ops = [{"kind": "fetch", "params": {"source": "recording", "recording_id": "rec_pending_x"}}]
    assert _extract_recording_id(ops) is None


def test_extract_recording_id_no_recording_op():
    ops = [{"kind": "fetch", "params": {"source": "upload"}}, {"kind": "transform", "params": {}}]
    assert _extract_recording_id(ops) is None


def test_candidate_from_step_skips_specless():
    # No skill_spec → skipped (EH-2).
    assert _candidate_from_step({"id": "s1", "config": {}}, {"id": "wf1"}) is None
    # skill_spec with empty operations → skipped.
    assert _candidate_from_step(
        {"id": "s1", "config": {"skill_spec": {"skill_id": "a", "operations": []}}},
        {"id": "wf1"},
    ) is None


def test_candidate_from_step_full():
    step = {
        "id": "node-1",
        "title": "Fallback title",
        "config": {"skill_spec": {
            "skill_id": "an_phet",
            "name": "An Phết",
            "skill_type": "fetch",
            "mission": "Tải file từ report.frt.vn",
            "operations": [
                {"kind": "fetch", "params": {"source": "recording", "recording_id": "rec_1"}},
                {"kind": "transform", "params": {}},
            ],
        }},
    }
    cand = _candidate_from_step(step, {"id": "wf_9", "name": "Đối soát CQT"})
    assert cand is not None
    assert cand["reuse_id"] == "wf_9::an_phet"
    assert cand["display_name"] == "An Phết"
    assert cand["skill_type"] == "fetch"
    assert cand["op_count"] == 2
    assert cand["has_recording"] is True
    assert cand["recording_id"] == "rec_1"
    assert cand["source_workflow"] == {"id": "wf_9", "name": "Đối soát CQT"}


# ── list_reusable_skills on real Postgres ────────────────────────────────────

def _seed_workflow(store, *, wf_id, name, tenant_id, created_by, steps):
    definition = {"steps": steps}
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, version, domain, owner_role, definition_json, "
            "status, created_by, tenant_id) VALUES (?, ?, '1.0.0', '', '', ?, 'published', ?, ?)",
            (wf_id, name, store._json(definition), created_by, tenant_id),
        )


def _fetch_step(skill_id, name, skill_type, recording_id=None):
    params = {"source": "recording", "recording_id": recording_id} if recording_id else {"source": "upload"}
    return {
        "id": skill_id,
        "title": name,
        "config": {"skill_spec": {
            "skill_id": skill_id, "name": name, "skill_type": skill_type,
            "mission": f"{name} mission",
            "operations": [{"kind": "fetch", "params": params}],
        }},
    }


def test_list_reusable_skills_skill_type_and_scope(pg_store):
    store = pg_store
    _seed_workflow(
        store, wf_id="wf_a", name="WF A", tenant_id="t1", created_by="alice",
        steps=[
            _fetch_step("an_phet", "An Phết", "fetch", recording_id="rec_1"),
            {"id": "an_soan", "title": "An Soạn", "config": {"skill_spec": {
                "skill_id": "an_soan", "name": "An Soạn", "skill_type": "transform",
                "mission": "x", "operations": [{"kind": "transform", "params": {}}]}}},
        ],
    )
    _seed_workflow(
        store, wf_id="wf_b", name="WF B", tenant_id="t2", created_by="bob",
        steps=[_fetch_step("an_tai", "An Tải", "fetch", recording_id="rec_2")],
    )

    # tenant scope: alice@t1 only sees t1's fetch skill (not t2's).
    got = list_reusable_skills(store, skill_type="fetch", scope="tenant", tenant_id="t1", username="alice")
    ids = {c["reuse_id"] for c in got}
    assert ids == {"wf_a::an_phet"}
    assert got[0]["has_recording"] is True

    # skill_type filter: transform card sees only the transform skill.
    got_t = list_reusable_skills(store, skill_type="transform", scope="tenant", tenant_id="t1", username="alice")
    assert {c["reuse_id"] for c in got_t} == {"wf_a::an_soan"}

    # platform scope: sees both tenants' fetch skills.
    got_g = list_reusable_skills(store, skill_type="fetch", scope="platform", tenant_id="t1", username="alice")
    assert {c["reuse_id"] for c in got_g} == {"wf_a::an_phet", "wf_b::an_tai"}

    # user scope: bob sees only workflows he created.
    got_u = list_reusable_skills(store, skill_type="fetch", scope="user", tenant_id="t2", username="bob")
    assert {c["reuse_id"] for c in got_u} == {"wf_b::an_tai"}
    got_u_alice = list_reusable_skills(store, skill_type="fetch", scope="user", tenant_id="t1", username="alice")
    assert {c["reuse_id"] for c in got_u_alice} == {"wf_a::an_phet"}


def test_list_reusable_skills_query_filter(pg_store):
    store = pg_store
    _seed_workflow(
        store, wf_id="wf_q", name="Recon", tenant_id="t1", created_by="alice",
        steps=[
            _fetch_step("an_phet", "An Phết", "fetch", recording_id="rec_1"),
            _fetch_step("an_tai", "An Tải", "fetch", recording_id="rec_2"),
        ],
    )
    got = list_reusable_skills(store, skill_type="fetch", scope="tenant", tenant_id="t1", username="alice", query="Phết")
    assert {c["reuse_id"] for c in got} == {"wf_q::an_phet"}
