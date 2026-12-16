"""``folder_transfer`` walking a folder (spec ``cowork-folder-transfer`` R-3…R-7, R-9).

Real PostgreSQL, real outbox, real ledger; the laptop, the destination and the link tool are
doubles that behave like the real ones (``_folder_transfer_support``).

| Test | Red when… |
|---|---|
| `test_every_file_is_sent_once_and_the_four_groups_add_up` | a file is lost, sent twice or moved unsent |
| `test_a_restart_in_the_middle_sends_nothing_twice` | the ledger stops being the memory |
| `test_450_files_survive_a_closed_laptop_and_a_restarted_worker` | the 200-item ceiling or a double send comes back |
| `test_a_lost_answer_is_uncertain_and_never_sent_again` | a lost answer is retried, in this run or the next |
| `test_a_second_run_moves_what_the_first_sent_and_sends_nothing` | the key depends on the run |
| `test_nothing_is_sent_without_an_approval_of_this_run` | the run-time check goes |
| `test_a_link_to_an_undeclared_host_never_reaches_the_machine` | the host check moves to the machine alone |
| `test_three_outages_in_a_row_pause_and_the_next_attempt_goes_on` | an outage fails the whole folder |
| `test_the_link_is_gone_from_the_job_when_it_ends` | the trigger goes |
"""
from __future__ import annotations

import asyncio

import pytest
from temporalio.exceptions import ApplicationError

from services.runtime.activities import folder_transfer as activity
from services.runtime.activities.mcp_call import McpCallActivityError
from services.runtime.devices import jobs, registry

from . import _folder_transfer_support as support
from ._de_support import OTHER, OWNER, PUBKEY_B, TENANT, seed_device

A, B, C, D = ("001-Nguyễn An- KSK.pdf", "002-Trần Bình- KSK.pdf", "003-Lê Chi- KSK.pdf",
              "004-Võ Dung- KSK.pdf")
FOUR = {name: (3_000_000 + i, 1_700_000_000_000 + i) for i, name in enumerate((A, B, C, D))}


@pytest.fixture()
def laptop(pg_store, monkeypatch):
    support.seed(pg_store)
    machine = support.Machine(pg_store, support.ready_device(pg_store), FOUR,
                              support.Destination())
    support.install(monkeypatch, machine)
    return machine


def _group(out: dict, name: str) -> tuple[str, str | None]:
    row = next(r for r in out["rows"] if r["name"] == name)
    return row["group"], row.get("code")


@pytest.mark.asyncio
async def test_every_file_is_sent_once_and_the_four_groups_add_up(pg_store, laptop):
    laptop.refuse[B] = "http_400"

    out = await support.transfer(
        pg_store, laptop, files=support.rows([A, B]),
        skipped=support.rows([C]), skipped_label="Đã tồn tại hồ sơ",
        to_fix=[{"name": D, "reason": "Không có mã nhân viên"}])

    assert {g: out[g] for g in ("count", "done", "skipped", "to_fix", "failed")} == {
        "count": 4, "done": 1, "skipped": 1, "to_fix": 1, "failed": 1}
    assert laptop.destination.stored == [A]
    assert list(laptop.done) == [A] and set(laptop.files) == {B, C, D}
    notes = {r["name"]: r.get("note") for r in out["rows"]}
    assert notes[C] == "Đã tồn tại hồ sơ" and notes[D] == "Không có mã nhân viên"
    # A skipped or wrong file costs no link; the tool gets the row's own column.
    assert [c["arguments"] for c in laptop.destination.issued] == [
        {"employee_code": "001"}, {"employee_code": "002"}]
    assert all(c["store_output"] is False and c["compiled_effects"] == "write"
               for c in laptop.destination.issued)


