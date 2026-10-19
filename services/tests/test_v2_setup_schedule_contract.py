import asyncio
from types import SimpleNamespace


def test_v2_update_schedule_forwards_to_tenant_scoped_engine(monkeypatch):
    from services.api import routes_v2_setup, routes_workflows_schedule

    principal = SimpleNamespace(username="finance.lead")
    body = routes_workflows_schedule.ScheduleUpdateBody(
        schedule_mode="auto",
        schedule="mỗi ngày lúc 07:00",
    )
    seen = {}

    async def fake_update_schedule(workflow_id, update_body, actor):
        seen.update(workflow_id=workflow_id, body=update_body, actor=actor)
        return {"workflow_id": workflow_id, "schedule_mode": "auto"}

    monkeypatch.setattr(routes_workflows_schedule, "update_schedule", fake_update_schedule)

    result = asyncio.run(routes_v2_setup.v2_update_schedule("wf_123", body, principal))

    assert result == {"workflow_id": "wf_123", "schedule_mode": "auto"}
    assert seen == {"workflow_id": "wf_123", "body": body, "actor": principal}


def test_v2_monthly_schedule_is_converted_before_shared_handler(monkeypatch):
    from services.api import routes_v2_setup, routes_workflows_schedule

    body = routes_workflows_schedule.ScheduleUpdateBody(
        schedule_mode="auto", schedule="mỗi tháng lúc 07:00",
    )
    seen = {}

    async def fake_update_schedule(_workflow_id, forwarded, _principal):
        seen["schedule"] = forwarded.schedule
        return {"ok": True}

    monkeypatch.setattr(routes_workflows_schedule, "update_schedule", fake_update_schedule)
    asyncio.run(routes_v2_setup.v2_update_schedule("wf_123", body, SimpleNamespace(username="user")))

    assert seen["schedule"] == "0 7 1 * *"
    assert body.schedule == "mỗi tháng lúc 07:00"


def test_v2_activate_monthly_schedule_and_owner_reach_the_teach_door(monkeypatch):
    """Facade chuyển tiếp lịch đã quy đổi **và** chủ sở hữu tới cửa dạy việc.

    Cửa duy nhất là ``routes_teach.activate_taught_workflow`` (O-7): nó mới bắt
    buộc + xác thực ``worker_id``. ``with_v2_monthly_schedule`` dùng
    ``model_copy``, nên test này cũng ghim việc bản sao KHÔNG đánh rơi
    ``worker_id`` trên đường đi (nuốt chủ ⇒ quy trình vô chủ ⇒ đỏ)."""
    from services.api import routes_v2_setup_build, routes_teach, _v2_workflow_presentation

    body = routes_teach.TeachActivateBody(
        schedule="mỗi tháng lúc 07:00", schedule_mode="auto", workflow_name="Sales",
        worker_id="wk_chu_so_huu",
    )
    seen = {}

    async def fake_activate(_session_id, forwarded, _principal):
        seen["schedule"] = forwarded.schedule
        seen["worker_id"] = forwarded.worker_id
        return {"ok": True, "data": {"workflow_id": "wf_123"}}

    monkeypatch.setattr(routes_v2_setup_build, "activate_taught_workflow", fake_activate)
    monkeypatch.setattr(_v2_workflow_presentation, "setup_presentation", lambda *_: ({}, {"overview": "x", "steps": []}))
    monkeypatch.setattr(_v2_workflow_presentation, "save_snapshot", lambda *_: None)
    asyncio.run(routes_v2_setup_build.v2_activate("s1", body, SimpleNamespace(username="user")))

    assert seen["schedule"] == "0 7 1 * *"
    assert seen["worker_id"] == "wk_chu_so_huu"
    assert body.schedule == "mỗi tháng lúc 07:00"
