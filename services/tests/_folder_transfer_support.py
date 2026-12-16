"""A machine, a destination and a run for the ``folder_transfer`` tests.

The machine and the destination are the two outside systems, so they copy what was read in
the real code, bad behaviour included:

* :class:`Machine` — ``apps/cowork/src-tauri/src/folder_jobs.rs`` behind the gateway: leases
  through ``jobs.lease_next`` (the real SQL), refuses a changed or oversized file, keeps a
  sent mark per ``transfer_id`` and answers "sent" again without sending, moves only a file
  it has a mark for, never overwrites, loses its answer when told to.
* :class:`Destination` — a presigned store: counts every body it stores, 403 once a link has
  expired. It does NOT de-duplicate: the second copy of a file is stored and visible.
* :class:`Shelf` — the same behind a form link and a confirm call, as the API document of the
  first real one says: a file nobody confirms is in no record, a confirmation may be repeated,
  errors are ``{success, errorCode, message}`` under an HTTP status.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import unicodedata
from typing import Any

from services.runtime import devices
from services.runtime.activities import device_result
from services.runtime.activities import folder_transfer as activity
from services.runtime.activities import folder_transfer_confirm, folder_transfer_tools
from services.runtime.activities.mcp_call import McpCallActivityError
from services.runtime.devices import artifacts, features, folder_jobs, jobs

from ._de_support import OWNER, TENANT, seed_device

WORKFLOW, VERSION, RUN = "wf_gui_ho_so", "wfv_gui_ho_so", "run_gui_1"
HOST = "files.example.test"
GRANT = "grn_ho_so"
DONE = "Đã xong"
STEP = "gui-file"
DEFINITION: dict[str, Any] = {"id": WORKFLOW, "steps": [
    {"id": "doc-thu-muc", "type": "activity", "activity": "edge_dispatch",
     "inputs": {"kind": "file_list", "done_dir": DONE}},
    {"id": "duyet", "type": "approval", "guard": "True", "depends_on": ["doc-thu-muc"]},
    {"id": STEP, "type": "activity", "activity": "folder_transfer", "depends_on": ["duyet"],
     "inputs": {"server": "store", "tool": "issue_link"}}]}


def seed(store: Any, *, run_id: str = RUN, approved: bool = True) -> str:
    now = store._now()
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
               "created_by, definition_json, created_at, updated_at) "
               "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING",
            (WORKFLOW, "Gửi hồ sơ", "hr", "published", TENANT, OWNER, OWNER,
             store._json(DEFINITION), now, now))
        store._exec(
            c, "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
               "definition_json, published_by) VALUES (?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING",
            (VERSION, WORKFLOW, TENANT, "1.0.0", store._json(DEFINITION), OWNER))
        store._exec(
            c, "INSERT INTO runs (run_id, tenant_id, workflow_id, workflow_version_id, status, "
               "initiator, inputs_json, started_at) VALUES (?,?,?,?,'running',?,?,?)",
            (run_id, TENANT, WORKFLOW, VERSION, f"user:{OWNER}", store._json({}), now))
        if approved:
            store._exec(
                c, "INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json, "
                   "decided_by, decided_at, created_at) "
                   "VALUES (?,?,'duyet','approved','{}'::jsonb,?,NOW(),NOW())",
                (f"appr_{run_id}", run_id, OWNER))
    return run_id


def ready_device(store: Any, *, forms: bool = False, hosts: Any = (HOST,)) -> str:
    device_id = seed_device(store, capabilities=[
        "file.read", "file.upload", "file.write", "record_web", "replay_web"])
    with store._conn() as c:
        features.announce(store, c, device_id=device_id,
                          features=list(features.FEATURE_VALUES[:2 if forms else 1]))
    features.set_upload_hosts(store, TENANT, list(hosts))
    return device_id


class Destination:
    def __init__(self) -> None:
        self.stored: list[str] = []
        self.issued: list[dict] = []
        self.expired: set[str] = set()

    def put(self, url: str, name: str) -> str | None:
        if url in self.expired:
            return "http_403"
        self.stored.append(unicodedata.normalize("NFC", name))
        return None


class Shelf(Destination):
    """``records``: what a person at the destination sees. ``answers``: error codes the next
    confirmations get instead, oldest first (``"lost"`` = taken, and the answer never came)."""

    LINK = {"url_field": "data.upload.url", "method_field": "data.upload.method",
            "form_field": "data.upload.fields", "form_file_field": "data.upload.fileField"}
    CONFIRM = {"tool": "confirm_file", "argument_fields": {"employee_code": "ma_nv"},
               "arguments": {"category": "KSK"}, "receipt_fields": {"file_id": "data.fileId"},
               "not_received_codes": ["FILE_NOT_FOUND"]}

    def __init__(self) -> None:
        super().__init__()
        self.held: dict[str, str] = {}  # file id → name
        self.records: dict[str, str] = {}
        self.confirmed: list[dict] = []
        self.answers: list[str] = []

    def put(self, url: str, name: str) -> str | None:
        refused = super().put(url, name)
        if not refused:
            self.held[url.rsplit("/", 1)[1]] = self.stored[-1]
        return refused

    def link(self, call: dict) -> dict:
        file_id = f"f{len(self.issued)}"
        return {"success": True, "data": {"fileId": file_id, "upload": {
            "method": "POST", "url": f"https://{HOST}/kho/{file_id}", "fileField": "file",
            "fields": {"key": f"tmp/{file_id}", "policy": "cG9saWN5" * 300}}}}

    @staticmethod
    def error(status: int, code: str, message: str = "") -> McpCallActivityError:
        body = {"success": False, "errorCode": code, "message": message}
        text = f"call failed, status: {status}, response: {json.dumps(body, ensure_ascii=False)}"
        return McpCallActivityError(f"store.x báo lỗi: {text[:300]}", reason="http",
                                    upstream_code=f"{status}:{code}")

    def confirm(self, call: dict) -> dict:
        self.confirmed.append(call)
        file_id, said = call["arguments"]["file_id"], self.answers and self.answers.pop(0)
        if isinstance(said, str) and said != "lost":
            raise self.error(*{"INTERNAL_ERROR": (500, said), "": (429, ""),
                               "FORBIDDEN": (403, said),
                               "TOO_MANY_REQUESTS": (429, said)}.get(said, (400, said)))
        if file_id not in self.held:
            raise self.error(404, "FILE_NOT_FOUND")
        self.records[file_id] = self.held[file_id]
        if said == "lost":
            raise McpCallActivityError("x", reason="timeout", code="outcome_unknown")
        return {"success": True}


class Machine:
    """The person's laptop. ``files``: ``{name on disk: (bytes, modified_at)}``."""

    def __init__(self, store: Any, device_id: str, files: dict[str, tuple[int, int]],
                 destination: Destination) -> None:
        self.store, self.device_id, self.files = store, device_id, dict(files)
        self.destination, self.marks = destination, {}
        self.done: dict[str, tuple[int, int]] = {}
        self.online, self.seq, self.handled = True, 0, 0
        self.refuse: dict[str, str] = {}      # name → error code
        self.degrade: dict[str, str] = {}     # kind → degrade_reason (the enforcer's)
        self.silent_after_send: set[str] = set()
        self.payloads: list[dict] = []        # every `file_upload`, as the machine got it
        self.says: dict[str, list[str]] = {}  # name → codes answered although it sent the file

    def listing(self) -> dict:
        files = [{"name": n, "bytes": b, "modified_at": m}
                 for n, (b, m) in sorted(self.files.items())]
        return {"grant_id": GRANT, "count": len(files), "skipped_hidden": 1,
                "skipped_dirs": 1, "files": files}

    def step(self) -> bool:
        """One gateway tick: lease one job, do it, report it."""
        if not self.online:
            return False
        with self.store._conn() as c:
            devices.touch_presence(self.store, c, device_id=self.device_id)
            job = jobs.lease_next(self.store, c, device_id=self.device_id, lease_id="l")
        if job is None:
            return False
        self.handled += 1
        answer = self._do(job["kind"], job["payload"])
        if answer is None:
            return True
        self.seq += 1
        with self.store._conn() as c:
            jobs.report(self.store, c, job_id=job["job_id"], device_id=self.device_id,
                        seq=self.seq, **answer)
        return True

    def _do(self, kind: str, p: dict) -> dict | None:
        if kind in self.degrade:
            return {"status": "degraded", "degrade_reason": self.degrade[kind]}
        failed = lambda code: {"status": "failed", "error": code}  # noqa: E731
        name = p.get("name")
        if kind == "file_list":
            return {"status": "succeeded"}
        if kind == "file_upload":
            self.payloads.append(p)
            if self.marks.get(p["transfer_id"]) == name:
                return {"status": "succeeded"}
            if name in self.refuse:
                return failed(self.refuse[name])
            if self.files.get(name) != (p["bytes"], p["modified_at"]):
                return failed("file_changed")
            if p["bytes"] > p["max_bytes"]:
                return failed("too_large")
            refused = self.destination.put(p["external_upload"]["url"], name)
            if refused:
                return failed(refused)
            if name in self.silent_after_send:
                return None
            if self.says.get(name):
                return failed(self.says[name].pop(0))
            self.marks[p["transfer_id"]] = name
            return {"status": "succeeded"}
        if self.marks.get(p["transfer_id"]) != name and \
                self.files.get(name) != tuple(p.get("confirmed", {}).values()):
            return failed("not_sent_from_here")
        if name in self.done:
            return failed("name_taken")
        self.done[name] = self.files.pop(name)
        return {"status": "succeeded"}

    async def live(self) -> None:
        while True:
            self.step()
            await asyncio.sleep(0.002)