@pytest.mark.asyncio
async def test_a_name_the_disk_spells_apart_is_matched_and_sent_back_as_it_is(
        pg_store, monkeypatch):
    import unicodedata

    apart = unicodedata.normalize("NFD", A)
    assert apart != A
    support.seed(pg_store)
    machine = support.Machine(pg_store, support.ready_device(pg_store), {apart: (10, 20)},
                              support.Destination())
    support.install(monkeypatch, machine)

    out = await support.transfer(pg_store, machine, files=support.rows([A]))

    assert out["done"] == 1 and list(machine.done) == [apart]


@pytest.mark.asyncio
async def test_a_restart_in_the_middle_sends_nothing_twice(pg_store, laptop, monkeypatch):
    scheduled = activity._started_at()  # Temporal keeps it the same on every attempt
    monkeypatch.setattr(activity, "_started_at", lambda: scheduled)
    job_id = support.list_job(pg_store, laptop)
    task = asyncio.create_task(support.transfer(
        pg_store, laptop, job_id=job_id, files=support.rows(FOUR)))
    while len(laptop.destination.stored) < 2:
        await asyncio.sleep(0.002)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    out = await support.transfer(pg_store, laptop, job_id=job_id, files=support.rows(FOUR))

    assert out["done"] == 4 and sorted(laptop.destination.stored) == sorted(FOUR)
    assert set(laptop.done) == set(FOUR) and laptop.files == {}
    assert not any(r.get("code") for r in out["rows"])  # "sent earlier" is for another run
    assert {r["state"] for r in support.ledger_rows(pg_store).values()} == {"moved"}


@pytest.mark.asyncio
async def test_450_files_survive_a_closed_laptop_and_a_restarted_worker(pg_store, monkeypatch):
    files = {f"{i:05d}-Nhân viên {i}- KSK.pdf": (3_000_000, 1_700_000_000_000 + i)
             for i in range(450)}
    support.seed(pg_store)
    machine = support.Machine(pg_store, support.ready_device(pg_store), files,
                              support.Destination())
    support.install(monkeypatch, machine)
    scheduled = activity._started_at()
    monkeypatch.setattr(activity, "_started_at", lambda: scheduled)
    job_id = support.list_job(pg_store, machine)
    step = {"job_id": job_id, "files": support.rows(files)}
    stored = machine.destination.stored

    worker = asyncio.create_task(support.transfer(pg_store, machine, **step))
    while len(stored) < 150:
        await asyncio.sleep(0.002)
    worker.cancel()  # the worker restarts
    with pytest.raises(asyncio.CancelledError):
        await worker
    worker = asyncio.create_task(support.transfer(pg_store, machine, **step))
    while len(stored) < 300:
        await asyncio.sleep(0.002)
    machine.online = False  # the laptop is closed for a while
    await asyncio.sleep(0.3)
    machine.online = True

    out = await worker

    assert (out["count"], out["done"], out["failed"]) == (450, 450, 0)
    assert len(stored) == len(set(stored)) == 450 and len(machine.done) == 450


@pytest.mark.asyncio
async def test_a_crash_between_the_link_and_the_job_starts_that_file_over(
        pg_store, laptop, monkeypatch):
    job_id = support.list_job(pg_store, laptop)
    monkeypatch.setattr(activity._Transfer, "_queue",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("database went away")))
    with pytest.raises(OSError):
        await support.transfer(pg_store, laptop, job_id=job_id, files=support.rows(FOUR))
    row = support.ledger_rows(pg_store)[A]
    assert (row["state"], row["job_id"]) == ("sending", None)
    monkeypatch.undo()
    support.install(monkeypatch, laptop)

    out = await support.transfer(pg_store, laptop, job_id=job_id, files=support.rows(FOUR))

    assert out["done"] == 4 and sorted(laptop.destination.stored) == sorted(FOUR)


@pytest.mark.asyncio
async def test_a_lost_answer_is_uncertain_and_never_sent_again(pg_store, laptop):
    laptop.refuse[A] = "upload_unknown"

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))
    assert (out["done"], out["failed"]) == (3, 1) and _group(out, A) == ("failed", "uncertain")

    laptop.refuse.clear()
    _end_run(pg_store, support.RUN)
    support.seed(pg_store, run_id="run_gui_2")
    out = await support.transfer(pg_store, laptop, run_id="run_gui_2",
                                 files=support.rows(FOUR))

    assert _group(out, A) == ("failed", "uncertain")
    assert A not in laptop.destination.stored and A in laptop.files


