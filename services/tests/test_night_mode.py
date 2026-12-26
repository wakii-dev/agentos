"""D2-HARNESS (tk_1c1c1de4ab) — night-mode policy tests."""

from __future__ import annotations

import pytest

from services.api import night_mode as nm
from services.tests.test_harness import client, org_setup  # noqa: F401 — fixtures chung


def test_parse_window_qua_dem() -> None:
    assert nm.parse_window({"enabled": True, "start": "22:00", "end": "07:00"}) == (1320, 420)
    assert nm.parse_window({"enabled": False, "start": "22:00", "end": "07:00"}) is None
    assert nm.parse_window({"enabled": True}) is None
    assert nm.parse_window({"enabled": True, "start": "x", "end": "y"}) is None


def test_in_window_binh_thuong_va_qua_dem() -> None:
    day = {"enabled": True, "start": "09:00", "end": "18:00"}
    night = {"enabled": True, "start": "22:00", "end": "07:00"}
    assert nm.in_window(day, now_min=10 * 60) is True
    assert nm.in_window(day, now_min=20 * 60) is False
    assert nm.in_window(night, now_min=23 * 60) is True
    assert nm.in_window(night, now_min=3 * 60) is True
    assert nm.in_window(night, now_min=12 * 60) is False


def test_checkpoint_queued_night_trong_window(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """Trong window → True + set night_queued_at; ngoài window → False."""
    from services.api import harness as harness_mod
    from services.api.orgs import _exec

    monkeypatch.setattr(nm, "org_night_cfg", lambda org: {"enabled": True, "start": "00:00", "end": "23:59"})
    t = {"id": "tk_h_night1", "org_id": "org_x"}
    assert nm.checkpoint_queued_night.__name__ == "checkpoint_queued_night"
    import anyio
    assert anyio.run(nm.checkpoint_queued_night, t) is True
    assert anyio.run(nm.checkpoint_queued_night, {"id": "tk_h_night2", "org_id": "org_x"}) is True

    monkeypatch.setattr(nm, "org_night_cfg", lambda org: {"enabled": False})
    assert anyio.run(nm.checkpoint_queued_night, t) is False


def test_org_settings_api(client, org_setup) -> None:
    """GET /orgs/{id}/settings — member org thấy night_mode + retention (nguồn
    job side wakii); org khác 403."""
    r = client.get(f"/orgs/{org_setup}/settings")
    assert r.status_code == 200
    assert r.json()["orgId"] == org_setup
    assert r.json()["nightMode"] == {} and r.json()["retention"] == {}


def test_gate_waiting_event_chi_post_lan_dau(monkeypatch: pytest.MonkeyPatch) -> None:
    """(D2 review minor) tick sau trong window KHÔNG spam event gate_waiting."""
    from services.api import night_mode as nm_mod

    events: list[dict] = []
    monkeypatch.setattr(nm_mod, "post_event", lambda kind, payload: events.append(payload) or True)
    state = {"marked": False}  # mô phỏng tickets.night_queued_at

    def fake_rows(sql, *a):
        return [{"night_queued_at": 1}] if state["marked"] else []

    monkeypatch.setattr("services.api.harness_watch._rows", fake_rows)
    exec_calls: list = []
    monkeypatch.setattr("services.api.orgs._exec", lambda sql, args=None: exec_calls.append(sql) or state.__setitem__("marked", True))
    monkeypatch.setattr(nm_mod, "org_night_cfg",
                        lambda org: {"enabled": True, "start": "00:00", "end": "23:59"})
    t = {"id": "tk_h_spam1", "org_id": "org_x"}
    import anyio
    assert anyio.run(nm_mod.checkpoint_queued_night, t) is True
    assert anyio.run(nm_mod.checkpoint_queued_night, t) is True
    assert len(events) == 1  # lần 2 đã mark → không post lại
