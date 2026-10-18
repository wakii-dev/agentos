"""Portal v2 explanations contain reviewed operations, never persona names."""
from services.runtime.ai.workflow_presentation import from_setup


def _setup():
    return {
        "output_config": {"filename": "report.xlsx"},
        "built": {
            "columns": [{"output_col": "total", "sources": [{"file": "sales.xlsx", "col": "amount"}]}],
            "intake": {"transforms": [
                {"op": "join", "description": "Ghép theo mã cửa hàng"},
                {"op": "reconcile", "description": "Đối chiếu tổng tiền"},
            ]},
        },
    }


def test_presentation_uses_persisted_build_and_not_worker_names():
    result = from_setup(_setup())
    assert result == {
        "schema_version": 1,
        "overview": "Quy trình dùng 1 nguồn dữ liệu để tạo 1 cột kết quả vào tệp report.xlsx.",
        "steps": ["Ghép các nguồn dữ liệu: Ghép theo mã cửa hàng",
                  "Đối chiếu dữ liệu: Đối chiếu tổng tiền", "Xuất báo cáo report.xlsx"],
    }
    assert "An Trâm" not in str(result)


def test_presentation_requires_a_completed_build():
    assert from_setup({"columns": []}) is None
    assert from_setup({"built": {"columns": []}}) is None


def test_v2_snapshot_is_tenant_scoped_and_does_not_change_workflow_row(pg_store, monkeypatch):
    from types import SimpleNamespace
    from services.api import _v2_workflow_presentation as bridge

    with pg_store._conn() as conn:
        pg_store._exec(
            conn,
            "INSERT INTO workflows (id, name, tenant_id, activated_by_session, definition_json) "
            "VALUES (?, ?, ?, ?, ?)",
            ("wf_presentation_test", "Report", "tenant_a", "session_a", pg_store._json({"steps": []})),
        )
    # Patch the RUNTIME store resolver the bridge must use (``app.get_store``), NOT the
    # bridge's own name: patching ``bridge._get_store`` hid that it resolved to the
    # teams-SESSION store, which has no ``_fetchone`` — the detail route 500'd live.
    from services.api import app as app_module
    monkeypatch.setattr(app_module, "get_store", lambda: pg_store)
    monkeypatch.setattr(bridge, "_get_tenant_id", lambda _p: "tenant_a")
    presentation = from_setup(_setup())
    principal = SimpleNamespace(username="owner")

    bridge.save_snapshot("session_a", "wf_presentation_test", principal, presentation)
    bridge.save_snapshot("session_a", "wf_presentation_test", principal, presentation)
    assert bridge.stored_presentation("wf_presentation_test", "tenant_a") == presentation
    assert bridge.stored_presentation("wf_presentation_test", "tenant_b") is None
    with pg_store._conn() as conn:
        row = pg_store._fetchone(conn, "SELECT * FROM workflows WHERE id = ?", ("wf_presentation_test",))
    assert "presentation_json" not in dict(row)
