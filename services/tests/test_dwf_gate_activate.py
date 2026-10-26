"""Teach activation maps a pre-publish refusal to 409 (mcp-enabler T-6; was a 500).

Route-level, real PG, the production ``/teach/{sid}/activate`` door (fixtures of
``test_routes_teach``). A refusing pre-publish hook stands in for any gate (the credential
gate refuses the same way — ``PublishRefused`` from ``set_published``; its own refusal is
pinned in ``test_dwf_gate_doors``). Red when reverted: drop the ``except PublishRefused``
in ``routes_teach`` → 500.
"""
from __future__ import annotations

import pytest

from services.runtime.workflow_versions import (
    PublishRefused,
    register_pre_publish_hook,
    unregister_pre_publish_hook,
)

from .test_routes_teach import (  # noqa: F401 - pytest fixtures
    _env,
    _published_count,
    _seed_session,
    _seed_worker,
    auth_headers,
    client,
)

HOOK = "dwf_gate_test_refuse"


@pytest.fixture
def refusing_gate():
    def _refuse(_cur, _ctx):
        raise PublishRefused("mcp_credential",
                             "Kỹ năng 'tracker-search' của quy trình 'X' chưa có kết nối "
                             "Tracker — chủ sở hữu cần đăng ký.")

    register_pre_publish_hook(HOOK, _refuse)
    yield
    unregister_pre_publish_hook(HOOK)


def test_activation_refused_by_the_gate_is_409_and_publishes_nothing(
        client, auth_headers, refusing_gate):
    sid, worker_id = _seed_session(), _seed_worker()
    before = _published_count()
    r = client.post(f"/teach/{sid}/activate",
                    json={"workflow_name": "WF chưa kết nối", "schedule_mode": "manual",
                          "worker_id": worker_id}, headers=auth_headers)
    assert r.status_code == 409, r.text
    body = r.json()
    assert "tracker-search" in body["detail"] and "Tracker" in body["detail"]
    assert body.get("reason") == "mcp_credential" or "mcp_credential" in r.text
    assert _published_count() == before
