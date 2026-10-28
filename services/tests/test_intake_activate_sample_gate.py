"""TD-0205: the join-key uniqueness check runs at the door that SHIPS — ``/activate`` —
always on, independent of the per-tenant publish gate (default OFF).

Before: only the dry-run refused a duplicate-join-key (cartesian) reconciliation. With the
publish gate OFF, ``/activate`` ran no such check, so an old green (or no dry-run at all)
plus a NEW sample whose join key repeats still published the chain the refusal condemns
(measured on real data: +73.476.534 reported instead of −3.560.266).

Red when reverted: drop ``sample_data_contract_issues`` from ``routes_teams_activate.activate``
⇒ the duplicate-key session activates (no 422 naming ``JOIN_KEY_NOT_UNIQUE``); drop the codes
from ``_teams_contract._HARD_CONTRACT_CODES`` ⇒ the issues no longer block.
Requires LLM_MOCK=1 (the autouse ``_env_setup`` fixture).
"""
from __future__ import annotations

from types import SimpleNamespace

import pandas as pd

from services.api import _source_sample_resolver as resolver
from services.api._intake_activate_sample_gate import sample_data_contract_issues
from services.tests._teams_flow_helpers import _refine_scaffolds
from services.tests._workflow_owner_support import activate_owner
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    _upload_requirement,
    auth_headers,
    client,
)

JOIN_DEF = {"steps": [{"id": "join_step", "config": {"skill_spec": {"operations": [
    {"kind": "merge", "params": {"mode": "join", "join_how": "outer",
                                 "left_on": ["BÚT TOÁN"], "right_on": ["BankTransactionId"]}},
]}}}]}
MANIFEST = {"Bravo": {"kind": "upload", "content_kind": "table", "files": [{"filename": "b.xlsx"}]}}


def _frames(dupes: bool) -> dict:
    ids = ["FT1", "FT1", "FT2"] if dupes else ["FT1", "FT2"]
    return {
        "Sao kê": pd.DataFrame({"BÚT TOÁN": ["FT1", "FT2"], "PHÁT SINH CÓ": [4641000.0, 1.0]}),
        "Bravo": pd.DataFrame({"BankTransactionId": ids, "DebitAmount": list(range(len(ids)))}),
    }


def _patch_samples(monkeypatch, frames: dict, calls: list | None = None) -> None:
    def load(*args, **kwargs):
        if calls is not None:
            calls.append(kwargs.get("phase"))
        return SimpleNamespace()

    monkeypatch.setattr(resolver, "load_persisted_samples", load)
    monkeypatch.setattr(resolver, "bind_persisted_samples",
                        lambda _bundle, _definition: SimpleNamespace(frames_by_source=frames))


# ── helper ───────────────────────────────────────────────────────────────────

def test_duplicate_join_key_in_persisted_sample_is_a_blocking_issue(monkeypatch):
    _patch_samples(monkeypatch, _frames(dupes=True))
    issues = sample_data_contract_issues({"intake_spec": {"source_samples": MANIFEST}},
                                         "t1", "s1", JOIN_DEF)
    assert [i["code"] for i in issues] == ["JOIN_KEY_NOT_UNIQUE"]
    assert "BankTransactionId" in issues[0]["message"] and "Gộp" in issues[0]["message"]


def test_unique_keys_pass_and_no_manifest_reads_nothing(monkeypatch):
    calls: list = []
    _patch_samples(monkeypatch, _frames(dupes=False), calls)
    sess = {"intake_spec": {"source_samples": MANIFEST}}
    assert sample_data_contract_issues(sess, "t1", "s1", JOIN_DEF) == []
    assert calls == ["dry_run"]
    calls.clear()
    assert sample_data_contract_issues({"intake_spec": {}}, "t1", "s1", JOIN_DEF) == []
    no_join = {"steps": [{"id": "x", "config": {"skill_spec": {"operations": [
        {"kind": "report", "params": {}}]}}}]}
    assert sample_data_contract_issues(sess, "t1", "s1", no_join) == []
    assert calls == []  # nothing to judge ⇒ no sample read


def test_unreadable_persisted_sample_fails_closed(monkeypatch):
    def broken(*_args, **_kwargs):
        raise resolver.SourceSampleResolutionError("SOURCE_SAMPLE_UNREADABLE", "Bravo", 409)

    monkeypatch.setattr(resolver, "load_persisted_samples", broken)
    issues = sample_data_contract_issues({"intake_spec": {"source_samples": MANIFEST}},
                                         "t1", "s1", JOIN_DEF)
    assert [i["code"] for i in issues] == ["SOURCE_SAMPLE_UNVERIFIED"]
    assert "Bravo" in issues[0]["message"]