@pytest.mark.asyncio
async def test_a_machine_that_took_the_file_and_went_silent_is_uncertain(pg_store, laptop):
    laptop.silent_after_send.add(A)
    job_id = support.list_job(pg_store, laptop)
    task = asyncio.create_task(support.transfer(
        pg_store, laptop, job_id=job_id, files=support.rows(FOUR)))
    while not laptop.destination.stored:
        await asyncio.sleep(0.002)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET timeout_at = NOW() - INTERVAL '1 second' "
                          "WHERE kind = 'file_upload' AND status = 'leased'", ())

    out = await task

    assert _group(out, A) == ("failed", "uncertain") and out["done"] == 3
    assert laptop.destination.stored.count(A) == 1


@pytest.mark.asyncio
async def test_a_second_run_moves_what_the_first_sent_and_sends_nothing(pg_store, laptop):
    laptop.degrade["file_move"] = "write_denied"
    first = await support.transfer(pg_store, laptop, files=support.rows(FOUR))
    assert first["done"] == 4 and _group(first, A) == ("done", "not_moved")
    assert laptop.done == {}

    laptop.degrade.clear()
    _end_run(pg_store, support.RUN)
    support.seed(pg_store, run_id="run_gui_2")
    sent = list(laptop.destination.stored)
    second = await support.transfer(pg_store, laptop, run_id="run_gui_2",
                                    files=support.rows(FOUR))

    assert _group(second, A) == ("done", "already_sent")
    assert laptop.destination.stored == sent and set(laptop.done) == set(FOUR)
    with pg_store._conn() as c:  # nothing is left in "work waiting for you"
        assert not pg_store._fetchall(
            c, "SELECT 1 FROM edge_jobs WHERE status = 'degraded'", ())


@pytest.mark.asyncio
async def test_a_file_another_live_run_holds_is_left_to_it(pg_store, laptop):
    from services.runtime.devices import file_transfers

    support.seed(pg_store, run_id="run_gui_2")
    with pg_store._conn() as c:
        file_transfers.open_batch(
            pg_store, c, tenant_id=TENANT, workflow_id=support.WORKFLOW, user_sub=OWNER,
            destination="store.issue_link", run_id="run_gui_2", step_id=support.STEP,
            device_id=laptop.device_id,
            files=[{"name": A, "bytes": FOUR[A][0], "modified_at": FOUR[A][1]}])

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert _group(out, A) == ("failed", "busy") and A not in laptop.destination.stored
    assert support.ledger_rows(pg_store)[A]["run_id"] == "run_gui_2"


@pytest.mark.asyncio
async def test_nothing_is_sent_without_an_approval_of_this_run(pg_store, laptop):
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE approvals SET status = 'rejected'", ())

    with pytest.raises(ApplicationError) as err:
        await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert err.value.non_retryable and err.value.type == "FolderTransferNotApproved"
    assert laptop.destination.issued == [] and support.ledger_rows(pg_store) == {}


@pytest.mark.asyncio
async def test_a_link_to_an_undeclared_host_never_reaches_the_machine(
        pg_store, laptop, monkeypatch):
    support.install(monkeypatch, laptop,
                    link=lambda call: {"url": "https://elsewhere.example.test/x"})

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert out["failed"] == 4 and _group(out, D) == ("failed", "upload_host_miss")
    assert laptop.handled == 0 and len(laptop.destination.issued) == 1


@pytest.mark.parametrize("answer", [
    {"url": "http://files.example.test/x"}, {"url": None}, {}, {"url": "https://"},
    {"url": "https://u@files.example.test/x"},
    {"url": "https://files.example.test/x", "headers": {"a": 1}}])
