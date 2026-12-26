"""tk_b80c956d4c G3 portal-side — contract template validator intake 422.

Spec: config/team-chat-kit/docs/G3-VALIDATOR-SPEC.md — POST /harness/tickets
kiểm mục bắt buộc, thiếu → 422 kèm danh sách mục thiếu, KHÔNG tạo ticket."""

from __future__ import annotations

import pytest

from services.api import harness as harness_mod
from services.api.harness_expand import required_spec_sections
from services.tests.test_harness import client, org_setup  # noqa: F401 — fixtures chung

VALID_SPEC = (
    "# Mục tiêu\nlàm việc X\n\n## Verify\npytest xanh\n\n"
    "## Consistency check\nkhông nhân bản nguồn sự thật"
)


def test_validator_unit_missing_sections() -> None:
    assert required_spec_sections(VALID_SPEC) == []
    missing = required_spec_sections("# Mục tiêu\nchưa đủ")
    assert "Consistency check" in missing and "Verify" in missing


def test_validator_unit_epic_keyword_yeu_cau_spec_ref() -> None:
    full = VALID_SPEC + "\ntheo PLAN v2.1"
    assert required_spec_sections(full, "D1 migrate") == []
    assert required_spec_sections(VALID_SPEC, "D1 migrate") == [
        "tham chiếu PLAN v2.1 hoặc MASTER-ORG-SPEC (bắt buộc với D1-D3/Epic UI)"
    ]
    # không keyword → không đòi tham chiếu
    assert required_spec_sections(VALID_SPEC, "sửa button") == []


def test_intake_spec_day_du_pass(
    client, org_setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec đủ mục → qua validator, intake đi tiếp (expand mock, không 422)."""
    async def fake_ensure(org_id, ticket_id, repo, bot_id=""):
        return "wt-id"

    async def fake_expand(*a, **k):
        return ({"rootTaskId": "root_x", "phases": [], "dispatched": False}, 1)

    monkeypatch.setattr(harness_mod, "_ensure_worktree", fake_ensure)
    monkeypatch.setattr("services.api.harness.expand_with_retry", fake_expand)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "Việc docs",
        "spec": VALID_SPEC, "repos": ["agentos"]})
    assert r.status_code == 200, r.text
    assert r.json().get("attempts") == 1


def test_intake_thieu_consistency_check_422(
    client, org_setup
) -> None:
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "Việc docs",
        "spec": "# Mục tiêu\nlàm X\n\n## Verify\nok", "repos": ["agentos"]})
    assert r.status_code == 422
    assert "Consistency check" in r.text


def test_intake_thieu_verify_422(client, org_setup) -> None:
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "Việc docs",
        "spec": "# Mục tiêu\nlàm X\n\n## Consistency check\nok", "repos": ["agentos"]})
    assert r.status_code == 422
    assert "Verify" in r.text


def test_intake_epic_ui_khong_spec_ref_422(client, org_setup) -> None:
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "Epic UI A-B ghép màn",
        "spec": VALID_SPEC, "repos": ["agentos"]})
    assert r.status_code == 422
    assert "MASTER-ORG-SPEC" in r.text


def test_intake_route_sai_uu_tien_422_goc(client, org_setup) -> None:
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "sai", "title": "X",
        "spec": "chưa đủ", "repos": ["agentos"]})
    assert r.status_code == 422
    assert "route phải là 1 trong" in r.text


def test_intake_422_khong_tao_ticket(client, org_setup) -> None:
    from services.api import harness as harness_mod
    from services.api.orgs import _exec
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "Việc docs",
        "spec": "# Mục tiêu\nlàm X", "repos": ["agentos"]})
    assert r.status_code == 422
    rows = harness_mod._rows(
        "SELECT id FROM tickets WHERE org_id=%s AND title='Việc docs'", (org_setup,))
    assert rows == []


def test_intake_idempotent_title_trung_open_running(
    client, org_setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Root-cause trùng ticket lần 2: submit lại cùng title khi ticket đang
    open/running → 200 existed:true, KHÔNG tạo bản thứ hai."""
    from services.api import harness as harness_mod
    from services.api.orgs import _exec

    async def fake_ensure(org_id, ticket_id, repo, bot_id=""):
        return "wt-id"

    async def fake_expand(*a, **k):
        return ({"rootTaskId": "root_x", "phases": [], "dispatched": False}, 1)

    monkeypatch.setattr(harness_mod, "_ensure_worktree", fake_ensure)
    monkeypatch.setattr("services.api.harness.expand_with_retry", fake_expand)
    r1 = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "Việc docs trùng",
        "spec": VALID_SPEC, "repos": ["agentos"]})
    assert r1.status_code == 200, r1.text
    tid = r1.json()["ticketId"]
    _exec("UPDATE tickets SET status='running' WHERE id=%s", (tid,))
    r2 = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "fullflow", "title": "Việc docs trùng",
        "spec": VALID_SPEC, "repos": ["agentos"]})
    assert r2.status_code == 200
    assert r2.json().get("existed") is True
    assert r2.json()["ticketId"] == tid
    rows = harness_mod._rows(
        "SELECT id FROM tickets WHERE org_id=%s AND title='Việc docs trùng'", (org_setup,))
    assert len(rows) == 1
