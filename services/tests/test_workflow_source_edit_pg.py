"""Spec ``workflow-source-edit`` R-1..R-7 — ``GET /workflows/{id}/source`` and
``POST /workflows/{id}/source-edits`` on real PostgreSQL.

The workflow is the demo worker pack of ``_dwf_lib_support`` installed by the real
``seed_worker_pack`` (library skill published through the maintainer review), and the
pack files are shipped to a temp ``PACK_DIR`` so the route finds the source the same
way it does in the image. The routes run on the production ``/workflows`` router
(``api`` fixture of ``test_workflow_lifecycle_api``).
"""
from __future__ import annotations

import copy
import json

import pytest

from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 - ``store`` is a fixture
    LIB_SKILL, fetch, install_library, library_pack, store, worker_pack_v2,
)

from .test_workflow_lifecycle_api import (  # noqa: F401 - ``api`` is a pytest fixture
    ADMIN_USER, OWNER_USER, STRANGER_USER, api, make_workflow, publish,
)

WF = "wf_dwf_lib_main"
EVENT = "workflow.source_edited"


@pytest.fixture
def pack(api, store, tmp_path, monkeypatch):  # noqa: F811 - pytest fixtures
    """The worker pack at 2.0.0 installed and published; its files are the image's."""
    from services.runtime.workforce_seed import loader

    install_library(store)
    document = worker_pack_v2(second=False)
    seed_worker_pack(store, copy.deepcopy(document))
    for doc in (library_pack(), document):
        (tmp_path / f"{doc['pack_id']}.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(loader, "PACK_DIR", tmp_path)
    with store._conn() as c:  # stands in for the Portal's owner assignment
        store._exec(c, "UPDATE workflows SET owner_sub=%s, visibility='personal' WHERE id=%s",
                    (OWNER_USER, WF))
    assert _row(store)["status"] == "published"
    return document


def _row(store, wf_id: str = WF) -> dict:  # noqa: F811
    row = fetch(store, "SELECT status, version, current_version_id, definition_json "
                       "FROM workflows WHERE id=%s", (wf_id,))[0]
    if isinstance(row["definition_json"], str):
        row["definition_json"] = json.loads(row["definition_json"])
    return row


def _versions(store, wf_id: str = WF) -> list[tuple[str, bool]]:  # noqa: F811
    return [(r["version"], r["source_json"] is not None) for r in fetch(
        store, "SELECT version, source_json FROM workflow_versions WHERE workflow_id=%s "
               "ORDER BY published_at, version", (wf_id,))]


def _audits(store, wf_id: str = WF) -> list[dict]:  # noqa: F811
    return fetch(store, "SELECT actor, payload_json FROM audit_events WHERE event_type=%s "
                        "AND payload_json->>'workflow_id'=%s ORDER BY id", (EVENT, wf_id))


def _source(api, wf_id: str = WF, user: str = OWNER_USER):  # noqa: F811
    client, headers, _ = api
    return client.get(f"/{wf_id}/source", headers=headers(user))


def _post(api, definition, base="2.0.0", wf_id: str = WF, user: str = OWNER_USER,  # noqa: F811
          **extra):
    client, headers, _ = api
    return client.post(f"/{wf_id}/source-edits", headers=headers(user),
                       json={"base_version": base, "definition": definition, **extra})


def _with_second_read(definition: dict, skill_id: str = LIB_SKILL) -> dict:
    """The source plus ONE step that uses a library skill (the edit under test)."""
    edited = copy.deepcopy(definition)
    edited["steps"].append({
        "id": "check_balance_again", "type": "ai_generated", "title": "Kiểm số dư lần hai",
        "depends_on": ["check_balance"],
        "skill_ref": {"skill_id": skill_id, "version": "1.0.0"},
        "params": {"employee": "${initiator}"}})
    return edited


def _assert_untouched(store, count: int = 1, version: str = "2.0.0"):  # noqa: F811
    assert _row(store)["version"] == version
    assert len(_versions(store)) == count and _audits(store) == []


def test_the_source_of_a_pack_workflow_is_the_packs_definition(api, pack):  # noqa: F811
    resp = _source(api)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["version"], body["source_version"], body["source_origin"], body["stale"],
            body["pack_id"]) == ("2.0.0", "2.0.0", "pack", False, "dwf-lib-demo")
    assert body["definition"] == pack["workflows"][0]["definition"]
    assert body["definition"]["steps"][0]["skill_ref"]["skill_id"] == LIB_SKILL


