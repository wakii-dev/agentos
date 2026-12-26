"""D2-HARNESS (tk_1c1c1de4ab) — retention flag tests."""

from __future__ import annotations

import time

import pytest

from services.api import retention
from services.api.orgs import _exec


def test_flag_old_rows_old_flagged_moi_khong(monkeypatch: pytest.MonkeyPatch) -> None:
    now_ms = int(time.time() * 1000)
    import anyio
    rows = [
        {"org_id": "org_r", "retention": {"task_days": 180, "message_days": 90}},
    ]
    tickets = [
        {"id": "t_old", "created_at": now_ms - 200 * 86400 * 1000},
        {"id": "t_new", "created_at": now_ms - 10 * 86400 * 1000},
    ]
    monkeypatch.setattr(retention, "_last_run_day", None)
    monkeypatch.setattr("services.api.harness_watch._rows", lambda *a, **k: rows)
    flagged: list[tuple] = []
    monkeypatch.setattr("services.api.orgs._exec", lambda sql, args=None: flagged.append(args) if "retention_flagged_at=" in str(sql) else None)
    # count(*) trả theo tickets fixture: 1 row cũ chưa flag
    monkeypatch.setattr("services.api.harness_watch._rows",
                        lambda *a, **k: rows if a and "org_settings" in str(a[0]) else [{"n": 1}])
    n = anyio_run(retention.flag_old_rows)
    assert n == 1
    assert flagged and abs(flagged[0][2] - (now_ms - 180 * 86400 * 1000)) < 60_000  # cutoff = task_days 180


def test_flag_old_rows_day_gate_1_lan_ngay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(retention, "_last_run_day", time.strftime("%Y-%m-%d"))
    assert anyio_run(retention.flag_old_rows) == 0  # đã chạy hôm nay → 0, không query


def anyio_run(coro_fn, *args):
    import anyio
    return anyio.run(coro_fn, *args)
