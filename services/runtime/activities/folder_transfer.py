"""``folder_transfer`` — send the files of one folder on a person's machine to an outside
system, each through a link that system issues (spec ``cowork-folder-transfer`` R-3…R-7,
D-7, D-9…D-12, D-14, D-26…D-29; ADR-0113).

Harness mapping (rules G0): **Orchestration** over **Governance**. One activity walks the
whole folder; its memory is the ledger (``devices/file_transfers``), not Temporal's history,
so a folder of any size is one step and a restart goes on where it stopped. For each file:

    begin → link (``folder_transfer_tools``) → ``file_upload`` job on the machine that listed
    the folder → confirm, when the step declares it (``folder_transfer_confirm``) →
    ``file_move`` job

What keeps it safe, each in one place:

* **Approval.** The step is a governed write (``tools/mcp_gate``): a definition without an
  enforced approval before it cannot be published. It is checked again here, against the
  decision of THIS run, before the first link is asked for.
* **Which folder.** Read from the run's own ``file_list`` job and the listing it uploaded,
  never from the step's inputs: a definition cannot point at another machine or folder.
* **The link is a secret.** ``mcp_call`` runs with ``store_output=False``, so neither the
  ledger row nor the audit event has it; it lives in ``edge_jobs.payload`` until the job ends
  (a trigger removes it, ``migrations/file_transfers``).
* **Never twice.** See ``devices/file_transfers``. A lost answer ends as ``uncertain``, or is
  settled by asking the destination when the step declares ``confirm``.

A refused file does not stop the others. Three files in a row failing for a reason that is
not about the file (tool or destination down), or without a clear answer, do: the step raises
a retryable error and resumes later; after ``UNCERTAIN_LIMIT`` unclear answers it stops. A
reason that would refuse every file (folder withdrawn, host not declared) ends the sending and
still gives the report.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from temporalio.exceptions import ApplicationError

from .. import devices
from ..devices import features, file_transfers as ledger, jobs as jobs_module
from ..metrics.folder_transfer_metrics import FILES, SEND_SECONDS
from . import register
from . import folder_transfer_plan as planning
from ._db_uow import activity_audit, activity_connection
from ._edge_outcome import EdgeDispatchError, raise_for
from ._heartbeat import heartbeating
from .edge_dispatch_kinds import lifecycle, resolve_run
from .folder_listing import listing_outputs
from .folder_transfer_confirm import ConfirmMixin
from .folder_transfer_refusal import NOT_CONFIRMED, RETRY_CODES, STOP_CODES, Refused
from .folder_transfer_tools import DestinationTools

logger = logging.getLogger("agentos.runtime.activities.folder_transfer")

POLL_SECONDS = 1.0
#: Waits before another try of the SAME file, so a file gets at most three.
RETRY_DELAYS_S = (5, 20)
#: This many files in a row failing for a reason outside the file = the other side is down.
OUTAGE_STREAK = 3
#: This many files in a row, sent just now, that this person may not confirm ⇒ stop sending.
#: One alone must not, nor files sent earlier: they keep their receipts, so they would hold back
#: the rest of the folder in every run.
DENIED_STREAK = 2
#: This many files in a row with no clear answer ⇒ stop for this run. Every further try could
#: leave one more file a person must look up by hand.
UNCERTAIN_LIMIT = 10
#: How long the last moves may take once everything is sent (the laptop may be closed).
MOVE_WAIT_SECONDS = 30 * 60
#: Level of the per-file jobs on the host (``edge_dispatch.DEFAULT_LEVEL_BY_KIND``).
JOB_LEVEL = 2


class FolderTransferPaused(RuntimeError):
    """The other side is not answering: Temporal runs the step again and the ledger resumes."""


def _started_at() -> datetime:
    """When this step was first scheduled (the same on every attempt)."""
    from temporalio import activity

    return (activity.info().scheduled_time if activity.in_activity()
            else datetime.now(timezone.utc))


class _Transfer(ConfirmMixin):
    """One run of the step. Holds no state a restart would miss."""

    def __init__(self, ctx: dict, store: Any, *, run_id: str, step_id: str) -> None:
        self.ctx, self.store, self.run_id, self.step_id = ctx, store, run_id, step_id
        self.started = _started_at()
        self.deadline = self.started + timedelta(days=1)  # the plan's own, once it is read
        self.forms = False  # did the machine announce ``folder_transfer_form`` (D-29)
        self.moves: dict[str, tuple[dict, str]] = {}  # name_key → (row, job_id)
        self.results: dict[str, tuple[str, str | None]] = {}
        self.words: dict[str, tuple[str, bool]] = {}  # the system's own, and "may be there"
        self.rows: dict[str, dict] = {}

    def open(self, inputs: dict) -> None:
        """Everything that can be refused is refused here, before the first link."""
        from ..tools.mcp_external_call import zone_lookup

        with activity_connection(self.ctx, self.store) as connection:
            self.tenant, self.user = resolve_run(self.store, connection, self.run_id, self.ctx)
            self._assert_approved(connection)
            job = self._list_job(connection, inputs.get("folder_job"))
            run = dict(self.store._fetchone(
                connection, "SELECT workflow_id FROM runs WHERE run_id = ?", (self.run_id,)))
            if zone_lookup(connection, self.tenant)(str(inputs.get("server"))) == "external":
                # Such a write is sent once per step (``mcp_call``); this one needs one per file.
                raise planning.PlanError("Công cụ xin địa chỉ nhận file không được nằm ở vùng "
                                         "ngoài công ty.")
        key = str((job.get("result_ref") or {}).get("object_key") or "")
        listing = listing_outputs(job, key)
        self.device = job["device_id"]
        self.grant, self.done_dir = listing["grant_id"], str(listing["done_dir"] or "")
        self.plan = planning.build(inputs, listing["files"])
        for file in listing["files"]:  # a missing column is found now, not at file 700
            if file["name"] in self.plan.to_send:
                self.plan.arguments_for(file)
                if self.plan.confirm:
                    self.plan.arguments_for(file, self.plan.confirm)
        self.deadline = self.started + timedelta(seconds=self.plan.timeout_s)
        self.tools = DestinationTools(
            self.ctx, self.plan, run_id=self.run_id, step_id=self.step_id,
            tenant=self.tenant, hosts=features.upload_hosts(self.store, self.tenant),
            late=self._late)
        wanted = [{**f, "name": f.get("disk_name") or f["name"]}
                  for f in listing["files"] if f["name"] in self.plan.to_send]
        with activity_connection(self.ctx, self.store) as connection:
            self.rows = ledger.open_batch(
                self.store, connection, tenant_id=self.tenant,
                workflow_id=str(run["workflow_id"]), user_sub=self.user,
                destination=self.plan.destination, run_id=self.run_id, step_id=self.step_id,
                device_id=self.device, files=wanted, confirms=self.plan.confirm is not None)
            self._read_forms(connection)
            connection.commit()

    def _assert_approved(self, connection: Any) -> None:
        from ..tools.mcp_approval_audit import gating_approval

        if not gating_approval(connection, run_id=self.run_id, step_id=self.step_id):
            raise ApplicationError(
                "Chưa có người duyệt danh sách file của lượt chạy này. Không gửi file nào.",
                type="FolderTransferNotApproved", non_retryable=True)

    def _list_job(self, connection: Any, job_id: Any) -> dict:
        try:
            job = jobs_module.get_job(self.store, connection, job_id=job_id,
                                      tenant_id=self.tenant)
            if (job["run_id"], job["kind"], job["status"]) == (
                    self.run_id, "file_list", "succeeded"):
                devices.get_device(self.store, connection, device_id=job["device_id"],
                                   tenant_id=self.tenant, user_sub=self.user)
                return job
        except (jobs_module.DeviceJobError, devices.DeviceRegistryError):
            pass
        raise planning.PlanError(
            "`folder_job` phải là `job_id` của bước đọc thư mục đã xong trong lượt này.")

    # ── the folder ──────────────────────────────────────────────────────────

    async def run(self) -> dict[str, Any]:
        stop: str | None = None
        silent, unsent = 0, []  # in a row: files nobody can vouch for, rows known not sent
        denied = 0  # in a row: confirmations refused for a reason that may hold for all
        waiting: dict[str, dict] = {}  # sent, and the destination has not said it took them
        for key in self.plan.to_send:
            row = self.rows[key]
            if row["busy"]:
                self._result(key, planning.FAILED, "busy")
                continue
            sent_before = row["state"] in (*ledger.SENT_STATES, ledger.UNCERTAIN)
            try:
                state, code = await self._send(row, stop)
            except Refused as refused:
                if refused.final:  # an answer about the file: this person may ask
                    denied = 0
                if refused.code != NOT_CONFIRMED:
                    stop = refused.code if refused.stop else stop
                elif refused.outside:
                    waiting[key] = row
                elif refused.stop and not sent_before:
                    denied += 1
                    stop = "destination_down" if denied >= DENIED_STREAK else stop
                if refused.sent and not (refused.outside or refused.stop or sent_before):
                    silent += 1  # sent now, and it may be there
                    stop = stop or ("destination_down" if silent >= UNCERTAIN_LIMIT else None)
                if refused.outside:
                    unsent.append(row)
                    if silent + len(unsent) >= OUTAGE_STREAK:
                        stop = self._pause(unsent, refused.code)
                if refused.code != "busy":  # another run's file: its row is not ours to write
                    self._mark(row, ledger.FAILED, refused.code)
                self._result(key, planning.FAILED, refused.code, refused)
                continue
            if state == ledger.UNCERTAIN:
                self._result(key, planning.FAILED, "uncertain")
                if row["run_id"] != self.run_id:
                    continue  # an earlier run's: says nothing about the destination today
                silent += 1
                if silent >= UNCERTAIN_LIMIT:
                    stop = stop or "destination_down"
                elif silent + len(unsent) >= OUTAGE_STREAK and row["state"] != state:
                    stop = stop or self._pause(unsent, "upload_unknown")  # learnt now
                continue
            if code != "already_sent":  # that says nothing about the destination today
                silent, unsent, denied = 0, [], 0
            self._result(key, planning.DONE, code)
            if state != ledger.MOVED and stop == "device_revoked":
                self._result(key, planning.DONE, "not_moved")
            elif state != ledger.MOVED:
                self._queue_move(key, row)
        if stop != "destination_down":
            await self._finish_confirms(waiting)
        await self._finish_moves()
        return self._report()

    async def _deliver(self, row: dict, stop: str | None) -> tuple[str, str | None]:
        """``(state, code)`` of one file on its way there, or :class:`Refused`. Reads what an
        earlier attempt or an earlier run already did with it before it does anything."""
        state = row["state"]
        if state == ledger.SENDING and row["job_id"]:
            state, _ = await self._job_outcome(row, row["job_id"])
            if state in ledger.SENT_STATES or state == ledger.UNCERTAIN:
                return state, None
        elif state in ledger.SENT_STATES:
            return state, "already_sent" if row["uploaded_at"] < self.started else None
        elif state == ledger.UNCERTAIN:
            return state, None
        if row["bytes"] > self.plan.max_bytes:
            raise Refused("too_large")
        for delay in (*RETRY_DELAYS_S, None):
            if stop:
                raise Refused(stop, stop=True)
            try:
                return await self._try_once(row)
            except Refused as refused:
                if delay is None or refused.stop or not refused.outside:
                    raise
                logger.info("folder_transfer run=%s transfer=%s try failed code=%s",
                            self.run_id, row["transfer_id"], refused.code)
            await asyncio.sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover

    async def _try_once(self, row: dict) -> tuple[str, str | None]:
        await self._machine_online()
        with activity_connection(self.ctx, self.store) as connection:
            begun = ledger.begin(self.store, connection, transfer_id=row["transfer_id"],
                                 run_id=self.run_id)
            connection.commit()
        started = time.monotonic()
        if begun is None:
            return await self._follow(row)
        row.update(begun)
        link, receipt = await self.tools.link(begun, forms=self.forms)
        payload = {
            "kind": "file_upload", "level": JOB_LEVEL, "grant_id": self.grant,
            "transfer_id": ledger.wire_id(begun), "name": begun["name"],
            "bytes": begun["bytes"], "modified_at": begun["modified_at"],
            "max_bytes": self.plan.max_bytes, "external_upload": link}
        with activity_connection(self.ctx, self.store) as connection:
            job = self._queue(connection, "file_upload", payload,
                              f"{begun['transfer_id']}u{begun['attempt']}")
            if not ledger.bind_job(self.store, connection, transfer_id=begun["transfer_id"],
                                   run_id=self.run_id, attempt=begun["attempt"],
                                   job_id=job["job_id"], receipt=receipt):
                connection.rollback()
                job = None
            connection.commit()
        if job is None:
            return await self._follow(row)
        row["receipt"] = receipt
        state, code = await self._job_outcome(begun, job["job_id"])
        SEND_SECONDS.observe(time.monotonic() - started)
        return self._sent_or_refused(state, code)

    async def _follow(self, row: dict) -> tuple[str, str | None]:
        """Someone else took the file since it was read. An overlapping attempt of THIS run ⇒
        its job is this step's job too; another run ⇒ ``busy``."""
        with activity_connection(self.ctx, self.store) as connection:
            now = ledger.current(self.store, connection, transfer_id=row["transfer_id"])
        if now["run_id"] != self.run_id:
            raise Refused("busy")
        row.update(now)
        if now["state"] in ledger.SENT_STATES or now["state"] == ledger.UNCERTAIN:
            return now["state"], None
        if now["state"] != ledger.SENDING or not now["job_id"]:
            raise Refused("busy")
        return self._sent_or_refused(*await self._job_outcome(now, now["job_id"]))

    def _sent_or_refused(self, state: str, code: str | None) -> tuple[str, str | None]:
        if state == ledger.PENDING:  # no machine took it: out of time, or the link was cut
            raise Refused("deadline" if self._late() else "device_revoked", stop=True)
        if state == ledger.FAILED:
            raise Refused(str(code), outside=code in RETRY_CODES, stop=code in STOP_CODES)
        return state, code

    # ── the machine ─────────────────────────────────────────────────────────

    def _late(self) -> bool:
        return datetime.now(timezone.utc) >= self.deadline

    def _assert_running(self, connection: Any) -> None:
        if jobs_module.run_has_ended(self.store, connection, run_id=self.run_id):
            raise_for({"status": "cancelled"}, "run_ended", linked_devices=-1)

    def _read_forms(self, connection: Any) -> None:
        self.forms = features.has_feature(
            self.store, connection, device_id=self.device,
            feature=features.FEATURE_FOLDER_TRANSFER_FORM)

    async def _machine_online(self) -> None:
        """Ask for a link only when the machine can use it now. Closed ⇒ wait here."""
        while True:
            with activity_connection(self.ctx, self.store) as connection:
                self._assert_running(connection)
                device = devices.get_device(
                    self.store, connection, device_id=self.device, tenant_id=self.tenant,
                    user_sub=self.user)
                self._read_forms(connection)
            if device["status"] != "active":
                raise Refused("device_revoked", stop=True)
            if self._late():
                raise Refused("deadline", stop=True)
            if device["online"]:
                return
            await asyncio.sleep(POLL_SECONDS)

    def _queue(self, connection: Any, kind: str, payload: dict, suffix: str) -> dict:
        left = (self.deadline - datetime.now(timezone.utc)).total_seconds()
        return jobs_module.create_or_reuse(
            self.store, connection, tenant_id=self.tenant, run_id=self.run_id,
            step_id=f"{self.step_id}#{suffix}", kind=kind, payload=payload,
            user_scope=self.user, device_id=self.device, timeout_s=max(60, int(left)))

    def _poll(self, job_id: str) -> dict | None:
        """The job once it has ended, else ``None``. A run that ended ends the step."""
        job, end, _ = lifecycle(self.ctx, self.store, job_id, tenant_id=self.tenant,
                                user_sub=self.user)
        if end == "run_ended" and job["run_id"] == self.run_id:  # else: an earlier run's job
            raise_for(job, end, linked_devices=-1)
        return None if job["status"] in ("queued", "leased", "running") else job

    async def _job_outcome(self, row: dict, job_id: str) -> tuple[str, str | None]:
        while (job := self._poll(job_id)) is None:
            await asyncio.sleep(POLL_SECONDS)
        state, code = ledger.outcome_of(job)
        with activity_connection(self.ctx, self.store) as connection:
            ledger.mark(self.store, connection, row, run_id=self.run_id, state=state,
                        error_code=code)
            ledger.settle_job(self.store, connection, job)
            connection.commit()
        return state, code

    # ── moving what was sent ────────────────────────────────────────────────

    def _queue_move(self, key: str, row: dict) -> None:
        payload = {"kind": "file_move", "level": JOB_LEVEL, "grant_id": self.grant,
                   "transfer_id": ledger.wire_id(row), "name": row["name"],
                   "done_dir": self.done_dir}
        if self.plan.confirm and self.forms:  # its sent mark may be missing (D-35)
            payload["confirmed"] = {"bytes": row["bytes"], "modified_at": row["modified_at"]}
        with activity_connection(self.ctx, self.store) as connection:
            job = self._queue(connection, "file_move", payload, f"{row['transfer_id']}m")
            connection.commit()
        self.moves[key] = (row, job["job_id"])

    async def _finish_moves(self) -> None:
        """The file is sent whatever happens here; a move that failed is a note."""
        until = time.monotonic() + MOVE_WAIT_SECONDS
        while self.moves:
            await asyncio.to_thread(self._sweep_moves)
            if self.moves and (time.monotonic() >= until or self._late()):
                for key in self.moves:
                    self._result(key, planning.DONE, "not_moved")
                return
            if self.moves:
                await asyncio.sleep(POLL_SECONDS)

    def _sweep_moves(self) -> None:
        kept = ledger.CONFIRMED if self.plan.confirm else ledger.UPLOADED
        for key, (row, job_id) in list(self.moves.items()):
            job = self._poll(job_id)
            if job is None:
                continue
            del self.moves[key]
            moved = job["status"] == "succeeded"
            code = None if moved else str(
                job.get("error") or job.get("degrade_reason") or "not_moved")
            with activity_connection(self.ctx, self.store) as connection:
                ledger.mark(self.store, connection, row, run_id=self.run_id,
                            state=ledger.MOVED if moved else kept,
                            error_code=code)
                ledger.settle_job(self.store, connection, job)
                connection.commit()
            if not moved:
                self._result(key, planning.DONE,
                             code if code in planning.NOTES else "not_moved")

    # ── what happened ───────────────────────────────────────────────────────

    def _result(self, key: str, group: str, code: str | None,
                refused: Refused | None = None) -> None:
        self.results[key] = (group, code)
        self.words[key] = (refused.said, refused.sent) if refused else ("", False)

    def _mark(self, row: dict, state: str, code: str | None) -> None:
        with activity_connection(self.ctx, self.store) as connection:
            ledger.mark(self.store, connection, row, run_id=self.run_id, state=state,
                        error_code=code)
            connection.commit()

    def _pause(self, rows: list[dict], code: str) -> str:
        if self._late():  # nothing to wait for: the report is still owed
            return "deadline"
        with activity_connection(self.ctx, self.store) as connection:
            for row in rows:
                ledger.mark(self.store, connection, row, run_id=self.run_id,
                            state=ledger.PENDING, error_code=code)
            connection.commit()
        raise FolderTransferPaused(
            f"Hệ thống nhận file chưa trả lời ({code}). Bước này tự chạy tiếp sau ít phút, "
            "file đã gửi không bị gửi lại.")

    def _report(self) -> dict[str, Any]:
        out = planning.report(self.plan, self.results, self.words)
        for group in planning.GROUPS:
            FILES.labels(group).inc(out[group])
        with activity_connection(self.ctx, self.store) as connection:
            activity_audit(
                self.ctx, self.store, connection=connection, run_id=self.run_id,
                actor=f"user:{self.user}", event_type="folder_transfer.finished",
                tenant_id=self.tenant,
                payload={"step_id": self.step_id, "device_id": self.device,
                         "server": self.plan.server, "tool": self.plan.tool,
                         "count": out["count"],
                         **{group: out[group] for group in planning.GROUPS}})
            connection.commit()
        return out


