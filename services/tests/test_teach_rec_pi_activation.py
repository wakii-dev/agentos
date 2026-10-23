"""Review patch PI — the teach activation door writes its extras as ONE unit.

Red when removed:
* NE-7: extra recipients on a notify step with no guarded approval upstream are refused AT
  activation (422 ``approval_required`` naming ``notifyExtras``), and the map lists written
  in the same activation are rolled back with them — never a published workflow whose every
  run the version pin would later refuse;
* the owner-only notify (no extras) still activates without an approval;
* MAP-10 (AD-PI-1): a re-activation of the same teach session keeps each row's ``row_key``
  (matched by values, then label) and keys the isolated profile on the session lineage, so a
  row keeps its sign-in; a workflow with no session is its own lineage.
"""
from __future__ import annotations

from services.runtime import map_step
from services.runtime import workflow_param_sets_store as param_sets
from services.tests.test_teach_rec_map_param_sets import ROWS
from services.tests.test_teach_rec_s2l_activation import (  # noqa: F401 — fixtures
    MAP_ID, EXTRA, OWNER, TENANT, _activate, _assert_reverted, _env, _patch, _session,
    _store, _wf, activation, client, headers)


def test_extras_without_a_guarded_approval_are_refused_and_nothing_is_kept(
        client, headers, activation):
    seen, worker = activation
    seen["approval"] = False
    sid = _session()
    _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": ROWS}},
                                  "notifyExtras": [EXTRA]})
    body = _assert_reverted(client, headers, sid, _activate(client, headers, sid, worker),
                            "notifyExtras", seen)
    assert body["param_errors"][0]["type"] == "approval_required"


def test_the_owner_only_notify_needs_no_approval(client, headers, activation):
    seen, worker = activation
    seen["approval"] = False
    sid = _session()
    _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": ROWS}}})
    resp = _activate(client, headers, sid, worker)
    assert resp.status_code == 200, resp.text
    assert _wf(resp.json()["data"]["workflow_id"])["status"] == "published"


def _keys(wf_id: str) -> dict[str, str]:
    [ps] = [s for s in _wf(wf_id)["sets"] if s["status"] == "active"]
    return {r["label"]: r["row_key"] for r in ps["rows"]}


def test_a_re_activation_keeps_row_keys_and_the_profile_lineage(client, headers, activation):
    _seen, worker = activation
    sid = _session()
    _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": ROWS}}})
    first = _activate(client, headers, sid, worker).json()["data"]["workflow_id"]
    before = _keys(first)
    # The person edits the draft: re-orders, renames one row, drops one, adds one.
    renamed = {**ROWS[0], "label": "Kho Bắc (mới)"}
    added = {"label": "Kho Thêm", "values": {"ma_kho": "KHO-B", "so_ngay": 1}}
    _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": [ROWS[2], renamed, added]}}})
    resp = _activate(client, headers, sid, worker)
    assert resp.status_code == 200, resp.text
    second = resp.json()["data"]["workflow_id"]
    after = _keys(second)
    assert second != first
    assert after["Kho Nam"] == before["Kho Nam"]            # same values
    assert after["Kho Bắc (mới)"] == before["Kho Bắc"]      # same values, new label
    assert after["Kho Thêm"] not in before.values()         # a new row gets a new key
    store = _store()
    with store._conn() as c:
        scopes = {wf: param_sets.profile_scope(store, c, tenant_id=TENANT, workflow_id=wf)
                  for wf in (first, second)}
    assert scopes[first] == scopes[second] == f"teach-session:{sid}"
    key = after["Kho Nam"]
    assert (map_step.profile_key(TENANT, scopes[first], MAP_ID, key)
            == map_step.profile_key(TENANT, scopes[second], MAP_ID, key))


def test_a_workflow_without_a_session_is_its_own_lineage(activation):
    store = _store()
    now = store._now()
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
                       "created_by, definition_json, created_at, updated_at) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    ("wf_pi_solo", "x", "ops", "published", TENANT, OWNER, OWNER, "{}", now, now))
        assert param_sets.profile_scope(store, c, tenant_id=TENANT,
                                        workflow_id="wf_pi_solo") == "wf_pi_solo"
        assert param_sets.lineage_rows(store, c, tenant_id=TENANT, workflow_id="wf_pi_solo",
                                       step_id=MAP_ID) == []


def test_adopt_row_keys_matches_values_then_label_once_each():
    prior = [{"row_key": "wpr_a", "label": "A", "values": {"k": 1}},
             {"row_key": "wpr_b", "label": "B", "values": {"k": 2}}]
    rows = [{"label": "B", "values": {"k": 9}}, {"label": "Z", "values": {"k": 1}},
            {"label": "A", "values": {"k": 1}}]
    out = param_sets.adopt_row_keys(rows, prior)
    assert [r.get("row_key") for r in out] == ["wpr_b", "wpr_a", None]


def test_expansion_keys_isolated_profiles_on_the_given_scope():
    from services.tests.test_teach_rec_map_compile import _build, _param_set
    from services.tests.test_teach_rec_map_compile import TENANT as T, WF

    steps, _items = map_step.expand_steps(_build()["steps"], {MAP_ID: _param_set()},
                                          tenant_id=T, workflow_id=WF, profile_scope="lin")
    keys = [s["inputs"]["profile"]["key"] for s in steps
            if (s.get("inputs") or {}).get("map_item")]
    rows = _param_set()["rows"]
    assert keys == [map_step.profile_key(T, "lin", MAP_ID, r["row_key"]) for r in rows]


def test_activation_from_a_stale_draft_version_is_refused_before_anything(
        client, headers, activation):
    """UI-5 (D-13): the other door wrote after the person last read ⇒ 409, nothing made."""
    seen, worker = activation
    sid = _session()
    first = _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": ROWS}}})
    version = first.json()["data"]["draft_version"]
    _patch(client, headers, sid, {"timezone": "Asia/Bangkok"})        # the other door
    stale = _activate(client, headers, sid, worker, draft_version=version)
    assert stale.status_code == 409 and "draft_version_stale" in stale.text
    assert seen["calls"] == 0
    current = client.get(f"/teach/{sid}", headers=headers).json()["data"]["draft_version"]
    assert _activate(client, headers, sid, worker, draft_version=current).status_code == 200
