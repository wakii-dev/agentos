"""``scripts/import_mcp_endpoints.py``: dry-run diff by default, ``--apply`` writes in one
transaction with one audit row per changed row, every refused cell (secret-shaped,
unsafe URL, unknown server, bad header) ⇒ exit 2 and nothing written."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "docs" / "integrations" / "_tools"))
import mcp_endpoint_sheet as sheet  # noqa: E402

from services.runtime.tools import mcp_endpoints as reg  # noqa: E402

SK = "jira-confluence"


def _load():
    spec = importlib.util.spec_from_file_location(
        "import_mcp_endpoints", ROOT / "scripts" / "import_mcp_endpoints.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # @dataclass resolves its module by name
    spec.loader.exec_module(mod)
    return mod


def _book(tmp_path: Path, rows: list[dict], *, extra_col: str | None = None) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet.SHEET_NAME
    cols = list(sheet.COLUMNS) + ([extra_col] if extra_col else [])
    ws.append(cols)
    ws.append([sheet.HELP.get(c, "") for c in cols])          # the builder's help row
    for row in rows:
        ws.append([row.get(c, "") for c in cols])
    path = tmp_path / "filled.xlsx"
    wb.save(path)
    return path


GOOD = [
    {"server_key": SK, "environment": "uat", "base_url": "https://jira-uat.example.com",
     "auth_method": "pat", "credential_headers": "X-Jira-Token, X-Confluence-Token",
     "test_account": "svc.agentos", "rate_limit": "60/phút"},
    {"server_key": SK, "environment": "ci", "cross_env_of": "uat",
     "notes": "Jira không có CI"},
    {"server_key": SK, "environment": "prod", "notes": "chờ B"},
]


@pytest.fixture
def db(pg_store, monkeypatch):
    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: pg_store)
    return pg_store


def _rows(store) -> dict:
    with store._conn() as conn:
        return {r["environment"]: r for r in reg.list_endpoints(conn) if r["server_key"] == SK}


def _audits(store) -> list[dict]:
    return [e for e in store.list_audit(page_size=200)[0]
            if e.get("event_type") == "admin.mcp.endpoint_upsert"]


def test_dry_run_shows_the_diff_and_writes_nothing(db, tmp_path, capsys):
    code = _load().main([str(_book(tmp_path, GOOD))])
    out = capsys.readouterr().out
    assert code == 0
    assert "create    jira-confluence/uat" in out and "dry-run: nothing written" in out
    assert _rows(db) == {} and _audits(db) == []


def test_apply_writes_all_rows_with_audit_then_reruns_unchanged(db, tmp_path, capsys,
                                                                monkeypatch):
    mod = _load()
    book = _book(tmp_path, GOOD)
    assert mod.main([str(book), "--apply", "--actor", "b.owner"]) == 0
    rows = _rows(db)
    assert rows["uat"]["credential_headers"] == ["X-Jira-Token", "X-Confluence-Token"]
    assert rows["uat"]["status"] == "ready" and rows["uat"]["source"] == "import"
    assert rows["ci"]["cross_env_of"] == "uat" and rows["prod"]["status"] == "planned"
    audits = _audits(db)
    assert len(audits) == 3 and {a["actor"] for a in audits} == {"b.owner"}
    assert all(a["payload"]["source"] == "import" for a in audits)
    monkeypatch.setenv("AGENTOS_PLATFORM_ENVIRONMENT", "ci")
    with db._conn() as conn:
        assert reg.resolve_active(conn, SK).base_url == "https://jira-uat.example.com"
    capsys.readouterr()
    assert mod.main([str(book), "--apply", "--actor", "b.owner"]) == 0
    assert "unchanged jira-confluence/uat" in capsys.readouterr().out
    assert len(_audits(db)) == 3  # nothing changed ⇒ no new audit


def _secret_rows() -> list[dict]:
    return [{**GOOD[0], "test_account": "svc.agentos", "notes": "pass" + "word: hunter2"}]


@pytest.mark.parametrize("rows,extra,needle", [
    (_secret_rows(), None, "cột notes: trông như thông tin bí mật (password_cue)"),
    ([{**GOOD[0], "test_account": "svc.agentos:hunter2"}], None, "cột test_account"),
    ([{**GOOD[0], "base_url": "https://10.1.2.3"}], None, "cột base_url"),
    ([{**GOOD[0], "base_url": "http://jira.example.com"}], None, "cột base_url"),
    ([{**GOOD[0], "server_key": "no-such-system"}], None, "chưa đăng ký"),
    ([{**GOOD[0], "credential_headers": "Authorization"}], None, "cột credential_headers"),
    ([{**GOOD[0], "environment": "staging"}], None, "cột environment"),
    ([GOOD[0], GOOD[0]], None, "trùng dòng"),
    ([{**GOOD[0], "token": "gl" + "pat-" + "A1b2C3d4E5f6G7h8I9j0"}], "token", "cột token"),
])
def test_refused_workbook_exits_2_and_writes_nothing(db, tmp_path, capsys, rows, extra, needle):
    code = _load().main([str(_book(tmp_path, rows + [GOOD[2]], extra_col=extra)),
                         "--apply", "--actor", "b.owner"])
    err = capsys.readouterr().err
    assert code == 2, err
    assert needle in err
    assert "hunter2" not in err and "A1b2C3d4" not in err
    assert _rows(db) == {} and _audits(db) == []


def test_missing_sheet_or_column(db, tmp_path, capsys):
    mod = _load()
    wb = Workbook()
    wb.active.title = "Hệ thống"
    p = tmp_path / "x.xlsx"
    wb.save(p)
    assert mod.main([str(p)]) == 2
    wb = Workbook()
    wb.active.title = sheet.SHEET_NAME
    wb.active.append(["server_key", "environment"])
    wb.save(p)
    assert mod.main([str(p)]) == 2
    assert "thiếu cột" in capsys.readouterr().err


def test_apply_requires_actor(db, tmp_path):
    with pytest.raises(SystemExit):
        _load().main([str(_book(tmp_path, GOOD)), "--apply"])


def test_render_gateway(db, tmp_path, capsys):
    mod = _load()
    assert mod.main([str(_book(tmp_path, GOOD)), "--apply", "--actor", "b.owner"]) == 0
    capsys.readouterr()
    assert mod.main(["--render-gateway", "ci"]) == 0
    out = capsys.readouterr().out
    assert '"allowed_host": "jira-uat.example.com"' in out and '"cross_env": true' in out
