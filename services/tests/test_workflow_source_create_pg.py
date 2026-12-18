"""Spec ``workflow-create-api`` (#3182) — create a workflow from source, drafts, the
draft's owner-only test run and the publish of a draft, on real PostgreSQL through the
real app (``POST /workflows/source-creates``, ``/source-edits``, ``/publish``,
``POST /runs`` on the durable lane with a fake Temporal client).

The pack is the demo worker pack of ``_dwf_lib_support`` installed by the real
``seed_worker_pack``; its files are the image's (a temp ``PACK_DIR``), as in
``test_workflow_source_edit_pg``. Every rule below has a test that goes red when the
change it pins is reverted (spec §Verification).
"""

from __future__ import annotations

import copy
import json

import pytest

from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 - ``store`` is a fixture
    LIB_SKILL,
    fetch,
    install_library,
    library_pack,
    store,
    worker_pack_v2,
)
from services.tests.test_version_pin_api_pg import (  # noqa: F401 - fixture
    _auth,
    _durable_lane,
    runs_client,
)

PACK = "dwf-lib-demo"
WORKER = "wk_dwf_lib_demo"
PACK_WF = "wf_dwf_lib_main"
NEW = "wf_leave_check"
CREATOR = "test.builder"  # owns the worker; may approve (publish_wide) and run
LEAD = "finance.lead"  # may run (runs.trigger), owns the pack workflow, no publish_wide
APPROVER = "finance.approver"  # publish_wide, owns nothing
INPUTS = {"start_date": "2026-12-20", "days": 2, "leave_type": "annual"}
SNAPSHOT = "system:snapshot"


@pytest.fixture
def env(runs_client, store, tmp_path, monkeypatch):  # noqa: F811 - pytest fixtures
    """``(client, store, pack document)``: pack 2.0.0 installed + published, its files
    the image's, the worker owned by ``CREATOR``, the pack workflow by ``LEAD``."""
    from services.api import _run_start_service
    from services.api.auth_seed_users import SEED_USERS
    from services.runtime.workforce_seed import loader

    client, _store = runs_client
    install_library(store)
    document = worker_pack_v2(second=False)
    seed_worker_pack(store, copy.deepcopy(document))
    for doc in (library_pack(), document):
        (tmp_path / f"{doc['pack_id']}.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8"
        )
    monkeypatch.setattr(loader, "PACK_DIR", tmp_path)
    monkeypatch.setitem(
        SEED_USERS,
        CREATOR,
        {
            "password": "demo",
            "email": "builder@local",
            "name": "Builder",
            "roles": ["finance.approver", "finance.operator"],
            "groups": ["finance.approver", "finance.operator"],
            "chain": "fptshop",
        },
    )
    # Credential readiness at run start is its own gate (mcp-aegis R-6, tested there);
    # these tests are about WHICH version runs and WHO may start it.
    monkeypatch.setattr(_run_start_service, "assert_credentials_ready", lambda *a, **k: None)
    _durable_lane(monkeypatch)
    with store._conn() as c:
        store._exec(c, "UPDATE workers SET owner_sub=%s WHERE worker_id=%s", (CREATOR, WORKER))
        store._exec(
            c,
            "UPDATE workflows SET owner_sub=%s, visibility='personal' WHERE id=%s",
            (LEAD, PACK_WF),
        )
    return client, store, document


def _source(document: dict) -> dict:
    """The pack workflow's source without its id: a valid definition built only from
    what the tenant has (library skills, the pack's servers)."""
    definition = copy.deepcopy(document["workflows"][0]["definition"])
    definition.pop("workflow_id", None)
    return definition


def _create(client, document, user: str = CREATOR, **extra):
    body = {
        "pack_id": PACK,
        "workflow_id": NEW,
        "name": "Kiểm phép",
        "description": "Kiểm số dư phép rồi mở phiếu",
        "definition": _source(document),
        **extra,
    }
    return client.post("/workflows/source-creates", json=body, headers=_auth(client, user))


def _versions(store, wf_id: str = NEW) -> list[dict]:  # noqa: F811
    return fetch(
        store,
        "SELECT id, version, published_by, source_json IS NOT NULL AS src "
        "FROM workflow_versions WHERE workflow_id=%s "
        "ORDER BY published_at, version",
        (wf_id,),
    )