def test_a_step_using_a_library_skill_is_added_as_the_next_minor_version(api, pack):  # noqa: F811
    _client, _headers, store = api
    edited = _with_second_read(_source(api).json()["definition"])
    resp = _post(api, edited, changelog="thêm bước kiểm lần hai")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["status"], body["version"], body["base_version"]) == (
        "published", "2.1.0", "2.0.0")
    assert body["diff"]["steps_added"] == ["check_balance_again"]
    row = _row(store)
    assert (row["status"], row["version"], row["current_version_id"]) == (
        "published", "2.1.0", body["version_id"])
    steps = {s["id"]: s for s in row["definition_json"]["steps"]}
    # compiled like the pack install compiled the step it copies: same shape, no source keys
    moved = ("id", "title", "depends_on")
    added, first = ({k: v for k, v in steps[i].items() if k not in moved}
                    for i in ("check_balance_again", "check_balance"))
    assert added.pop("inputs")["step_id"] == "check_balance_again"
    assert first.pop("inputs")["step_id"] == "check_balance"
    assert added == first and "skill_ref" not in added and "params" not in added
    assert steps["check_balance_again"]["depends_on"] == ["check_balance"]
    assert _versions(store) == [("2.0.0", False), ("2.1.0", True)]
    (audit,) = _audits(store)
    assert audit["actor"] == OWNER_USER
    # the next edit starts from the stored source
    again = _source(api).json()
    assert (again["source_origin"], again["source_version"], again["stale"]) == (
        "api", "2.1.0", False)
    assert again["definition"] == edited


def test_a_skill_the_tenant_does_not_have_is_refused_with_the_step_named(api, pack):  # noqa: F811
    _client, _headers, store = api
    edited = _with_second_read(_source(api).json()["definition"], skill_id="sk_not_installed")
    resp = _post(api, edited)
    assert resp.status_code == 422, resp.text
    assert "check_balance_again" in resp.text and "sk_not_installed" in resp.text
    _assert_untouched(store)


def test_a_source_the_pack_checks_refuse_is_refused(api, pack):  # noqa: F811
    """``result_steps`` naming no step of the definition: a rule only the pack checks
    (``loader._validate_workflow``) hold."""
    _client, _headers, store = api
    edited = _with_second_read(_source(api).json()["definition"])
    edited["result_steps"] = ["no_such_step"]
    resp = _post(api, edited)
    assert resp.status_code == 422 and "no_such_step" in resp.text, resp.text
    _assert_untouched(store)


@pytest.mark.parametrize("key, value", [
    ("_pack_ref", {"pack_id": "another", "workflow_id": WF}),
    ("triggers", [{"kind": "schedule", "cron": "0 8 * * *"}]),
    ("mcp_server_strategies", {"inside": "client_credentials"}),
    ("_authorization_grants", {"datasets.raw_read": {"granted_by": "someone"}}),
])
def test_keys_a_source_edit_may_not_carry_are_refused(api, pack, key, value):  # noqa: F811
    _client, _headers, store = api
    source = _source(api).json()["definition"]
    assert key not in source
    edited = {**_with_second_read(source), key: value}
    resp = _post(api, edited)
    assert resp.status_code == 422 and key in resp.text, resp.text
    _assert_untouched(store)


def test_an_install_time_reference_is_refused(api, pack):  # noqa: F811
    _client, _headers, store = api
    edited = _with_second_read(_source(api).json()["definition"])
    edited["steps"][-1]["title"] = "Kiểm số dư ở ${tenant.brand}"
    resp = _post(api, edited)
    assert resp.status_code == 422 and "${tenant.brand}" in resp.text, resp.text
    _assert_untouched(store)


def test_a_new_step_cannot_embed_its_own_skill(api, pack):  # noqa: F811
    from services.tests._dwf_lib_support import library_spec

    _client, _headers, store = api
    edited = copy.deepcopy(_source(api).json()["definition"])
    edited["steps"].append({
        "id": "own_skill", "type": "ai_generated", "title": "Kỹ năng tự viết",
        "depends_on": ["check_balance"], "config": {"skill_spec": library_spec()}})
    resp = _post(api, edited)
    assert resp.status_code == 422 and "own_skill" in resp.text, resp.text
    _assert_untouched(store)


def test_a_cross_tenant_admin_cannot_stamp_a_raw_dataset_grant(api, pack):  # noqa: F811
    """As POST /publish: the grant would carry the admin's home tenant and every
    scheduled run of the workflow would be denied."""
    _client, _headers, store = api
    edited = copy.deepcopy(_source(api).json()["definition"])
    edited["steps"][0]["data"] = {"_activity": "dataset_read"}
    preview = _post(api, edited, user=ADMIN_USER, dry_run=True)
    assert preview.status_code == 200, preview.text
    resp = _post(api, edited, user=ADMIN_USER)
    # this route's own refusal (the editor's tenant), not the role check behind it
    assert resp.status_code == 403 and "người sửa phải thuộc" in resp.text, resp.text
    _assert_untouched(store)