@pytest.mark.asyncio
async def test_an_answer_without_a_usable_link_fails_that_file(
        pg_store, laptop, monkeypatch, answer):
    support.install(monkeypatch, laptop,
                    link=lambda c: answer if c["arguments"]["employee_code"] == "001" else None)

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert out["done"] == 3 and _group(out, A) == ("failed", "link_invalid")


@pytest.mark.asyncio
async def test_an_expired_link_is_replaced(pg_store, laptop, monkeypatch):
    first = f"https://{support.HOST}/up/old"
    laptop.destination.expired.add(first)
    support.install(monkeypatch, laptop, link=lambda c: (
        {"url": first} if len(laptop.destination.issued) == 1 else None))

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert out["done"] == 4 and support.ledger_rows(pg_store)[A]["attempt"] == 2


@pytest.mark.asyncio
async def test_a_business_refusal_of_one_file_does_not_stop_the_others(
        pg_store, laptop, monkeypatch):
    support.install(monkeypatch, laptop, link=lambda c: (
        McpCallActivityError("x", reason="not_permitted", code="not_found")
        if c["arguments"]["employee_code"] == "002" else None))

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert out["done"] == 3 and _group(out, B) == ("failed", "link_not_found")


@pytest.mark.asyncio
async def test_three_outages_in_a_row_pause_and_the_next_attempt_goes_on(
        pg_store, laptop, monkeypatch):
    job_id = support.list_job(pg_store, laptop)
    down = McpCallActivityError("x", reason="http", code="upstream_unavailable")
    support.install(monkeypatch, laptop, link=lambda c: down)
    with pytest.raises(activity.FolderTransferPaused):
        await support.transfer(pg_store, laptop, job_id=job_id, files=support.rows(FOUR))
    assert {r["state"] for r in support.ledger_rows(pg_store).values()} == {"pending"}

    support.install(monkeypatch, laptop)
    out = await support.transfer(pg_store, laptop, job_id=job_id, files=support.rows(FOUR))

    assert out["done"] == 4


@pytest.mark.asyncio
async def test_a_sign_in_the_person_must_renew_parks_the_step(pg_store, laptop, monkeypatch):
    support.install(monkeypatch, laptop, link=lambda c: McpCallActivityError(
        "Cần đăng nhập lại", reason="auth", code="session_expired"))

    with pytest.raises(McpCallActivityError):
        await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert {r["state"] for r in support.ledger_rows(pg_store).values()} <= {"pending", "sending"}


@pytest.mark.asyncio
async def test_a_withdrawn_folder_ends_the_sending_and_still_reports(pg_store, laptop):
    laptop.degrade["file_upload"] = "grant_miss"

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert out["failed"] == 4 and _group(out, D) == ("failed", "grant_miss")
    assert len(laptop.destination.issued) == 1


@pytest.mark.asyncio
async def test_no_link_is_asked_for_while_the_laptop_is_closed(pg_store, laptop):
    laptop.online = False
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_devices SET last_seen_at = NOW() - INTERVAL '1 hour'", ())
    task = asyncio.create_task(support.transfer(pg_store, laptop, files=support.rows(FOUR)))
    await asyncio.sleep(0.2)
    assert laptop.destination.issued == []

    laptop.online = True
    with pg_store._conn() as c:
        registry.touch_presence(pg_store, c, device_id=laptop.device_id)

    assert (await task)["done"] == 4


@pytest.mark.asyncio
async def test_out_of_time_reports_what_is_left(pg_store, laptop, monkeypatch):
    from datetime import datetime, timedelta, timezone

    monkeypatch.setattr(activity, "_started_at",
                        lambda: datetime.now(timezone.utc) - timedelta(hours=13))

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert out["failed"] == 4 and _group(out, A) == ("failed", "deadline")


@pytest.mark.asyncio
async def test_a_cancelled_run_stops_the_step(pg_store, laptop):
    job_id = support.list_job(pg_store, laptop)
    _end_run(pg_store, support.RUN, "cancelled")

    with pytest.raises(ApplicationError) as err:
        await support.transfer(pg_store, laptop, job_id=job_id, files=support.rows(FOUR))

    assert err.value.non_retryable and laptop.destination.issued == []


