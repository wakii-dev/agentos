"""B 2026-10-21 decisions on R-13 (spec mcp-enablement) — core side.

* TD-0674 — a recording is classified ``read`` or ``write``; unclassified (NULL) is a
  write. A ``replay_web`` job of a write recording ALWAYS carries ``payload.confirm``
  (with or without ``expect=result``); a read one NEVER does.
* TD-0675 — the machine pauses at the EARLIEST state-changing step once filling
  starts (``write_commit_point.commit_point``).
* TD-0676 — a standing approval stops being honoured when its creator's stored roles
  no longer pass ``devices.link`` (``permission_lost``; NULL roles ⇒ a person is
  asked), and when the recording's classification changes (fingerprint).

Red when reverted:

* the ``effect`` branch in ``edge_dispatch`` (back to ``expect=result``) →
  ``test_a_read_recording_*`` and ``test_a_write_recording_*``;
* the earliest rule / the navigating field / the no-field rule in ``commit_point``
  → ``test_commit_point_*``;
* ``usable_standing``'s creator check → ``test_standing_*_permission*``;
* ``effect`` in ``workflow_fingerprint`` → ``test_standing_a_reclassified_*``.
"""
from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from services.api import permissions as perms
from services.api._device_permissions import DEVICES_LINK
from services.api._devices_internal import standing_creator_permitted
from services.runtime import rbac_permissions_store
from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.devices import recording_effect
from services.runtime.devices import write_approvals as wa
from services.runtime.devices import write_approvals_store as ws
from services.runtime.devices.replay_payload import ReplayPayloadError
from services.tests._de_support import OWNER, TENANT, seed_recording, seed_run
from services.tests._write_approvals_support import (
    FORM_REC, FORM_STEPS, PARAMS, STEP_ID, audit_events, dispatch_form, form_env,
    form_job_on_machine, job_payload, request_frame, seed_roles,
)

__all__ = ["form_env"]  # the fixture is used by name below

UPLOAD_REC = "rec_upload0674"
#: A write without a read-back: fill, submit — no ``read_text`` (so no ``expect``).
UPLOAD_STEPS = [s for s in FORM_STEPS if s["action"] != "read_text"]


def _set_effect(pg_store, recording_id: str, effect: str | None) -> None:
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE skill_recordings SET effect = ? WHERE id = ?",
                       (effect, recording_id))


def _dispatch_upload(pg_store, run_id: str, *, effect: str | None) -> dict:
    """A ``replay_web`` step WITHOUT ``expect=result`` (it produces a file)."""
    with pg_store._conn() as c:
        seed_recording(pg_store, c, recording_id=UPLOAD_REC, steps=UPLOAD_STEPS,
                       target_url="https://ppx.example.test/accounts/new", effect=effect)
    seed_run(pg_store, run_id=run_id, initiator=f"user:{OWNER}")
    ctx = {"store": pg_store, "run_id": run_id, "vars": {}, "inputs": {}}
    with pytest.raises(dispatch.EdgeStepWaiting):
        asyncio.run(dispatch.edge_dispatch(
            ctx, kind="replay_web", recording_id=UPLOAD_REC, step_id=STEP_ID,
            filename="bien-nhan.pdf", _run_id=run_id, dynamic_params=dict(PARAMS)))
    return job_payload(pg_store, run_id)


# ── TD-0674: the classification decides the pause ────────────────────────────


def test_a_read_recording_never_pauses_even_when_it_reads_a_result(form_env):
    """A lookup that reads a value back is still a read: no ``confirm``, and the level
    is the step's / the kind default — not lifted to CONFIRMABLE_LEVEL."""
    _set_effect(form_env, FORM_REC, recording_effect.EFFECT_READ)
    payload = dispatch_form(form_env, "run_td0674_read", drop_level=True)
    assert "confirm" not in payload
    # H9 (cowork-sheet-row-enrich): the classification travels so the host can scope
    # `allowlist.read_origins` to read jobs only.
    assert payload["effect"] == recording_effect.EFFECT_READ
    assert payload["level"] == dispatch.DEFAULT_LEVEL_BY_KIND["replay_web"]
    assert payload["result_fields"] == ["account_id"]


