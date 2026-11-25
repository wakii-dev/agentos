"""Portal v2 schedule presentation state must not widen the v1 draft contract."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace


def test_v1_draft_discards_v2_only_schedule_fields(monkeypatch):
    from services.api import routes_teams_drafts as drafts

    updates = {}
    store = SimpleNamespace(update=lambda _sid, **kw: updates.update(kw))
    monkeypatch.setattr(drafts, "_get_tenant_id", lambda _p: "tenant")
    monkeypatch.setattr(drafts, "_get_store", lambda: store)
    monkeypatch.setattr(drafts, "_require_session", lambda *_args, **_kw: {})

    body = drafts.DraftMetaBody(form_draft={
        "schedule": "mỗi ngày lúc 07:00", "scheduleFreq": "monthly", "scheduleTime": "07:00",
    })
    asyncio.run(drafts.patch_draft_meta("s1", body, SimpleNamespace(username="user")))

    assert updates["form_draft"] == {"schedule": "mỗi ngày lúc 07:00"}


def test_v2_draft_keeps_schedule_fields_only_in_v2_setup(monkeypatch):
    from services.api import routes_v2_setup as v2, routes_teams_drafts as drafts, _teams_helpers

    saved = {"v2_setup": {"step": 4}}
    updates = {}
    # store.update returns the new draft_version (D-13); the engine PATCH saw version 6.
    store = SimpleNamespace(update=lambda _sid, **kw: (updates.update(kw), saved.update(kw), 7)[2])
    monkeypatch.setattr(_teams_helpers, "_get_tenant_id", lambda _p: "tenant")
    monkeypatch.setattr(_teams_helpers, "_get_store", lambda: store)
    monkeypatch.setattr(_teams_helpers, "_require_session", lambda *_args, **_kw: saved)
    seen = {}

    async def fake_patch(_sid, body, _p):
        seen["form_draft"] = body.form_draft
        return {"ok": True, "data": {"session_id": "s1", "draft_version": 6}}

    monkeypatch.setattr(drafts, "patch_draft_meta", fake_patch)
    body = drafts.DraftMetaBody(form_draft={
        "schedule": "mỗi tháng lúc 07:00", "scheduleFreq": "monthly", "scheduleTime": "07:00",
    })
    out = asyncio.run(v2.v2_patch_draft("s1", body, SimpleNamespace(username="user")))

    assert seen["form_draft"] == {"schedule": "mỗi tháng lúc 07:00"}
    assert updates["v2_setup"] == {"step": 4, "scheduleFreq": "monthly", "scheduleTime": "07:00"}
    # S1-I (S1-F request 6): the second write's version, never one behind (409 next PATCH).
    assert out["data"]["draft_version"] == 7


def test_v2_draft_projects_schedule_fields_without_changing_v1_response(monkeypatch):
    from services.api import routes_v2_setup as v2, routes_teams_drafts as drafts, _teams_helpers

    classic = {"ok": True, "data": {"form_draft": {"schedule": "mỗi tháng lúc 07:00"}}}

    async def fake_get(_sid, _principal):
        return {"ok": True, "data": dict(classic["data"])}

    monkeypatch.setattr(drafts, "get_draft", fake_get)
    monkeypatch.setattr(_teams_helpers, "_get_tenant_id", lambda _p: "tenant")
    monkeypatch.setattr(_teams_helpers, "_get_store", lambda: object())
    monkeypatch.setattr(_teams_helpers, "_require_session", lambda *_args, **_kw: {
        "v2_setup": {"scheduleFreq": "monthly", "scheduleTime": "07:00"},
    })

    # 9ab079a7 (#1716): the read policy asks the principal whether it is an admin.
    out = asyncio.run(v2.v2_get_draft("s1", SimpleNamespace(username="user", is_admin=False)))

    assert out["data"]["form_draft"]["scheduleFreq"] == "monthly"
    assert classic["data"]["form_draft"] == {"schedule": "mỗi tháng lúc 07:00"}


def test_trial_error_meta_keeps_v1_code_without_v2_resolution_hints():
    from services.runtime.specs.trial import _error_meta
    from services.runtime.operations._derive_dates import MissingDateFormats

    exc = MissingDateFormats("missing format", ["date"], kind="derive_column")
    classic = _error_meta(exc)
    enhanced = _error_meta(exc, include_resolution_hints=True)

    assert classic["error_code"] == "derive_column"
    assert classic["missing_date_formats"] == ["date"]
    assert "column" not in classic
    assert enhanced["error_code"] == "DATE_FORMAT_NEEDED"
    assert enhanced["column"] == "date"