def test_unsampled_portal_source_does_not_fail_closed(monkeypatch):
    """Review P1: an upload + portal-recording team where only the UPLOAD has a durable
    sample (the portal's data comes from the recording replay) must still be judged on the
    upload — not refused SOURCE_SAMPLE_UNVERIFIED for a portal sample that never exists.
    Real resolver; only the object-store read is stubbed. An UPLOAD source without its
    sample still fails closed."""
    csv = "BankTransactionId,DebitAmount\nFT1,1\nFT1,2\nFT2,3\n".encode()
    monkeypatch.setattr(resolver, "get_source_sample_bytes", lambda *_a, **_k: csv)
    sources = [{"name": "Bravo", "kind": "file"}, {"name": "Cổng ngân hàng", "kind": "portal"}]
    spec = {"intake": {"sources": sources},
            "source_samples": {"Bravo": {"kind": "upload", "content_kind": "table",
                                         "files": [{"filename": "b.csv"}]}}}
    definition = {"steps": [{"id": "join_step", "config": {"skill_spec": {
        "inputs": [{"name": "bravo_upload", "source": "upload"}],
        "operations": JOIN_DEF["steps"][0]["config"]["skill_spec"]["operations"]}}}]}
    issues = sample_data_contract_issues({"intake_spec": spec}, "t1", "s1", definition)
    assert [i["code"] for i in issues] == ["JOIN_KEY_NOT_UNIQUE"], issues

    spec["intake"]["sources"].append({"name": "Sổ phụ", "kind": "file"})  # no sample
    issues = sample_data_contract_issues({"intake_spec": spec}, "t1", "s1", definition)
    assert [i["code"] for i in issues] == ["SOURCE_SAMPLE_UNVERIFIED"], issues
    assert "Sổ phụ" in issues[0]["message"]


# ── the real activate door, publish gate OFF ─────────────────────────────────

def test_activate_refuses_duplicate_join_key_with_publish_gate_off(
    client, auth_headers, monkeypatch,
):
    """Gate OFF (default) + an old GREEN trial + a NEW sample whose join key repeats ⇒
    activate is refused 422 naming the key; nothing is activated."""
    from services.api import routes_teams_activate as rta
    from services.api._teams_session import get_store

    session_id = _upload_requirement(client, auth_headers)["data"]["session_id"]
    client.post(f"/teach/{session_id}/propose", headers=auth_headers)
    _refine_scaffolds(session_id)
    get_store().update(
        session_id, intake_spec={"source_samples": MANIFEST},
        trial_status={"mode_b": {"real_pass": True, "overall_status": "pass"}},
    )
    assert rta._publish_gate_enabled("any") is False  # the default this debt is about
    monkeypatch.setattr(rta, "_contract_issues_for_session",
                        lambda *_a, **_k: ([], JOIN_DEF))
    _patch_samples(monkeypatch, _frames(dupes=True))

    resp = client.post(
        f"/teach/{session_id}/activate",
        json={"schedule_mode": "manual", "workflow_name": "Đối soát",
              "worker_id": activate_owner()},
        headers=auth_headers,
    )
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
    assert [e["code"] for e in body["errors"]] == ["JOIN_KEY_NOT_UNIQUE"]
    assert "BankTransactionId" in body["errors"][0]["detail"]
    detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
    assert detail["status"] != "activated" and detail["activation"] is None


def test_validate_checklist_shows_the_same_blocking_issue(client, auth_headers, monkeypatch):
    """The read-only /validate checklist mirrors the activate verdict (no drift)."""
    from services.api import routes_teams_activate as rta
    from services.api._teams_session import get_store

    session_id = _upload_requirement(client, auth_headers)["data"]["session_id"]
    get_store().update(session_id, intake_spec={"source_samples": MANIFEST})
    monkeypatch.setattr(rta, "_contract_issues_for_session",
                        lambda *_a, **_k: ([], JOIN_DEF))
    _patch_samples(monkeypatch, _frames(dupes=True))

    resp = client.post(f"/teach/{session_id}/validate", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["ok"] is False
    assert [i["code"] for i in data["blocking"]] == ["JOIN_KEY_NOT_UNIQUE"]