def _row(store, wf_id: str = NEW) -> dict | None:  # noqa: F811
    rows = fetch(
        store,
        "SELECT status, version, definition_json, owner_sub FROM workflows WHERE id=%s",
        (wf_id,),
    )
    return rows[0] if rows else None


def _audits(store, event: str, wf_id: str = NEW) -> list[dict]:  # noqa: F811
    return fetch(
        store,
        "SELECT actor, payload_json FROM audit_events WHERE event_type=%s "
        "AND payload_json->>'workflow_id'=%s ORDER BY id",
        (event, wf_id),
    )


def _run(client, user: str, version_id: str | None = None, wf_id: str = NEW):
    body = {"workflow_id": wf_id, "inputs": dict(INPUTS)}
    if version_id:
        body["workflow_version_id"] = version_id
    return client.post("/runs", json=body, headers=_auth(client, user))


def _passed(store, run_id: str) -> None:  # noqa: F811
    store.set_run_status(run_id, "succeeded", outputs={})


def _publish(client, user: str = CREATOR, wf_id: str = NEW, **params):
    return client.post(f"/workflows/{wf_id}/publish", params=params, headers=_auth(client, user))


# ── R-2 dry run ─────────────────────────────────────────────────────────────


def test_a_dry_run_compiles_and_writes_nothing(env):
    client, store, document = env
    resp = _create(client, document, dry_run=True)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["status"], body["workflow_id"], body["version"], body["worker_id"]) == (
        "dry_run",
        NEW,
        "1.0.0",
        WORKER,
    )
    assert body["steps"] == [s["id"] for s in _source(document)["steps"]]
    assert "create_ticket" in body["approval_required_steps"]
    assert _row(store) is None and _versions(store) == []
    assert _audits(store, "workflow.created_from_source") == []
    assert fetch(store, "SELECT 1 FROM mcp_usage_strategies WHERE workflow_id=%s", (NEW,)) == []


# ── R-1, R-7 draft by default ───────────────────────────────────────────────


def test_a_create_writes_a_draft_no_run_picks_by_itself(env):
    from services.runtime.workflow_versions import resolve_pin

    client, store, document = env
    resp = _create(client, document)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "draft" and body["version"].startswith("1.0.0+snapshot.")
    row = _row(store)
    assert (row["status"], row["owner_sub"]) == ("draft", CREATOR)
    assert row["definition_json"]["_source_pack"] == {"pack_id": PACK}
    (version,) = _versions(store)
    assert (version["id"], version["published_by"], version["src"]) == (
        body["version_id"],
        SNAPSHOT,
        True,
    )
    with store._conn() as c:
        assert resolve_pin(c.cursor(), NEW) is None  # schedules / chat never run a draft
    (audit,) = _audits(store, "workflow.created_from_source")
    assert audit["actor"] == CREATOR and audit["payload_json"]["published"] is False
    source = client.get(f"/workflows/{NEW}/source", headers=_auth(client, CREATOR))
    assert source.status_code == 200, source.text
    got = source.json()
    assert (got["version"], got["source_version"], got["stale"], got["pack_id"]) == (
        body["version"],
        body["version"],
        False,
        PACK,
    )
    assert got["definition"] == {**_source(document), "_source_pack": {"pack_id": PACK}}


def test_publish_true_publishes_1_0_0_with_its_source(env):
    client, store, document = env
    resp = _create(client, document, publish=True)
    assert resp.status_code == 200, resp.text
    assert (resp.json()["status"], resp.json()["version"]) == ("published", "1.0.0")
    assert _row(store)["status"] == "published"
    assert [(v["version"], v["published_by"], v["src"]) for v in _versions(store)] == [
        ("1.0.0", CREATOR, True)
    ]
    got = client.get(f"/workflows/{NEW}/source", headers=_auth(client, CREATOR)).json()
    assert (got["version"], got["source_version"], got["source_origin"]) == (
        "1.0.0",
        "1.0.0",
        "api",
    )