@pytest.mark.asyncio
async def test_the_folder_must_be_this_runs_own(pg_store, laptop):
    """A definition cannot name another run's folder, another kind of job, or a made-up id."""
    support.seed(pg_store, run_id="run_khac")
    theirs = support.list_job(pg_store, laptop, run_id="run_khac")
    other = seed_device(pg_store, user_sub=OTHER, pubkey=PUBKEY_B)
    mine = support.list_job(pg_store, laptop)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET device_id = ? WHERE job_id = ?", (other, mine))

    for job_id in (theirs, mine, "job_0000000000000000", "x"):
        with pytest.raises(ApplicationError) as err:
            await support.transfer(pg_store, laptop, job_id=job_id, files=support.rows(FOUR))
        assert err.value.non_retryable
    assert laptop.destination.issued == []


@pytest.mark.asyncio
async def test_the_link_is_gone_from_the_job_when_it_ends(pg_store, laptop):
    laptop.refuse[B], laptop.refuse[C] = "http_400", "upload_unknown"

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    with pg_store._conn() as c:
        kept = pg_store._fetchall(
            c, "SELECT payload FROM edge_jobs WHERE kind = 'file_upload'", ())
        audit = pg_store._fetchall(c, "SELECT payload_json FROM audit_events", ())
    assert len(kept) == 4 and not any("external_upload" in r["payload"] for r in kept)
    for text in (repr(audit), repr(support.ledger_rows(pg_store)), repr(out)):
        assert "bi-mat" not in text


def _end_run(store, run_id: str, status: str = "succeeded") -> None:
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET status = ? WHERE run_id = ?", (status, run_id))
        jobs.settle_for_run(store, c, run_id=run_id)


# ── what the two reviews of 2026-12-16 found ────────────────────────────────

MANY = {f"{n:03d}-KSK.pdf": (100 + n, 1_700_000_000_000 + n) for n in range(1, 21)}


@pytest.mark.asyncio
async def test_a_run_that_lost_a_file_cannot_overwrite_what_the_other_learnt(pg_store, laptop):
    from services.runtime.devices import file_transfers as ledger

    def open_for(c, run_id):
        return ledger.open_batch(
            pg_store, c, tenant_id=TENANT, workflow_id=support.WORKFLOW, user_sub=OWNER,
            destination="store.issue_link", run_id=run_id, step_id=support.STEP,
            device_id=laptop.device_id,
            files=[{"name": A, "bytes": FOUR[A][0], "modified_at": FOUR[A][1]}])[A]

    support.seed(pg_store, run_id="run_gui_2")
    with pg_store._conn() as c:
        row = open_for(c, support.RUN)
        ref = {"transfer_id": row["transfer_id"]}
        ledger.mark(pg_store, c, row, run_id=support.RUN, state="failed", error_code="http_400")
        assert not open_for(c, "run_gui_2")["busy"]
        assert ledger.begin(pg_store, c, **ref, run_id=support.RUN) is None
        begun = ledger.begin(pg_store, c, **ref, run_id="run_gui_2")
        # The replaced attempt of the SAME run speaks for the try before this one.
        ledger.mark(pg_store, c, row, run_id="run_gui_2", state="pending")
        assert ledger.current(pg_store, c, **ref)["state"] == "sending"
        ledger.mark(pg_store, c, begun, run_id="run_gui_2", state="uncertain")
        for state in ("failed", "pending", "uploaded"):
            for run_id in (support.RUN, "run_gui_2"):
                ledger.mark(pg_store, c, begun, run_id=run_id, state=state)
        assert not ledger.bind_job(pg_store, c, **ref, run_id="run_gui_2",
                                   attempt=begun["attempt"], job_id="ej_late")
    assert support.ledger_rows(pg_store)[A]["state"] == "uncertain"


