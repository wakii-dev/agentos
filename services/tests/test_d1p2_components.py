"""D1-P2 (tk_37e0947a30) — tests 7 thành phần (guard/audit/filter/brain/nda)."""

from __future__ import annotations

import json
import sqlite3
import time

import anyio
import pytest

from services.api import destructive_guard as dg
from services.api import harness_cleanup as hc
from services.api import nda_policy
from services.api import org_brain
from services.api import tenant_filter
from services.api.harness_cleanup import auto_clean


def test_guard_block_thieu_decided_by() -> None:
    with pytest.raises(RuntimeError, match="CHẶN"):
        dg.guard_action("cleanup", dry_run=False, decided_by="")
    dg.guard_action("cleanup", dry_run=True, decided_by="")  # dry-run ok


def test_guard_snapshot_ghi_du_decided_by(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(dg, "MANIFEST_DIR", tmp_path)
    p = dg.write_snapshot("cleanup", "B (chat 27/12)", {"items": [1, 2]})
    data = json.loads(p.read_text())
    assert data["decidedBy"] == "B (chat 27/12)" and data["snapshot"]["items"] == [1, 2]


def test_auto_clean_block_khi_thieu_decided_by(monkeypatch, tmp_path) -> None:
    """(P3.2+guard) clean thật thiếu decided_by → CHẶN trước khi đụng gì."""
    monkeypatch.setattr(hc, "_detect_worktree_stale", lambda now: [])
    monkeypatch.setattr("services.api.harness_watch._rows", lambda *a, **k: [])
    with pytest.raises(RuntimeError, match="decided_by"):
        anyio.run(lambda: auto_clean(dry_run=False, decided_by=""))


def test_tenant_filter_cross_tenant_deny(monkeypatch) -> None:
    monkeypatch.setattr(tenant_filter, "_rows", lambda *a, **k: [{"id": "tk_mine"}])
    tasks = [{"task_title": "TICKET tk_mine: của tôi"},
             {"task_title": "TICKET tk_other: của người khác"},
             {"task_title": "tk_mine/build — phase của tôi"}]
    kept = tenant_filter.filter_tasks_for_org(tasks, "org_mine")
    titles = [t["task_title"] for t in kept]
    assert all("tk_other" not in t for t in titles)
    assert len(kept) == 2  # 2 task tk_mine, tk_other DENY


def test_org_brain_delegation_only(monkeypatch, tmp_path) -> None:
    rows: dict = {}

    def fake_exec(sql, args=None):
        rows[(args[0], args[1])] = args[2]

    monkeypatch.setattr(org_brain, "_exec", fake_exec)
    monkeypatch.setattr(org_brain, "_rows",
                        lambda sql, *a: [{"value": json.dumps({"ok": 1})}]
                        if (a and a[0] and a[0][0] == "org_mine") else [])
    assert org_brain.read_brain("org_mine", "lessons/t1", requester_org="org_mine") == {"ok": 1}
    assert org_brain.read_brain("org_mine", "lessons/t1", requester_org="org_khac") is None  # DENY


def test_nda_draft_only_flag(monkeypatch) -> None:
    monkeypatch.setattr(nda_policy, "_rows",
                        lambda *a, **k: [{"night_mode": json.dumps({"nda_draft_only": True})}])
    assert nda_policy.nda_draft_only("org_x") is True
    assert nda_policy.pr_extra_flags("org_x") == ["--draft"]
    monkeypatch.setattr(nda_policy, "_rows", lambda *a, **k: [])
    assert nda_policy.pr_extra_flags("org_x") == []


def test_redact_text_and_value() -> None:
    from services.api.redact import redact_text, redact_value

    t = redact_text("api_key=ABC123 và .env của hoivu@x.com, Bearer eyJhbGc.foo")
    assert "ABC123" not in t and "hoivu@x.com" not in t and "eyJhbGc" not in t
    assert redact_value({"api_key": "x", "nested": {"password": "y"}}) == {
        "api_key": "<redacted>", "nested": {"password": "<redacted>"}}


def test_route_client_db_per_client(tmp_path, monkeypatch) -> None:
    """(P0 pin canonical) router per-client: team-chat-<id>.db cạnh db mặc định;
    traversal fail-loud; default → db mặc định."""
    from services.api import tenancy

    monkeypatch.setattr(tenancy, "canonical_dir", lambda: tmp_path)
    assert tenancy.route_client_db("acme") == tmp_path / "team-chat-acme.db"
    assert tenancy.route_client_db("") == tmp_path / "team-chat.db"
    with pytest.raises(ValueError, match="client_id sai định dạng"):
        tenancy.route_client_db("../etc")