# ── R-1, R-4 refusals ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "change, status, needle",
    [
        (
            lambda d: d["steps"][0].update(skill_ref={"skill_id": "sk_nope", "version": "1.0.0"}),
            422,
            "sk_nope",
        ),
        (lambda d: d.update(_source_pack={"pack_id": "other"}), 422, "_source_pack"),
        (lambda d: d.update(triggers=[{"kind": "schedule", "cron": "0 8 * * *"}]), 422, "triggers"),
        (lambda d: d["steps"][0].update(title="Kiểm ở ${tenant.brand}"), 422, "${tenant.brand}"),
    ],
)
def test_a_source_the_pack_checks_refuse_writes_nothing(env, change, status, needle):
    client, store, document = env
    definition = _source(document)
    change(definition)
    resp = client.post(
        "/workflows/source-creates",
        headers=_auth(client, CREATOR),
        json={
            "pack_id": PACK,
            "workflow_id": NEW,
            "name": "x",
            "description": "y",
            "definition": definition,
        },
    )
    assert resp.status_code == status and needle in resp.text, resp.text
    assert _row(store) is None and _versions(store) == []


@pytest.mark.parametrize(
    "extra, status, needle",
    [
        ({"pack_id": "no-such-pack"}, 422, "no-such-pack"),
        ({"worker_id": "wk_other"}, 422, WORKER),
        ({"visibility": "everyone"}, 422, "visibility"),
    ],
)
def test_a_wrong_pack_worker_or_visibility_is_refused(env, extra, status, needle):
    client, store, document = env
    resp = _create(client, document, **extra)
    assert resp.status_code == status and needle in resp.text, resp.text
    assert _row(store) is None


def test_an_id_taken_in_the_database_or_by_a_pack_file_is_a_conflict(env, tmp_path):
    client, store, document = env
    assert _create(client, document).status_code == 200
    again = _create(client, document)
    assert again.status_code == 409 and "cơ sở dữ liệu" in again.text, again.text
    shipped = worker_pack_v2(second=False, wf_suffix="_elsewhere")
    shipped["pack_id"] = "dwf-lib-other"
    (tmp_path / "dwf-lib-other.json").write_text(json.dumps(shipped), encoding="utf-8")
    taken = _create(client, document, workflow_id="wf_dwf_lib_main_elsewhere")
    assert taken.status_code == 409 and "dwf-lib-other" in taken.text, taken.text
    assert _row(store, "wf_dwf_lib_main_elsewhere") is None


def test_only_the_worker_owner_or_an_admin_attaches_a_workflow_to_it(env):
    client, store, document = env
    resp = _create(client, document, user=APPROVER)
    assert resp.status_code == 403 and WORKER in resp.text, resp.text
    assert _row(store) is None


def test_an_l3_step_or_a_wide_visibility_needs_publish_wide(env):
    client, store, document = env
    with store._conn() as c:
        store._exec(c, "UPDATE workers SET owner_sub=%s WHERE worker_id=%s", (LEAD, WORKER))
    resp = _create(client, document, user=LEAD)
    assert resp.status_code == 403 and "create_ticket" in resp.text, resp.text
    wide = _create(client, document, user=LEAD, visibility="tenant")
    assert wide.status_code == 403 and "publish_wide" in wide.text, wide.text
    assert _row(store) is None


# ── R-8 the draft is its owner's test run ───────────────────────────────────


def test_only_the_owner_runs_a_draft_and_the_run_is_pinned_to_it(env):
    client, store, document = env
    draft = _create(client, document).json()["version_id"]
    mine = _run(client, CREATOR, draft)
    assert mine.status_code == 200 and mine.json()["workflow_version_id"] == draft, mine.text
    before = fetch(store, "SELECT count(*) AS n FROM runs WHERE workflow_id=%s", (NEW,))[0]["n"]
    other = _run(client, LEAD, draft)
    assert other.status_code == 403 and "draft_owner_only" in other.text, other.text
    unpinned = _run(client, LEAD)  # the auto pin of a never-published one is a draft too
    assert unpinned.status_code == 403, unpinned.text
    assert (
        fetch(store, "SELECT count(*) AS n FROM runs WHERE workflow_id=%s", (NEW,))[0]["n"]
        == before
    )