@pytest.mark.asyncio
async def test_an_attempt_overtaken_while_waiting_for_its_link_sends_nothing(
        pg_store, laptop, monkeypatch):
    def overtaken(call):
        with pg_store._conn() as c:
            pg_store._exec(c, "UPDATE file_transfers SET attempt = attempt + 1", ())

    support.install(monkeypatch, laptop, link=overtaken)

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert _group(out, A) == ("failed", "busy") and laptop.destination.stored == []
    with pg_store._conn() as c:
        assert not pg_store._fetchall(
            c, "SELECT 1 FROM edge_jobs WHERE kind = 'file_upload'", ())


@pytest.mark.parametrize("code", ["http_503", "http_408"])
def test_an_answer_that_may_hide_a_stored_file_is_never_retried(code):
    assert code not in activity.RETRY_CODES


@pytest.mark.asyncio
async def test_a_silent_destination_costs_a_few_files_not_the_folder(pg_store, monkeypatch):
    support.seed(pg_store)
    machine = support.Machine(pg_store, support.ready_device(pg_store), MANY,
                              support.Destination())
    support.install(monkeypatch, machine)
    machine.refuse = {name: "upload_unknown" for name in MANY}
    job_id = support.list_job(pg_store, machine)

    def states():
        return [r["state"] for r in support.ledger_rows(pg_store).values()]

    for uncertain in range(activity.OUTAGE_STREAK, activity.UNCERTAIN_LIMIT):
        with pytest.raises(activity.FolderTransferPaused):  # then one file per attempt
            await support.transfer(pg_store, machine, job_id=job_id, files=support.rows(MANY))
        assert states().count("uncertain") == uncertain
    out = await support.transfer(pg_store, machine, job_id=job_id, files=support.rows(MANY))
    assert out["failed"] == 20 and states().count("uncertain") == activity.UNCERTAIN_LIMIT
    assert _group(out, "020-KSK.pdf") == ("failed", "destination_down")

    # The next run, the destination back: only the files nobody can vouch for are left out.
    machine.refuse = {}
    _end_run(pg_store, support.RUN)
    support.seed(pg_store, run_id="run_gui_2")
    out = await support.transfer(pg_store, machine, run_id="run_gui_2", files=support.rows(MANY))
    assert (out["done"], out["failed"]) == (10, 10)


@pytest.mark.asyncio
async def test_no_error_of_the_link_tool_carries_its_answer(pg_store, laptop, monkeypatch):
    """Through Temporal's own converter: what it writes is what the history keeps."""
    from temporalio.api.failure.v1 import Failure
    from temporalio.converter import DataConverter

    def history_of(exc):
        failure = Failure()
        converter = DataConverter.default
        converter.failure_converter.to_failure(exc, converter.payload_converter, failure)
        return str(failure)

    secret = "https://files.example.test/up?X-Amz-Signature=bi-mat"
    schema = McpCallActivityError(f"{secret} is not valid", reason="schema", non_retryable=True)
    support.install(monkeypatch, laptop, link=lambda c: schema)
    monkeypatch.setattr(activity._Transfer, "_mark",
                        lambda *a: (_ for _ in ()).throw(OSError("database went away")))
    with pytest.raises(OSError) as lost:
        await support.transfer(pg_store, laptop, files=support.rows(FOUR))
    assert "bi-mat" not in history_of(lost.value)

    support.install(monkeypatch, laptop, link=lambda c: McpCallActivityError(
        "Cần đăng nhập lại", reason="auth", code="session_expired"))
    with pytest.raises(McpCallActivityError) as parked:
        await support.transfer(pg_store, laptop, files=support.rows(FOUR))
    assert "Cần đăng nhập lại" in history_of(parked.value)


@pytest.mark.asyncio
async def test_a_link_signed_with_a_header_the_machine_refuses_ends_the_sending(
        pg_store, laptop, monkeypatch):
    support.install(monkeypatch, laptop, link=lambda c: {
        "url": f"https://{support.HOST}/up/1", "headers": {"Cookie": "a=b"}})

    out = await support.transfer(pg_store, laptop, files=support.rows(FOUR))

    assert out["failed"] == 4 and len(laptop.destination.issued) == 1