@pytest.mark.parametrize("effect", [None, recording_effect.EFFECT_WRITE])
def test_a_write_recording_always_pauses_without_expect_result(form_env, effect):
    """NULL (an old recording) and ``write`` both pause before the commit point, even
    for a step that produces a file instead of reading a result back."""
    payload = _dispatch_upload(form_env, f"run_td0674_up_{effect}", effect=effect)
    assert payload["effect"] == recording_effect.EFFECT_WRITE  # NULL stays write (fail-closed)
    assert payload["level"] == wa.CONFIRMABLE_LEVEL
    assert payload["confirm"]["before_seq"] == 3
    assert [f["seq"] for f in payload["confirm"]["summary"]["fields"]] == [1, 2]


def test_a_read_download_recording_carries_no_confirm(form_env):
    payload = _dispatch_upload(form_env, "run_td0674_dl_read", effect="read")
    assert "confirm" not in payload
    assert payload["level"] == dispatch.DEFAULT_LEVEL_BY_KIND["replay_web"]


def test_effect_of_is_fail_closed():
    assert recording_effect.effect_of("read") == "read"
    for value in (None, "write", "", "READ", "đọc", 1):
        assert recording_effect.effect_of(value) == "write"


# ── TD-0675: the earliest state-changing step ───────────────────────────────


def test_commit_point_a_select_followed_by_a_navigate_is_the_commit():
    """A select whose change reloads the page (the next recorded step is the
    navigation) already wrote — pause before the select itself."""
    steps = [{"seq": 0, "action": "navigate"}, {"seq": 1, "action": "input"},
             {"seq": 2, "action": "select"}, {"seq": 3, "action": "navigate"},
             {"seq": 4, "action": "click", "submits": True}]
    assert wa.commit_point(steps) == 2


def test_commit_point_a_select_flagged_navigates_is_the_commit():
    """An ASP.NET postback reloads the SAME url: the recorder flags the select
    ``navigates`` (no navigate step follows). The first field itself counts."""
    steps = [{"seq": 0, "action": "navigate"},
             {"seq": 1, "action": "select", "navigates": True},
             {"seq": 2, "action": "input"}, {"seq": 3, "action": "click", "submits": True}]
    assert wa.commit_point(steps) == 1
    plain = [dict(s, navigates=False) if s["seq"] == 1 else s for s in steps]
    assert wa.commit_point(plain) == 3


def test_commit_point_an_unmarked_click_before_the_marked_submit():
    steps = [{"seq": 0, "action": "input"}, {"seq": 1, "action": "click"},
             {"seq": 2, "action": "input"}, {"seq": 3, "action": "click", "submits": True}]
    assert wa.commit_point(steps) == 1


def test_commit_point_with_no_field_pauses_after_the_opening_navigations():
    """A click "Duyệt", or an old download recording now treated as a write: the first
    state-changing step after the leading ``navigate`` run (opening the portal)."""
    duyet = [{"seq": 0, "action": "navigate"}, {"seq": 1, "action": "navigate"},
             {"seq": 2, "action": "wait"}, {"seq": 3, "action": "click"},
             {"seq": 4, "action": "click"}]
    assert wa.commit_point(duyet) == 3
    download = [{"seq": 0, "action": "navigate"}, {"seq": 1, "action": "hover"},
                {"seq": 2, "action": "download"}]
    assert wa.commit_point(download) == 2
    with pytest.raises(ReplayPayloadError) as excinfo:
        wa.commit_point([{"seq": 0, "action": "navigate"}, {"seq": 1, "action": "wait"}])
    assert excinfo.value.reason == "recording_invalid"