@register("folder_transfer")
async def folder_transfer(ctx: Any, **inputs: Any) -> dict:
    """Send the approved files of a listed folder and report every file of it.

    Inputs: ``folder_job`` (``${<list step>.job_id}``), ``files`` (rows to send), ``skipped``
    + ``skipped_label``, ``to_fix`` (both with ``reason_field``), ``server`` / ``tool`` /
    ``arguments`` / ``argument_fields`` (how to ask for a link), ``url_field`` /
    ``headers_field`` / ``method_field`` / ``form_field`` / ``form_file_field`` (where the
    answer has each part), ``confirm`` (``folder_transfer_tools.Confirm``), ``destination``,
    ``max_bytes``, ``rate_per_minute``, ``timeout_s``. Result: ``folder_transfer_plan.report``."""
    ctx = ctx if isinstance(ctx, dict) else {}
    store = ctx.get("store")
    # Only the platform's own: they decide whose approval and whose machine is used.
    run_id = inputs.get("_run_id") or ctx.get("run_id")
    step_id = str(inputs.get("_task_id") or ctx.get("task_id") or "")
    if store is None or not run_id or not step_id:
        raise EdgeDispatchError("Bước gửi file thiếu kho dữ liệu, run_id hoặc step_id.",
                                reason="config")
    if "[" in step_id or len(step_id) > 80:
        raise ApplicationError(
            "Bước gửi file không chạy trong vòng lặp: nó tự đi hết thư mục.",
            type="FolderTransferInvalid", non_retryable=True)
    transfer = _Transfer(ctx, store, run_id=str(run_id), step_id=step_id)
    async with heartbeating("folder_transfer"):
        try:
            # Off the event loop: thousands of rows, and the heartbeat must go on.
            await asyncio.to_thread(transfer.open, inputs)
            return await transfer.run()
        except (planning.PlanError, EdgeDispatchError) as exc:
            raise ApplicationError(str(exc), type="FolderTransferInvalid",
                                   non_retryable=True) from exc
        except asyncio.CancelledError:
            with activity_connection(ctx, store) as connection:
                jobs_module.settle_for_run(store, connection, run_id=str(run_id))
                connection.commit()
            raise
        except ApplicationError:
            raise
        except Exception as exc:
            # The step retries without a limit on attempts; its deadline is the limit.
            if datetime.now(timezone.utc) < transfer.deadline:
                raise
            raise ApplicationError(
                f"Bước gửi file dừng vì lỗi sau khi đã hết hạn: {type(exc).__name__}.",
                type="FolderTransferExpired", non_retryable=True) from exc


__all__ = ["FolderTransferPaused", "folder_transfer"]