def test_an_api_version_at_the_packs_number_stays_the_source(api, pack, tmp_path):  # noqa: F811
    """The pack later ships 2.1.0 too: the sync skips it (another definition), so the
    stored source of 2.1.0 is still what runs."""
    edited = _with_second_read(_source(api).json()["definition"])
    assert _post(api, edited).json()["version"] == "2.1.0"
    bumped = worker_pack_v2(second=False, version="2.1.0")
    (tmp_path / f"{bumped['pack_id']}.json").write_text(
        json.dumps(bumped, ensure_ascii=False), encoding="utf-8")
    body = _source(api).json()
    assert (body["source_origin"], body["source_version"], body["stale"]) == (
        "api", "2.1.0", False)
    assert body["definition"] == edited


def test_an_old_base_version_is_a_conflict(api, pack):  # noqa: F811
    _client, _headers, store = api
    resp = _post(api, _with_second_read(_source(api).json()["definition"]), base="1.9.0")
    assert resp.status_code == 409 and "2.0.0" in resp.text, resp.text
    _assert_untouched(store)


def test_the_unchanged_source_is_a_conflict(api, pack):  # noqa: F811
    _client, _headers, store = api
    resp = _post(api, _source(api).json()["definition"])
    assert resp.status_code == 409, resp.text
    _assert_untouched(store)


def test_dry_run_returns_the_diff_and_writes_nothing(api, pack):  # noqa: F811
    _client, _headers, store = api
    resp = _post(api, _with_second_read(_source(api).json()["definition"]), dry_run=True)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["status"], body["version"], body["stale"]) == ("dry_run", "2.1.0", False)
    assert body["diff"]["steps_added"] == ["check_balance_again"] and "version_id" not in body
    _assert_untouched(store)


def test_a_stale_source_needs_the_explicit_flag(api, pack):  # noqa: F811
    client, headers, store = api
    path = "steps.check_balance.title"
    text = client.post(f"/{WF}/text-edits", headers=headers(OWNER_USER), json={
        "base_version": "2.0.0", "edits": [{"path": path, "text": "Kiểm số dư phép năm"}]})
    assert text.status_code == 200 and text.json()["version"] == "2.1.0", text.text
    source = _source(api).json()
    assert (source["version"], source["source_version"], source["stale"]) == (
        "2.1.0", "2.0.0", True)
    edited = _with_second_read(source["definition"])
    refused = _post(api, edited, base="2.1.0")
    assert refused.status_code == 409 and "allow_stale_source" in refused.text, refused.text
    assert _row(store)["version"] == "2.1.0" and _audits(store) == []
    preview = _post(api, edited, base="2.1.0", dry_run=True)
    assert preview.status_code == 200 and preview.json()["stale"] is True, preview.text
    assert "check_balance" in [c["step_id"] for c in preview.json()["diff"]["steps_changed"]]
    done = _post(api, edited, base="2.1.0", allow_stale_source=True)
    assert done.status_code == 200 and done.json()["version"] == "2.2.0", done.text
    titles = {s["id"]: s["title"] for s in _row(store)["definition_json"]["steps"]}
    assert titles["check_balance"] == "Kiểm số dư"  # the source's wording, as previewed


def test_a_workflow_that_is_not_of_a_pack_has_no_source(api, pack):  # noqa: F811
    wf_id = make_workflow(api)
    publish(api, wf_id)
    assert _source(api, wf_id).status_code == 409
    resp = _post(api, {"steps": [{"id": "a"}]}, base="1.0.0", wf_id=wf_id)
    assert resp.status_code == 409 and "pack" in resp.text, resp.text


def test_a_reader_cannot_edit_the_source(api, pack):  # noqa: F811
    _client, _headers, store = api
    resp = _post(api, _with_second_read(_source(api).json()["definition"]),
                 user=STRANGER_USER)
    assert resp.status_code == 403, resp.text
    _assert_untouched(store)


def test_the_pack_does_not_take_the_workflow_back_until_it_passes_the_api_version(api, pack):  # noqa: F811
    _client, _headers, store = api
    edited = _with_second_read(_source(api).json()["definition"])
    assert _post(api, edited).status_code == 200
    seed_worker_pack(store, copy.deepcopy(pack), on_older="skip")  # the pack sync after a deploy
    row = _row(store)
    assert row["version"] == "2.1.0"
    assert "check_balance_again" in [s["id"] for s in row["definition_json"]["steps"]]
    newer = worker_pack_v2(second=False, version="2.2.0")
    seed_worker_pack(store, newer, on_older="skip")
    row = _row(store)
    assert row["version"] == "2.2.0"
    assert "check_balance_again" not in [s["id"] for s in row["definition_json"]["steps"]]