def list_job(store: Any, machine: Machine, *, run_id: str = RUN) -> str:
    """The run's finished ``file_list`` job, through the real request/attach/report path."""
    with store._conn() as c:
        job = folder_jobs.create_list_request(
            store, c, tenant_id=TENANT, run_id=run_id, step_id="doc-thu-muc",
            payload={"level": 1, "done_dir": DONE}, user_scope=OWNER, timeout_s=3600)
        store._exec(c, "UPDATE edge_jobs SET status = 'succeeded', degrade_reason = NULL, "
                       "device_id = ?, payload = payload || ?::jsonb, result_ref = ? "
                       "WHERE job_id = ?",
                    (machine.device_id, store._json({"grant_id": GRANT, "policy_version": 1}),
                     store._json({"object_key": f"edge/x/{run_id}/l", "sha256": "0" * 64,
                                  "bytes": 1}), job["job_id"]))
    return job["job_id"]


def install(monkeypatch: Any, machine: Machine, *, link: Any = None) -> None:
    """Stub what is outside this process: the object store and the link tool."""
    body = json.dumps(machine.listing()).encode()
    monkeypatch.setattr(device_result, "_read_object", lambda key, **_: body)
    monkeypatch.setattr(artifacts, "_stored_size", lambda key: 1)
    monkeypatch.setattr(activity, "POLL_SECONDS", 0.005)
    monkeypatch.setattr(activity, "RETRY_DELAYS_S", (0, 0))

    shelf = machine.destination
    if link is None and isinstance(shelf, Shelf):
        link = shelf.link

    async def issue(ctx: Any, **call: Any) -> dict:
        if call["tool"] == Shelf.CONFIRM["tool"]:
            return {"output": shelf.confirm(call)}
        machine.destination.issued.append(call)
        if link is not None:
            answer = link(call)
            if isinstance(answer, Exception):
                raise answer
            if answer is not None:
                return {"output": answer}
        n = len(machine.destination.issued)
        return {"output": {"url": f"https://{HOST}/up/{n}?X-Amz-Signature=bi-mat-{n}",
                           "headers": {"content-type": "application/pdf"}}}

    monkeypatch.setattr(folder_transfer_tools, "mcp_call", issue)
    monkeypatch.setattr(folder_transfer_confirm, "CONFIRM_DELAYS_S", (0, 0))
    monkeypatch.setattr(folder_transfer_confirm, "CONFIRM_EVERY_SECONDS", 0.005)
    monkeypatch.setattr(folder_transfer_confirm, "CONFIRM_WAIT_SECONDS", 0.5)