# ── R-10 publish of a draft ─────────────────────────────────────────────────


def test_a_source_draft_publishes_only_after_a_passing_test_run(env):
    client, store, document = env
    draft = _create(client, document).json()["version_id"]
    refused = _publish(client)
    assert refused.status_code == 409 and "no_passing_test_run" in refused.text, refused.text
    run = _run(client, CREATOR, draft).json()["run_id"]
    assert _publish(client).status_code == 409  # queued is not passed
    _passed(store, run)
    done = _publish(client)
    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["version"], body["draft_version_id"], body["test_run_ids"], body["forced"]) == (
        "1.0.0",
        draft,
        [run],
        False,
    )
    assert (_row(store)["status"], _row(store)["version"]) == ("published", "1.0.0")
    real = [v for v in _versions(store) if v["published_by"] != SNAPSHOT]
    assert [(v["version"], v["src"]) for v in real] == [("1.0.0", True)]
    got = client.get(f"/workflows/{NEW}/source", headers=_auth(client, CREATOR)).json()
    assert (got["source_version"], got["stale"]) == ("1.0.0", False)
    # once published, anybody allowed runs the published version (no owner gate)
    lead = _run(client, LEAD)
    assert lead.status_code == 200 and lead.json()["workflow_version_id"] == body["version_id"]


def test_a_run_an_approver_rejected_is_a_passing_test_run(env):
    """Review #3320 P1-4: the rejection is the only clean test of a draft whose steps after
    the approval write to a real system; the answer and the audit name it."""
    client, store, document = env
    draft = _create(client, document).json()["version_id"]
    run = _run(client, CREATOR, draft).json()["run_id"]
    store.set_run_status(run, "succeeded", outputs={"rejected_step": "s01", "reason": "no"})
    assert fetch(store, "SELECT outcome FROM runs WHERE run_id=%s", (run,))[0]["outcome"] == (
        "rejected"
    )
    done = _publish(client)
    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["test_run_ids"], body["test_runs_rejected"], body["forced"]) == (
        [run],
        [run],
        False,
    )
    (audit,) = _audits(store, "workflow.published")
    assert audit["payload_json"]["test_runs_rejected"] == [run]


def test_a_refused_publish_says_the_test_runs_and_what_to_do_next(env):
    client, store, document = env
    draft = _create(client, document).json()["version_id"]
    none = _publish(client).json()
    assert (none["reason"], none["next"], none["test_runs"]) == (
        "no_passing_test_run",
        "start_test_run",
        [],
    )
    run = _run(client, CREATOR, draft).json()["run_id"]
    moving = _publish(client).json()
    assert moving["next"] == "wait" and [r["run_id"] for r in moving["test_runs"]] == [run]
    store.set_run_status(run, "failed", outputs={})
    failed = _publish(client)
    assert failed.status_code == 409 and failed.json()["next"] == "fix_and_rerun"
    assert failed.json()["test_runs"] == [{"run_id": run, "status": "failed", "outcome": None}]


def test_next_for_names_one_thing_to_do():
    from services.api._workflows_source_publish import next_for

    def step(*states: str) -> str:
        return next_for([{"run_id": "r", "status": s, "outcome": None} for s in states])[0]

    assert step() == "start_test_run"
    assert step("failed", "awaiting_approval", "running") == "decide_approval"
    assert step("failed", "running") == "wait"
    assert step("failed", "cancelled") == "fix_and_rerun"


def test_restoring_a_source_draft_cannot_bypass_the_test_run_gate(env):
    """``POST …/versions/{ref}/restore`` publishes a version's definition: a source draft
    there would go live untested (review Pass 3, P2) — refused; the draft stays a draft."""
    client, store, document = env
    draft = _create(client, document).json()["version_id"]
    refused = client.post(
        f"/workflows/{NEW}/versions/{draft}/restore", headers=_auth(client, CREATOR)
    )
    assert refused.status_code == 409 and "source_draft" in refused.text, refused.text
    assert _row(store)["status"] == "draft"
    assert [v for v in _versions(store) if v["published_by"] != SNAPSHOT] == []


