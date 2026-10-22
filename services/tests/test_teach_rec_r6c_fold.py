"""Golden round 6 · R6c — per-item device sources folded into ONE map by DATA only (spec
``teach-recorded-workflow-e2e`` R-2 / R-7, D-2; ADR map-step fan-out addendum 2026-10-22).
Generic synthetic fixtures (regional sales downloads), never name similarity.

Red when reverted (each checked by reverting the named piece):
* ``_device_map._plain_group_key`` declared keys in the address key → the same address
  with different declared keys folds (``test_same_address_other_declared_keys_*``);
* ``site_of`` normalisation → two spellings of one address stay two steps;
* ``rows_from_fixed`` (every differing fixed key) → two differing keys fall back to the
  name token and the rows lose the second value;
* ``fold_iterate_groups`` ``r:`` groups folding without ``plain`` → an accepted proposal on
  an ungrounded analysis keeps two steps;
* ``_bound_recording_fold.fold_proposals`` / its wiring in
  ``_teams_trial_binding.bind_recordings_into_proposal`` → no ``fold_proposals`` on the
  draft read;
* ``_teach_bound_fold.accept_map_folds`` refusal → an unknown recording id is accepted.
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.ai._bound_recording_fold import (
    MapFoldNotApplicable,
    fold_proposals,
    stamp_bound_recordings,
)
from services.runtime.ai._device_map import fold_iterate_groups, site_of
from services.runtime.ai.team_compose import compose_team_from_analysis

GROUNDED = {"version": 1, "period": None}
TENANT = "fptshop"
OUT = {"name": "Báo cáo kết quả", "type": "file", "role": "output", "format": "xlsx",
       "description": "File kết quả"}


def _dev(name: str, **extra) -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "device_recording",
            "description": f"Tải {name} trên máy", **extra}


def _analysis(sources: list[dict], **extra) -> dict:
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Tổng hợp doanh số",
            "data_sources": [*sources, OUT], "business_rules": [], "decision_points": [],
            "human_gates": [], "detailed_operations": [{"kind": "transform",
                                                        "description": "lọc"}], **extra}


def _compose(analysis: dict) -> dict:
    result = compose_team_from_analysis(analysis, name="Thử")
    assert result["ok"], result
    return result["data"]


def _types(data: dict) -> list[str]:
    return [n["type"] for n in data["current_graph"]["nodes"]]


def _regions(**extra) -> list[dict]:
    return [_dev("Doanh số vùng Bắc", fixed_params={"region": "N01", "channel": "web"}, **extra),
            _dev("Doanh số vùng Nam", fixed_params={"region": "S02", "channel": "web"}, **extra)]


def _map_card(data: dict) -> dict:
    return next(c for c in data["skills"] if c["config_draft"].get("param_set_proposal"))


# ── (2) compose time: structural equality of declared data ──────────────────


def test_same_address_same_declared_keys_fold_rows_from_the_differing_values():
    sources = _regions()
    sources[0]["target_url"] = "https://Sales.Example.test/report/"
    sources[1]["target_url"] = "https://sales.example.test:443/report"
    data = _compose(_analysis(sources, grounding=GROUNDED))
    assert _types(data).count("map") == 1 and _types(data).count("fetch") == 1
    card = _map_card(data)
    rows = card["config_draft"]["param_set_proposal"]["rows"]
    assert [r["values"] for r in rows] == [{"region": "N01"}, {"region": "S02"}]
    body = next(s for s in data["skill_specs"] if s["skill_id"] == card["id"])
    # The per-item field is the map's; the shared one stays fixed on the body.
    assert body["operations"][0]["params"]["dynamic_params"] == {"channel": "web"}


def test_same_address_other_declared_keys_is_not_one_recording():
    a = _dev("Doanh số vùng Bắc", target_url="https://sales.example.test/report",
             fixed_params={"region": "N01"})
    b = _dev("Tồn kho vùng Bắc", target_url="https://sales.example.test/report",
             fixed_params={"warehouse": "W1"})
    assert len(fold_iterate_groups([a, b], plain=True)) == 2


def test_word_named_items_without_any_shared_data_stay_two_steps():
    """Never name similarity: 'vùng Bắc' / 'vùng Nam' with no address, group or binding."""
    data = _compose(_analysis(_regions(), grounding=GROUNDED))
    assert _types(data).count("map") == 0 and _types(data).count("fetch") == 2


def test_every_differing_fixed_key_rides_in_each_row():
    sources = [_dev("Doanh số vùng Bắc", recording_group="sales",
                    fixed_params={"region": "N01", "branch": "B1"}),
               _dev("Doanh số vùng Nam", recording_group="sales",
                    fixed_params={"region": "S02", "branch": "B7"})]
    data = _compose(_analysis(sources, grounding=GROUNDED))
    card = _map_card(data)
    rows = card["config_draft"]["param_set_proposal"]["rows"]
    assert [r["values"] for r in rows] == [{"branch": "B1", "region": "N01"},
                                           {"branch": "B7", "region": "S02"}]
    assert [r["label"] for r in rows] == ["Doanh số vùng Bắc", "Doanh số vùng Nam"]
    iterate_params = {p["key"]: p["enum_values"] for p in card["config_draft"]["param_proposals"]
                      if p["mode"] == "iterate"}
    assert iterate_params == {"branch": ["B1", "B7"], "region": ["N01", "S02"]}


def test_site_of_is_structural():
    assert site_of("HTTPS://A.test:443/x/") == site_of("https://a.test/x") == "https://a.test/x"
    assert site_of("https://a.test/x") != site_of("https://a.test/y")
    assert site_of("ftp://a.test/x") == "" and site_of("không phải địa chỉ") == ""


# ── (1) bound to the SAME recording: a proposal, accepted explicitly ────────


def _bound(data: dict, rid: str = "rec_shared_1") -> dict[str, str]:
    return {c["id"]: rid for c in data["skills"]
            if c["config_draft"].get("access_method") == "device_recording"}


def test_two_steps_bound_to_one_recording_are_proposed_as_one_map():
    data = _compose(_analysis(_regions(), grounding=GROUNDED))
    [proposal] = fold_proposals(data["skills"], _bound(data))
    assert proposal["kind"] == "map_fold" and proposal["recording_id"] == "rec_shared_1"
    assert proposal["step_ids"] == ["doanh_so_vung_bac", "doanh_so_vung_nam"]
    assert proposal["map_step_id"] == "doanh_so_vung_bac_map"
    assert proposal["sources"] == ["Doanh số vùng Bắc", "Doanh số vùng Nam"]
    assert [r["values"] for r in proposal["rows"]] == [{"region": "N01"}, {"region": "S02"}]


def test_no_proposal_for_different_or_pending_recordings():
    data = _compose(_analysis(_regions(), grounding=GROUNDED))
    ids = list(_bound(data))
    assert fold_proposals(data["skills"], {ids[0]: "rec_a", ids[1]: "rec_b"}) == []
    assert fold_proposals(data["skills"], {}) == []   # rec_pending_* is not a recording


def test_an_accepted_proposal_folds_even_an_unstamped_analysis_keeping_the_first_id():
    analysis = _analysis(_regions())                   # no grounding stamp: plain fold off
    before = _compose(analysis)
    assert _types(before).count("fetch") == 2
    [proposal] = fold_proposals(before["skills"], _bound(before))
    after = _compose(stamp_bound_recordings(analysis, [proposal]))
    assert _types(after).count("map") == 1 and _types(after).count("fetch") == 1
    card = _map_card(after)
    assert card["id"] == proposal["step_ids"][0]       # its binding still matches the body
    assert card["config_draft"]["map_step_id"] == proposal["map_step_id"]
    assert [r["values"] for r in card["config_draft"]["param_set_proposal"]["rows"]] \
        == [r["values"] for r in proposal["rows"]]
    # A map body is never proposed again.
    assert fold_proposals(after["skills"], {card["id"]: "rec_shared_1"}) == []


def test_stamp_fails_loud_when_a_proposed_source_is_gone():
    data = _compose(_analysis(_regions(), grounding=GROUNDED))
    [proposal] = fold_proposals(data["skills"], _bound(data))
    renamed = _analysis([_regions()[0], _dev("Doanh số khác")])
    with pytest.raises(MapFoldNotApplicable):
        stamp_bound_recordings(renamed, [proposal])


# ── wiring on PG: the draft read surfaces it, the propose directive accepts it ──


def _seed_recording(pg_store, sid: str, rid: str, step_keys: list[str]) -> None:
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO skill_recordings (id, tenant_id, name, version, current_version, "
               "recorded_steps, recorded_at, recorded_by, created_by, status, team_session_id, "
               "source_key) VALUES (?, ?, 'r', 1, 1, '[]'::jsonb, NOW(), 'u', 'u', 'draft', ?, ?)",
            (rid, TENANT, sid, step_keys[0]))
        for key in step_keys:
            pg_store._exec(
                c, "INSERT INTO teach_step_recordings (tenant_id, teach_session_id, step_key, "
                   "recording_id, recorded_here, bound_by) VALUES (?, ?, ?, ?, FALSE, 'u')",
                (TENANT, sid, key, rid))


def test_draft_read_surfaces_the_proposal_and_the_directive_accepts_it(pg_store, monkeypatch):
    from services.api import app as api_app
    from services.api._teach_bound_fold import accept_map_folds
    from services.api._teams_trial_binding import bind_recordings_into_proposal
    from services.api.errors import AppException
    from services.api.teams_session_store import TeamsSessionStore

    monkeypatch.setattr(api_app, "get_store", lambda: pg_store)
    sessions = TeamsSessionStore(pg_store.dsn)
    sid = sessions.create_session(TENANT, owner="u", name="r6c")
    analysis = _analysis(_regions(), grounding=GROUNDED)
    data = _compose(analysis)
    proposal = {"skills": data["skills"], "new_types_needed": data["new_types_needed"]}
    sessions.update(sid, analysis=analysis, team_proposal=proposal)
    _seed_recording(pg_store, sid, "rec_r6c_1", list(_bound(data)))

    read = copy.deepcopy(proposal)
    bind_recordings_into_proposal(read, team_session_id=sid, tenant_id=TENANT,
                                  reconcile_provisional=False)
    [card] = read["fold_proposals"]
    assert card["recording_id"] == "rec_r6c_1" and len(card["rows"]) == 2

    sess = sessions.get(sid)
    with pytest.raises(AppException) as refused:
        accept_map_folds(sessions, sid, TENANT, sess, ["rec_not_proposed"])
    assert refused.value.definition.code == "WORKFLOW_CONTRACT_INVALID"
    assert sessions.get(sid)["analysis"] == analysis   # nothing written on refusal

    accept_map_folds(sessions, sid, TENANT, sess, ["rec_r6c_1"])
    stamped = sessions.get(sid)
    assert stamped["draft_version"] == 1
    assert [ds.get("bound_recording_id") for ds in stamped["analysis"]["data_sources"]] \
        == ["rec_r6c_1", "rec_r6c_1", None]
    assert _types(_compose(stamped["analysis"])).count("map") == 1