def rows(names: Any) -> list[dict]:
    return [{"name": n, "ma_nv": n.split("-", 1)[0]} for n in names]


async def transfer(store: Any, machine: Machine, *, run_id: str = RUN, job_id: str | None = None,
                   run_machine: bool = True, paced: bool = False, **inputs: Any) -> dict:
    """One attempt of the step, the machine alive beside it."""
    body = {"folder_job": job_id or list_job(store, machine, run_id=run_id), "server": "store",
            "tool": "issue_link", "destination": "store.issue_link",
            "argument_fields": {"employee_code": "ma_nv"},
            "rate_per_minute": 600, **inputs}
    alive = asyncio.create_task(machine.live()) if run_machine else None
    original = folder_transfer_tools.DestinationTools._pace

    async def unpaced(self: Any) -> None:
        return None

    if not paced:
        folder_transfer_tools.DestinationTools._pace = unpaced
    try:
        return await asyncio.wait_for(
            activity.folder_transfer({"store": store, "run_id": run_id, "task_id": STEP,
                                      "vars": {"chain": TENANT}}, **body), 60)
    finally:
        folder_transfer_tools.DestinationTools._pace = original
        if alive is not None:
            alive.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await alive


def ledger_rows(store: Any) -> dict[str, dict]:
    with store._conn() as c:
        return {r["name_key"]: dict(r) for r in store._fetchall(
            c, "SELECT * FROM file_transfers ORDER BY name_key", ())}