def test_commit_point_refusal_names_the_read_classification_remedy():
    """An old lookup recording (navigate + read_text, never classified ⇒ write) has no
    state-changing step: the refusal must tell the teacher to classify it "Chỉ đọc"
    — re-recording a "Gửi" it never had is the wrong remedy (degrade-to-resolvable)."""
    with pytest.raises(ReplayPayloadError) as excinfo:
        wa.commit_point([{"seq": 0, "action": "navigate"},
                         {"seq": 1, "action": "read_text", "result_field": "x"}])
    assert excinfo.value.reason == "recording_invalid"
    assert "Chỉ đọc" in str(excinfo.value)


def test_commit_point_a_marker_or_click_before_the_first_field_is_ignored():
    """A search submitted (marked) or clicked before the form's fields is not the
    write (Pass 2 #1): pausing there would confirm an empty form."""
    steps = [{"seq": 0, "action": "navigate"}, {"seq": 1, "action": "click", "submits": True},
             {"seq": 2, "action": "click"}, {"seq": 3, "action": "input"},
             {"seq": 4, "action": "input"}, {"seq": 5, "action": "click"}]
    assert wa.commit_point(steps) == 5


# ── TD-0676: the creator still holds devices.link ───────────────────────────


def _ask(pg_store, device_id: str, frame: dict) -> dict:
    with pg_store._conn() as c:
        return ws.handle_request(pg_store, c, device_id=device_id, request=frame,
                                 creator_permitted=standing_creator_permitted)


def _standing(pg_store, run_id: str, *, roles: list[str] | None) -> tuple[str, str]:
    job, device_id = form_job_on_machine(pg_store, run_id)
    ask = _ask(pg_store, device_id, request_frame(job))
    with pg_store._conn() as c:
        ws.decide(pg_store, c, tenant_id=TENANT, principal_sub=OWNER,
                  confirmation_id=ask["confirmation_id"], decision="confirm",
                  standing=True, principal_roles=roles)
    with pg_store._conn() as c:
        [standing] = wa.list_standing(pg_store, c, tenant_id=TENANT, user_sub=OWNER,
                                      active_only=True)
        ws.next_result(pg_store, c, device_id=device_id)  # deliver run 1's answer
    return standing["standing_id"], device_id


def _standing_row(pg_store, standing_id: str) -> dict:
    with pg_store._conn() as c:
        return dict(pg_store._fetchone(
            c, "SELECT status, end_reason, created_by_roles FROM edge_standing_approvals "
            "WHERE standing_id = ?", (standing_id,)))


def test_standing_stores_the_creators_roles_and_answers_while_permitted(form_env):
    standing_id, device_id = _standing(form_env, "run_td0676_ok", roles=seed_roles(OWNER))
    assert _standing_row(form_env, standing_id)["created_by_roles"] == seed_roles(OWNER)
    job2, _ = form_job_on_machine(form_env, "run_td0676_ok2", device_id)
    assert _ask(form_env, device_id, request_frame(job2))["decision"] == "approved"


@pytest.fixture
def link_revoked_from_finance(monkeypatch):
    """The matrix takes ``devices.link`` away from every non-admin role: the
    registry row stops being open-to-all (open-to-all ignores the matrix) and the
    matrix row is set to ``platform.admin`` only — through the real
    ``rbac_permissions_store.set_roles`` → ``get_roles`` → evaluator path."""
    entry = perms.PERMISSIONS[DEVICES_LINK]
    monkeypatch.setitem(perms.PERMISSIONS, DEVICES_LINK,
                        replace(entry, open_to_all=False, default_roles=("platform.admin",)))
    rbac_permissions_store.reset_store()
    rbac_permissions_store.set_roles(DEVICES_LINK, ["platform.admin"],
                                     updated_by="admin.platform")
    yield
    rbac_permissions_store.reset_store()