def test_force_needs_a_reason_and_is_audited(env):
    client, store, document = env
    _create(client, document)
    no_reason = _publish(client, force="true")
    assert no_reason.status_code == 422 and "reason" in no_reason.text, no_reason.text
    forced = _publish(client, force="true", reason="hệ thống thật chưa có endpoint CI")
    assert forced.status_code == 200 and forced.json()["forced"] is True, forced.text
    (audit,) = _audits(store, "workflow.published")
    assert audit["payload_json"]["force_reason"] == "hệ thống thật chưa có endpoint CI"
    assert audit["payload_json"]["forced"] is True


def test_an_unpublished_source_workflow_is_edited_as_drafts_only(env):
    client, store, document = env
    first = _create(client, document).json()
    edited = _with_second_read(_source(document))
    edited["_source_pack"] = {"pack_id": PACK}
    body = {"base_version": first["version"], "definition": edited}
    live = client.post(f"/workflows/{NEW}/source-edits", json=body, headers=_auth(client, CREATOR))
    assert live.status_code == 409 and "publish" in live.text, live.text
    drafted = client.post(
        f"/workflows/{NEW}/source-edits",
        json={**body, "publish": False},
        headers=_auth(client, CREATOR),
    )
    assert drafted.status_code == 200 and drafted.json()["status"] == "draft", drafted.text
    assert drafted.json()["diff"]["steps_added"] == ["check_balance_again"]
    assert _row(store)["status"] == "draft"
    got = client.get(f"/workflows/{NEW}/source", headers=_auth(client, CREATOR)).json()
    assert got["source_version"] == drafted.json()["version"] and got["definition"] == edited


# ── R-10 / OQ-10 a running pack workflow: source-edits publish flag ─────────


def _with_second_read(definition: dict) -> dict:
    edited = copy.deepcopy(definition)
    edited["steps"].append(
        {
            "id": "check_balance_again",
            "type": "ai_generated",
            "title": "Kiểm số dư lần hai",
            "depends_on": ["check_balance"],
            "skill_ref": {"skill_id": LIB_SKILL, "version": "1.0.0"},
            "params": {"employee": "${initiator}"},
        }
    )
    return edited


def _edit_pack_workflow(client, document, **extra):
    return client.post(
        f"/workflows/{PACK_WF}/source-edits",
        headers=_auth(client, LEAD),
        json={
            "base_version": "2.0.0",
            "definition": _with_second_read(copy.deepcopy(document["workflows"][0]["definition"])),
            **extra,
        },
    )


def test_source_edits_still_publish_by_default(env):
    client, store, document = env
    resp = _edit_pack_workflow(client, document)
    assert resp.status_code == 200, resp.text
    assert (resp.json()["status"], resp.json()["version"]) == ("published", "2.1.0")


def test_a_draft_of_a_running_pack_workflow_changes_nothing_that_runs(env):
    client, store, document = env
    resp = _edit_pack_workflow(client, document, publish=False)
    assert resp.status_code == 200, resp.text
    draft = resp.json()
    assert draft["status"] == "draft" and draft["version"].startswith("2.1.0+snapshot.")
    row = _row(store, PACK_WF)
    assert (row["status"], row["version"]) == ("published", "2.0.0")
    assert "check_balance_again" not in [s["id"] for s in row["definition_json"]["steps"]]
    assert len(_audits(store, "workflow.source_drafted", PACK_WF)) == 1
    # the draft is not the pack workflow's source: what runs (2.0.0) still is
    got = client.get(f"/workflows/{PACK_WF}/source", headers=_auth(client, LEAD)).json()
    assert (got["version"], got["source_version"], got["source_origin"], got["stale"]) == (
        "2.0.0",
        "2.0.0",
        "pack",
        False,
    )
    # a pack workflow's draft runs for anybody allowed (no _source_pack ⇒ no owner gate)
    run = _run(client, LEAD, draft["version_id"], wf_id=PACK_WF)
    assert run.status_code == 200 and run.json()["workflow_version_id"] == draft["version_id"]
    refused = _publish(client, LEAD, PACK_WF, version_id=draft["version_id"])
    assert refused.status_code == 409 and "no_passing_test_run" in refused.text
    _passed(store, run.json()["run_id"])
    done = _publish(client, LEAD, PACK_WF, version_id=draft["version_id"])
    assert done.status_code == 200 and done.json()["version"] == "2.1.0", done.text
    got = client.get(f"/workflows/{PACK_WF}/source", headers=_auth(client, LEAD)).json()
    assert (got["version"], got["source_version"], got["source_origin"]) == (
        "2.1.0",
        "2.1.0",
        "api",
    )


