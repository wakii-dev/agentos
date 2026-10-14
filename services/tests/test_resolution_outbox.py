from __future__ import annotations

import asyncio

from temporalio.exceptions import WorkflowAlreadyStartedError

from services.runtime.resolution_outbox import ResolutionDispatch, dispatch_claimed


class _Outbox:
    def __init__(self):
        self.completed = []
        self.released = []

    def claim_outbox(self, limit):
        assert limit == 2
        return [ResolutionDispatch("good", 1), ResolutionDispatch("bad", 2)]

    def complete_outbox(self, resolution_id, attempt):
        self.completed.append((resolution_id, attempt))

    def release_outbox(self, resolution_id, attempt, error_code):
        self.released.append((resolution_id, attempt, error_code))


class _Client:
    def __init__(self):
        self.starts = []

    async def start_workflow(self, name, resolution_id, **kwargs):
        self.starts.append((name, resolution_id, kwargs))
        if resolution_id == "bad":
            raise ConnectionError("offline")


def test_dispatch_uses_stable_workflow_id_and_acknowledges_only_success():
    outbox, client = _Outbox(), _Client()
    count = asyncio.run(dispatch_claimed(
        outbox, client, limit=2, task_queue="agentops-default"
    ))
    assert count == 1
    assert outbox.completed == [("good", 1)]
    assert outbox.released == [("bad", 2, "ConnectionError")]
    assert client.starts[0] == (
        "ResolutionWorkflow", "good",
        {"id": "resolution:good", "task_queue": "agentops-default"},
    )


def test_already_started_is_acknowledged_after_crash_window():
    outbox = _Outbox()
    outbox.claim_outbox = lambda limit: [ResolutionDispatch("existing", 3)]

    class Client:
        async def start_workflow(self, *args, **kwargs):
            raise WorkflowAlreadyStartedError("resolution:existing", "ResolutionWorkflow")

    count = asyncio.run(dispatch_claimed(
        outbox, Client(), limit=2, task_queue="agentops-default"
    ))
    assert count == 1
    assert outbox.completed == [("existing", 3)]
    assert outbox.released == []
