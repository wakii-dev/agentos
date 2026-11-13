"""``scripts/import_mcp_endpoints.py``: dry-run diff by default, ``--apply`` writes in one
transaction with one audit row per changed row, every refused cell (secret-shaped,
unsafe URL, unknown server, bad header) ⇒ exit 2 and nothing written."""
from __future__ import annotations

import importlib.util
import json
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


# ── --export (spec wf-readiness T-2, R-4, AD-2) ──────────────────────────────

TENANT = "long_chau"


def _seed_server_and_credential(store) -> None:
    """One ``mcp_servers`` row (with a URL, which must NOT leak) + one credential row
    (identity only is exported; two rows ⇒ one DISTINCT pair)."""
    with store._conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
                " token_strategy, delegation_level, transport) "
                "VALUES ('mcps_exp', %s, %s, 'Jira', 'https://jira-uat.example.com', "
                " 'skill_owner_secret', 'L0', 'aegis')", (TENANT, SK))
            for cid in ("c_exp_1", "c_exp_2"):
                cur.execute(
                    "INSERT INTO mcp_credentials (id, tenant_id, owner_sub, server_key, "
                    " vault_ref, expires_at, consent_at, consent_text_version, created_by) "
                    "VALUES (%s, %s, 'owner.sub', %s, 'vault-ref', NOW() + interval '1 day', "
                    " NOW(), 'consent-v1', 'owner.sub')", (cid, TENANT, SK))
        conn.commit()


def test_export_writes_identity_and_status_only(db, tmp_path, capsys, monkeypatch):
    mod = _load()
    assert mod.main([str(_book(tmp_path, GOOD)), "--apply", "--actor", "b.owner"]) == 0
    _seed_server_and_credential(db)
    monkeypatch.setenv("AGENTOS_PLATFORM_ENVIRONMENT", "ci")
    out = tmp_path / "sub" / "endpoints.json"
    capsys.readouterr()
    assert mod.main(["--export", str(out)]) == 0
    assert "exported 3 endpoints, 1 servers, 1 credential pairs" in capsys.readouterr().out
    text = out.read_text(encoding="utf-8")
    assert "://" not in text and "jira-uat" not in text and "vault-ref" not in text
    doc = json.loads(text)
    assert set(doc) == {"generated_at", "environment", "endpoints", "servers", "credentials"}
    assert doc["environment"] == "ci"
    # ci borrows uat's URL + auth (cross_env_of), so the registry marks it "ready" — the
    # same rule resolve_active() relies on in test_apply_writes_all_rows_with_audit_….
    # The export mirrors the registry row; it never re-derives a status (#1608).
    assert {e["environment"]: e["status"] for e in doc["endpoints"]} == {
        env: row["status"] for env, row in _rows(db).items()}
    assert doc["endpoints"] == [
        {"server_key": SK, "environment": "ci", "status": "ready", "base_url_set": False,
         "cross_env_of": "uat"},
        {"server_key": SK, "environment": "prod", "status": "planned", "base_url_set": False,
         "cross_env_of": None},
        {"server_key": SK, "environment": "uat", "status": "ready", "base_url_set": True,
         "cross_env_of": None}]
    assert doc["servers"] == [{"tenant_id": TENANT, "server_key": SK, "transport": "aegis",
                               "enabled": True}]
    assert doc["credentials"] == [{"tenant_id": TENANT, "server_key": SK}]
    # byte-stable apart from the timestamp: sorted keys, indent 2
    again = json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    assert again == text
    assert len(_audits(db)) == 3  # read-only: no audit event added


def test_export_environment_is_null_when_unset(db, tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTOS_PLATFORM_ENVIRONMENT", raising=False)
    out = tmp_path / "endpoints.json"
    assert _load().main(["--export", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["environment"] is None
    assert doc["endpoints"] == [] and doc["credentials"] == []


def test_export_guard_refuses_url_like_strings():
    mod = _load()
    mod.assert_no_url_like({"endpoints": [{"server_key": "x", "note": "no scheme here"}]})
    with pytest.raises(mod.ExportUnsafe, match=r"\$\.servers\[0\]\.transport") as exc:
        mod.assert_no_url_like({"servers": [{"transport": "https://10.1.2.3/mcp"}]})
    assert "10.1.2.3" not in str(exc.value)  # the message names the path, never the value


@pytest.mark.parametrize("argv", [
    ["--export", "out.json", "--render-gateway", "ci"],
    ["--export", "out.json", "--apply", "--actor", "b.owner"],
    ["--export", "out.json", "--actor", "b.owner"],
    [],
])
def test_export_is_exclusive_and_read_only(tmp_path, argv):
    argv = [str(tmp_path / a) if a == "out.json" else a for a in argv]
    with pytest.raises(SystemExit) as exc:
        _load().main(argv)
    assert exc.value.code == 2


def test_export_exclusive_with_workbook(tmp_path):
    with pytest.raises(SystemExit) as exc:
        _load().main([str(_book(tmp_path, GOOD)), "--export", str(tmp_path / "o.json")])
    assert exc.value.code == 2


def test_export_session_is_read_only_and_never_migrates(db, monkeypatch):
    """AD-4: ``--export`` / ``wf_readiness --db`` read on a READ ONLY session, not through
    ``Store()`` (whose first construction applies the schema to the target DB)."""
    import psycopg

    mod = _load()
    monkeypatch.setattr("services.runtime.store.Store",
                        lambda *a, **k: pytest.fail("export must not open Store()"))
    with mod.read_only_conn() as conn:
        mod.export_registry(conn)
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            with conn.cursor() as cur:
                cur.execute("CREATE TABLE wf_readiness_must_not_exist (x int)")


def test_export_cli_without_a_postgres_url_is_1(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTOS_DB_URL", "sqlite:///never.db")
    assert _load().main(["--export", str(tmp_path / "o.json")]) == 1
    assert "postgresql://" in capsys.readouterr().err
    assert not (tmp_path / "o.json").exists()


def test_export_lists_only_active_unexpired_credentials(db, tmp_path):
    """A revoked or expired credential must not read as "connected" (env layer ``ok``)."""
    with db._conn() as conn:
        with conn.cursor() as cur:
            for cid, tenant, status, ttl in (("c_rev", "fptshop", "revoked", "1 day"),
                                             ("c_old", "long_chau", "active", "-1 day"),
                                             ("c_ok", TENANT, "active", "1 day")):
                cur.execute(
                    "INSERT INTO mcp_credentials (id, tenant_id, owner_sub, server_key, "
                    " vault_ref, status, expires_at, consent_at, consent_text_version, "
                    " created_by) VALUES (%s, %s, 'owner.sub', %s, 'vault-ref', %s, "
                    " NOW() + %s::interval, NOW(), 'consent-v1', 'owner.sub')",
                    (cid, tenant, SK, status, ttl))
        conn.commit()
    doc = _load().write_export(tmp_path / "e.json")
    assert doc["credentials"] == [{"tenant_id": TENANT, "server_key": SK}]