def test_standing_permission_lost_invalidates_and_asks_a_person(
        form_env, link_revoked_from_finance):
    standing_id, device_id = _standing(form_env, "run_td0676_lost", roles=seed_roles(OWNER))
    assert standing_creator_permitted({"created_by": OWNER, "tenant_id": TENANT,
                                       "created_by_roles": seed_roles(OWNER)}) is False
    job2, _ = form_job_on_machine(form_env, "run_td0676_lost2", device_id)
    answer = _ask(form_env, device_id, request_frame(job2))
    assert answer["decision"] == "pending" and answer["approval_ref"] is None
    row = _standing_row(form_env, standing_id)
    assert (row["status"], row["end_reason"]) == ("invalidated", ws.END_PERMISSION_LOST)
    assert audit_events(form_env)[-2:] == [
        "edge.write.standing_invalidated", "edge.write.confirmation_requested"]


def test_standing_without_stored_roles_is_never_honoured(form_env):
    """NULL roles (a standing approval given before TD-0676, or by a caller that did
    not pass them) cannot be checked ⇒ fail-closed: a person is asked."""
    standing_id, device_id = _standing(form_env, "run_td0676_null", roles=None)
    assert _standing_row(form_env, standing_id)["created_by_roles"] is None
    job2, _ = form_job_on_machine(form_env, "run_td0676_null2", device_id)
    assert _ask(form_env, device_id, request_frame(job2))["decision"] == "pending"
    row = _standing_row(form_env, standing_id)
    assert (row["status"], row["end_reason"]) == ("invalidated", ws.END_PERMISSION_LOST)


def test_standing_a_raising_check_fails_closed(form_env):
    standing_id, device_id = _standing(form_env, "run_td0676_err", roles=seed_roles(OWNER))
    job2, _ = form_job_on_machine(form_env, "run_td0676_err2", device_id)

    def _boom(_standing: dict) -> bool:
        raise RuntimeError("matrix unreadable")

    with form_env._conn() as c:
        answer = ws.handle_request(form_env, c, device_id=device_id,
                                   request=request_frame(job2), creator_permitted=_boom)
    assert answer["decision"] == "pending"
    assert _standing_row(form_env, standing_id)["end_reason"] == ws.END_PERMISSION_LOST


def test_standing_a_reclassified_recording_asks_again(form_env):
    """The fingerprint carries the STORED classification: classifying an old (NULL)
    recording ``write`` is a form change, so the standing approval ends
    ``workflow_changed`` and a person is asked."""
    standing_id, device_id = _standing(form_env, "run_td0674_fp", roles=seed_roles(OWNER))
    with form_env._conn() as c:
        recording_effect.set_effect(form_env, c, tenant_id=TENANT, recording_id=FORM_REC,
                                    effect=recording_effect.EFFECT_WRITE)
    job2, _ = form_job_on_machine(form_env, "run_td0674_fp2", device_id)
    assert _ask(form_env, device_id, request_frame(job2))["decision"] == "pending"
    row = _standing_row(form_env, standing_id)
    assert (row["status"], row["end_reason"]) == ("invalidated", ws.END_WORKFLOW_CHANGED)


def test_migration_adds_the_two_columns_idempotently(pg_conn):
    from services.runtime.migrations import edge_write_approvals

    edge_write_approvals.apply_postgres(pg_conn)
    edge_write_approvals.apply_postgres(pg_conn)
    pg_conn.commit()
    with pg_conn.cursor() as cur:
        cur.execute("SELECT table_name, column_name, data_type FROM information_schema.columns "
                    "WHERE (table_name, column_name) IN (('skill_recordings', 'effect'), "
                    "('edge_standing_approvals', 'created_by_roles'))")
        found = {tuple(r.values()) if isinstance(r, dict) else tuple(r) for r in cur.fetchall()}
        cur.execute("SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conname = 'chk_skill_recordings_effect'")
        [definition] = [next(iter(r.values())) if isinstance(r, dict) else r[0]
                        for r in cur.fetchall()]
    assert found == {("skill_recordings", "effect", "text"),
                     ("edge_standing_approvals", "created_by_roles", "jsonb")}
    assert "'read'" in definition and "'write'" in definition