# ── R-3 the pack sync leaves a workflow created from source alone ───────────


def test_edit_then_two_pack_syncs_leave_the_created_workflow_alone(env, tmp_path):
    client, store, document = env
    assert (
        _create(client, document, workflow_id="wf_dwf_lib_second", publish=True).status_code == 200
    )
    edited = _with_second_read(_source(document))
    edited["_source_pack"] = {"pack_id": PACK}
    resp = client.post(
        "/workflows/wf_dwf_lib_second/source-edits",
        headers=_auth(client, CREATOR),
        json={"base_version": "1.0.0", "definition": edited},
    )
    assert resp.status_code == 200 and resp.json()["version"] == "1.1.0", resp.text
    kept = _row(store, "wf_dwf_lib_second")
    later = worker_pack_v2(version="2.1.0", second=True)  # now ships that id too
    (tmp_path / f"{PACK}.json").write_text(json.dumps(later), encoding="utf-8")
    for _ in range(2):
        summary = seed_worker_pack(store, copy.deepcopy(later), on_older="skip")
        skipped = summary["skipped"]  # a non-shared pack: one instance summary
        assert {
            "kind": "workflow",
            "id": "wf_dwf_lib_second",
            "pack_version": "2.1.0",
            "db_version": "1.1.0",
        } in skipped, summary
    assert _row(store, "wf_dwf_lib_second") == kept
    assert "_source_pack" in kept["definition_json"]
    assert _row(store, PACK_WF)["version"] == "2.1.0"  # the pack's own workflow moved on


# ── Pass 3 (senior review): a stale draft; an id a pack ships later ─────────


def test_a_draft_older_than_a_later_publish_is_refused_even_forced(env):
    """A draft is written for one publish number; publishing it after another real
    publish (here a source edit) would silently drop that edit (lost update)."""
    client, store, document = env
    draft = _edit_pack_workflow(client, document, publish=False).json()
    run = _run(client, LEAD, draft["version_id"], wf_id=PACK_WF).json()["run_id"]
    _passed(store, run)
    other = copy.deepcopy(document["workflows"][0]["definition"])
    other["steps"][0]["title"] = "Kiểm số dư (bản khác)"
    later = client.post(
        f"/workflows/{PACK_WF}/source-edits",
        headers=_auth(client, LEAD),
        json={"base_version": "2.0.0", "definition": other},
    )
    assert later.status_code == 200, later.text
    running = later.json()["version"]
    for params in ({}, {"force": "true", "reason": "thử"}):
        stale = _publish(client, LEAD, PACK_WF, version_id=draft["version_id"], **params)
        assert stale.status_code == 409 and "stale_draft" in stale.text, stale.text
    assert _row(store, PACK_WF)["version"] == running


def test_a_created_workflow_keeps_its_source_when_a_pack_later_ships_its_id(env, tmp_path):
    client, store, document = env
    first = _create(client, document, workflow_id="wf_dwf_lib_second").json()
    later = worker_pack_v2(version="2.1.0", second=True)  # now ships that id too
    (tmp_path / f"{PACK}.json").write_text(json.dumps(later), encoding="utf-8")
    got = client.get("/workflows/wf_dwf_lib_second/source", headers=_auth(client, CREATOR))
    assert got.status_code == 200, got.text
    assert (got.json()["source_origin"], got.json()["source_version"]) == ("api", first["version"])
    edited = _with_second_read(_source(document))
    edited["_source_pack"] = {"pack_id": PACK}
    drafted = client.post(
        "/workflows/wf_dwf_lib_second/source-edits",
        headers=_auth(client, CREATOR),
        json={"base_version": first["version"], "definition": edited, "publish": False},
    )
    assert drafted.status_code == 200 and drafted.json()["status"] == "draft", drafted.text