@pytest.mark.asyncio
async def test_a_tool_in_the_external_zone_is_refused_before_any_link(
        pg_store, laptop, monkeypatch):
    from services.runtime.tools import mcp_external_call

    monkeypatch.setattr(mcp_external_call, "zone_lookup", lambda *_: lambda key: "external")
    with pytest.raises(ApplicationError, match="vùng ngoài"):
        await support.transfer(pg_store, laptop, files=support.rows(FOUR))
    assert laptop.destination.issued == []


@pytest.mark.asyncio
async def test_links_are_asked_for_at_the_declared_pace(pg_store, laptop, monkeypatch):
    waits = []
    sleep = asyncio.sleep

    async def note(seconds, *rest):
        if seconds > 5:
            waits.append(seconds)
            return await sleep(0)
        return await sleep(seconds, *rest)

    monkeypatch.setattr(activity.asyncio, "sleep", note)
    out = await support.transfer(pg_store, laptop, paced=True, rate_per_minute=6,
                                 files=support.rows(FOUR))
    assert out["done"] == 4 and len(waits) >= 3 and max(waits) <= 40


@pytest.mark.asyncio
async def test_a_file_the_overlapping_attempt_sent_is_followed_not_failed(
        pg_store, laptop, monkeypatch):
    """Both attempts read the folder before either sent anything."""
    job_id = support.list_job(pg_store, laptop)
    opened, go = asyncio.Event(), asyncio.Event()
    run = activity._Transfer.run

    async def late(self):
        opened.set()
        await go.wait()
        return await run(self)

    monkeypatch.setattr(activity._Transfer, "run", late)
    old = asyncio.create_task(support.transfer(
        pg_store, laptop, job_id=job_id, files=support.rows(FOUR)))
    await opened.wait()
    monkeypatch.setattr(activity._Transfer, "run", run)
    new = await support.transfer(pg_store, laptop, job_id=job_id, files=support.rows(FOUR))
    go.set()

    assert new["done"] == (await old)["done"] == 4
    assert sorted(laptop.destination.stored) == sorted(FOUR)


@pytest.mark.asyncio
async def test_files_sent_before_do_not_hide_an_outage(pg_store, monkeypatch):
    support.seed(pg_store)
    machine = support.Machine(pg_store, support.ready_device(pg_store), MANY,
                              support.Destination())
    support.install(monkeypatch, machine)
    odd = set(list(MANY)[::2])
    machine.degrade["file_move"] = "write_denied"  # sent, but still in the folder
    machine.refuse = {name: "http_400" for name in MANY if name not in odd}
    first = await support.transfer(pg_store, machine, files=support.rows(MANY))
    assert first["done"] == 10
    _end_run(pg_store, support.RUN)
    support.seed(pg_store, run_id="run_gui_2")
    machine.refuse = {name: "upload_unknown" for name in MANY}

    with pytest.raises(activity.FolderTransferPaused):
        await support.transfer(pg_store, machine, run_id="run_gui_2", files=support.rows(MANY))

    states = [r["state"] for r in support.ledger_rows(pg_store).values()]
    assert states.count("uncertain") == activity.OUTAGE_STREAK


@pytest.mark.asyncio
async def test_an_outage_at_the_deadline_still_gives_the_report(pg_store, laptop, monkeypatch):
    job_id = support.list_job(pg_store, laptop)
    down = McpCallActivityError("x", reason="http", code="upstream_unavailable")
    support.install(monkeypatch, laptop, link=lambda c: down)
    real, calls = activity._Transfer._pause, []

    def at_the_deadline(self, rows, code):
        calls.append(code)
        self.deadline = self.started
        return real(self, rows, code)

    monkeypatch.setattr(activity._Transfer, "_pause", at_the_deadline)
    out = await support.transfer(pg_store, laptop, job_id=job_id, files=support.rows(FOUR))
    assert len(calls) == 1 and (out["count"], out["failed"]) == (4, 4)
