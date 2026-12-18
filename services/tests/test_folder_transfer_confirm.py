"""``folder_transfer`` with a signed form and a ``confirm`` step, against a destination that
behaves like the API document of the first real one (spec ``cowork-folder-transfer``
R-11…R-13, D-24…D-29).

| Test | Red when… |
|---|---|
| `test_a_form_is_sent_confirmed_and_then_moved` | a form part, the receipt or the order is lost |
| `test_a_confirmation_is_asked_again_never_the_file` | a 5xx / 429 / timeout resends the file |
| `test_a_lost_upload_answer_is_settled_by_asking` | an uncertain file is left to a person, or resent |
| `test_a_file_that_never_arrived_is_sent_again` | the machine's sent mark swallows the resend |
| `test_a_restart_between_sending_and_confirming_goes_on` | the receipt is not in the ledger first |
| `test_an_unconfirmed_file_stays_where_it_is` | a file nobody confirmed is called done |
| `test_a_refused_file_fails_alone_and_is_sent_anew_next_time` | the refusal stops the folder |
| `test_an_old_cowork_gets_no_form_and_no_host_with_a_path` | it would refuse the whole job or pack |
| `test_a_link_must_stay_in_the_declared_bucket` | a prefix, ``..`` or an encoded path gets through |
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.activities import folder_transfer as activity
from services.runtime.activities import folder_transfer_confirm as confirming
from services.runtime.activities import folder_transfer_plan as planning
from services.runtime.activities import folder_transfer_refusal as refusal
from services.runtime.activities import folder_transfer_tools as tools
from services.runtime.activities.mcp_call import McpCallActivityError
from services.runtime.devices import features
from services.runtime.tools import mcp_aegis_result, mcp_gate, mcp_targets
from services.runtime.tools.mcp_client_hub import McpCallError

from . import _folder_transfer_support as support
from ._folder_transfer_support import Shelf
from .test_folder_transfer_run import A, B, C, D, FOUR, _end_run, _group

BUCKET = f"{support.HOST}/kho"


@pytest.fixture()
def laptop(pg_store, monkeypatch):
    support.seed(pg_store)
    machine = support.Machine(
        pg_store, support.ready_device(pg_store, forms=True, hosts=[BUCKET]), FOUR, Shelf())
    support.install(monkeypatch, machine)
    return machine


async def _send(store, laptop, **inputs):
    return await support.transfer(store, laptop, files=support.rows(FOUR),
                                  **{**Shelf.LINK, "confirm": Shelf.CONFIRM, **inputs})


def _states(store) -> dict[str, str]:
    return {name: row["state"] for name, row in support.ledger_rows(store).items()}


@pytest.mark.asyncio
async def test_a_form_is_sent_confirmed_and_then_moved(pg_store, laptop):
    out = await _send(pg_store, laptop)

    shelf = laptop.destination
    assert out["done"] == 4 and sorted(laptop.done) == sorted(FOUR)
    assert sorted(shelf.records.values()) == sorted(FOUR) == sorted(shelf.stored)
    sent = laptop.payloads[0]["external_upload"]
    assert (sent["method"], sent["file_field"], sent["fields"]["key"]) == ("POST", "file", "tmp/f1")
    assert len(sent["fields"]["policy"]) > 2000  # a signed policy is longer than a header
    assert shelf.confirmed[0]["arguments"] == {
        "category": "KSK", "employee_code": "001", "file_id": "f1"}
    assert all(c["store_output"] is False for c in (*shelf.issued, *shelf.confirmed))
    assert set(_states(pg_store).values()) == {"moved"}
    assert support.ledger_rows(pg_store)[A]["receipt"] == {"file_id": "f1"}
    with pg_store._conn() as c:  # the form holds the signature: it goes with the link
        kept = pg_store._fetchall(c, "SELECT payload FROM edge_jobs WHERE kind = 'file_upload'", ())
    assert kept and not any("external_upload" in r["payload"] for r in kept)


@pytest.mark.parametrize("said", ["INTERNAL_ERROR", "TOO_MANY_REQUESTS", "lost"])
@pytest.mark.asyncio
async def test_a_confirmation_is_asked_again_never_the_file(pg_store, laptop, said):
    laptop.destination.answers = [said, said]

    out = await _send(pg_store, laptop)

    assert out["done"] == 4 and laptop.destination.stored.count(A) == 1
    assert [c["arguments"]["file_id"] for c in laptop.destination.confirmed[:3]] == ["f1"] * 3


@pytest.mark.asyncio
async def test_a_lost_upload_answer_is_settled_by_asking(pg_store, laptop):
    laptop.says[A] = ["upload_unknown"]

    out = await _send(pg_store, laptop)

    assert out["done"] == 4
    assert laptop.destination.stored.count(A) == 1
    assert A in laptop.destination.records.values()
    assert A in laptop.done and "note" not in out["rows"][0]


@pytest.mark.asyncio
async def test_an_uncertain_file_of_an_earlier_run_is_settled_too(pg_store, laptop):
    laptop.says[A] = ["upload_unknown"]
    laptop.destination.answers = ["INTERNAL_ERROR"] * 10_000
    with pytest.raises(activity.FolderTransferPaused):
        await _send(pg_store, laptop)
    assert _states(pg_store)[A] == "uncertain"
    _end_run(pg_store, support.RUN)
    laptop.destination.answers = []
    support.seed(pg_store, run_id="run_gui_2")

    out = await _send(pg_store, laptop, run_id="run_gui_2")

    assert out["done"] == 4 and laptop.destination.stored.count(A) == 1


@pytest.mark.parametrize("arrived", [False, True])
@pytest.mark.asyncio
async def test_a_file_that_never_arrived_is_sent_again(pg_store, laptop, arrived):
    if arrived:  # the machine holds a sent mark, and the destination lost the file
        laptop.destination.answers = ["FILE_NOT_FOUND"]
    else:
        laptop.refuse[A] = "upload_unknown"

        def arrives(call, confirm=laptop.destination.confirm):
            laptop.refuse.clear()
            return confirm(call)

        laptop.destination.confirm = arrives

    out = await _send(pg_store, laptop)

    assert out["done"] == 4 and sorted(laptop.done) == sorted(FOUR)
    ids = [p["transfer_id"] for p in laptop.payloads if p["name"] == A]
    assert len(ids) == 2 == len(set(ids)) and all(i.startswith("ft_") for i in ids)
    assert list(laptop.destination.records.values()).count(A) == 1


@pytest.mark.asyncio
async def test_a_file_that_never_arrives_is_given_up_on(pg_store, laptop, monkeypatch):
    def lost(call, confirm=laptop.destination.confirm):
        if call["arguments"]["employee_code"] == "001":
            raise Shelf.error(404, "FILE_NOT_FOUND")
        return confirm(call)

    monkeypatch.setattr(laptop.destination, "confirm", lost)

    out = await _send(pg_store, laptop)

    assert out["done"] == 3 and _group(out, A) == ("failed", "not_received")
    assert laptop.destination.stored.count(A) == confirming.SENDS and A in laptop.files


@pytest.mark.asyncio
async def test_a_restart_between_sending_and_confirming_goes_on(pg_store, laptop, monkeypatch):
    job_id = support.list_job(pg_store, laptop)
    confirm = laptop.destination.confirm

    def dies(call):
        raise RuntimeError("worker gone")

    monkeypatch.setattr(laptop.destination, "confirm", dies)
    with pytest.raises(RuntimeError):
        await _send(pg_store, laptop, job_id=job_id)
    row = support.ledger_rows(pg_store)[A]
    assert (row["state"], row["receipt"]) == ("uploaded", {"file_id": "f1"})
    monkeypatch.setattr(laptop.destination, "confirm", confirm)

    out = await _send(pg_store, laptop, job_id=job_id)

    assert out["done"] == 4 and laptop.destination.stored.count(A) == 1


@pytest.mark.asyncio
async def test_an_unconfirmed_file_stays_where_it_is(pg_store, laptop, monkeypatch):
    works = laptop.destination.confirm

    def down_for_one(call, confirm=works):
        if call["arguments"]["employee_code"] == "002":
            raise Shelf.error(500, "INTERNAL_ERROR")
        return confirm(call)

    monkeypatch.setattr(laptop.destination, "confirm", down_for_one)
    out = await _send(pg_store, laptop)

    assert out["done"] == 3 and _group(out, B) == ("failed", "not_confirmed")
    assert B in laptop.files and _states(pg_store)[B] == "uploaded"
    _end_run(pg_store, support.RUN)
    support.seed(pg_store, run_id="run_gui_2")
    monkeypatch.setattr(laptop.destination, "confirm", works)
    out = await _send(pg_store, laptop, run_id="run_gui_2")
    assert out["done"] == 4 and laptop.destination.stored.count(B) == 1


@pytest.mark.asyncio
async def test_a_destination_that_stops_confirming_pauses_the_step(pg_store, laptop):
    laptop.destination.answers = ["INTERNAL_ERROR"] * 9
    job_id = support.list_job(pg_store, laptop)
    with pytest.raises(activity.FolderTransferPaused):
        await _send(pg_store, laptop, job_id=job_id)
    assert sorted(_states(pg_store).values()) == ["pending", "uploaded", "uploaded", "uploaded"]

    out = await _send(pg_store, laptop, job_id=job_id)

    assert out["done"] == 4 and sorted(laptop.destination.stored) == sorted(FOUR)


@pytest.mark.asyncio
async def test_a_refused_file_fails_alone_and_is_sent_anew_next_time(pg_store, laptop):
    laptop.destination.answers = ["INVALID_FILE"]

    out = await _send(pg_store, laptop)

    assert out["done"] == 3 and _group(out, A) == ("failed", "refused:INVALID_FILE")
    assert "INVALID_FILE" in out["rows"][0]["note"] and A in laptop.files
    assert _states(pg_store)[A] == "failed"
    _end_run(pg_store, support.RUN)
    support.seed(pg_store, run_id="run_gui_2")
    out = await _send(pg_store, laptop, run_id="run_gui_2")
    assert out["done"] == 4 and A in laptop.destination.records.values()


@pytest.mark.asyncio
async def test_a_taken_file_refused_at_the_second_asking_is_never_sent_again(pg_store, laptop):
    """The first confirmation went through and its answer was lost; then the right to ask."""
    laptop.destination.answers = ["lost", "FORBIDDEN"]

    out = await _send(pg_store, laptop)

    assert _group(out, A) == ("failed", "not_confirmed") and out["done"] == 3
    assert laptop.destination.stored.count(A) == 1 and _states(pg_store)[A] == "uploaded"
    _end_run(pg_store, support.RUN)
    support.seed(pg_store, run_id="run_gui_2")
    out = await _send(pg_store, laptop, run_id="run_gui_2")
    assert out["done"] == 4 and laptop.destination.stored.count(A) == 1


def _refuse(laptop, monkeypatch, status, employees):
    works = laptop.destination.confirm

    def confirm(call):
        if call["arguments"]["employee_code"] in employees:
            raise Shelf.error(status, "DENIED")
        return works(call)

    monkeypatch.setattr(laptop.destination, "confirm", confirm)


@pytest.mark.parametrize(("status", "employees", "done"), [
    (403, ("001",), (3, 3)), (403, ("001", "003"), (2, 2)),  # each alone: the others go
    (409, ("001", "002"), (2, 2)),
    (403, ("001", "002"), (0, 2))])  # two in a row: nobody may. Sent earlier: no longer a sign
@pytest.mark.asyncio
async def test_one_denied_confirmation_does_not_hold_back_the_folder(
        pg_store, laptop, monkeypatch, status, employees, done):
    _refuse(laptop, monkeypatch, status, employees)
    for run_id, expected in zip((support.RUN, "run_gui_2"), done, strict=True):
        if run_id != support.RUN:
            _end_run(pg_store, support.RUN)
            support.seed(pg_store, run_id=run_id)
        out = await _send(pg_store, laptop, run_id=run_id)
        assert out["done"] == expected
    assert all(laptop.destination.stored.count(name) <= 1 for name in (A, B, C, D))


@pytest.mark.asyncio
async def test_an_answer_about_a_file_between_two_denials_shows_the_right_is_there(
        pg_store, laptop):
    laptop.destination.answers = ["FORBIDDEN", "INVALID_FILE", "FORBIDDEN"]

    out = await _send(pg_store, laptop)

    assert out["done"] == 1 and _group(out, D) == ("done", None)


@pytest.mark.asyncio
async def test_a_file_to_send_again_does_not_hold_the_step_for_a_closed_laptop(
        pg_store, laptop, monkeypatch):
    works, asked = laptop.destination.confirm, []

    def lost_and_closed(call):
        if call["arguments"]["employee_code"] != "004":
            return works(call)
        asked.append(call)
        if len(asked) <= 3:
            raise Shelf.error(500, "INTERNAL_ERROR")
        laptop.online = False
        with pg_store._conn() as c:
            pg_store._exec(c, "UPDATE edge_devices SET last_seen_at = NULL", ())
        raise Shelf.error(404, "FILE_NOT_FOUND")

    monkeypatch.setattr(laptop.destination, "confirm", lost_and_closed)
    monkeypatch.setattr(activity, "MOVE_WAIT_SECONDS", 0)

    out = await asyncio.wait_for(_send(pg_store, laptop), 20)

    assert out["done"] == 3 and _group(out, D) == ("failed", "not_confirmed")


@pytest.mark.asyncio
async def test_confirming_does_not_wait_for_the_laptop(pg_store, laptop, monkeypatch):
    works, asked = laptop.destination.confirm, []

    def closed_while_asking(call):
        if call["arguments"]["employee_code"] == "004" and len(asked) < 4:
            asked.append(call)
            laptop.online = False
            with pg_store._conn() as c:
                pg_store._exec(c, "UPDATE edge_devices SET last_seen_at = NULL", ())
            raise Shelf.error(500, "INTERNAL_ERROR")
        return works(call)

    monkeypatch.setattr(laptop.destination, "confirm", closed_while_asking)
    monkeypatch.setattr(activity, "MOVE_WAIT_SECONDS", 0)

    out = await _send(pg_store, laptop)

    assert out["done"] == 4 and D in laptop.destination.records.values()


@pytest.mark.parametrize("state", ["uploaded", "uncertain"])
@pytest.mark.asyncio
async def test_a_file_a_live_run_still_has_to_confirm_is_left_to_it(pg_store, laptop, state):
    laptop.destination.answers = ["INTERNAL_ERROR"] * 9
    with pytest.raises(activity.FolderTransferPaused):
        await _send(pg_store, laptop)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE file_transfers SET state = ? WHERE name_key = ?", (state, A))
    support.seed(pg_store, run_id="run_gui_2")

    out = await _send(pg_store, laptop, run_id="run_gui_2")

    assert _group(out, A) == ("failed", "busy")
    assert support.ledger_rows(pg_store)[A]["run_id"] == support.RUN


@pytest.mark.parametrize("said", ["FILE_NOT_FOUND", "INVALID_FILE"])
@pytest.mark.asyncio
async def test_an_overtaken_attempt_cannot_undo_a_confirmation(
        pg_store, laptop, monkeypatch, said):
    """The other attempt of the same run confirms while this one is being told no."""
    works = laptop.destination.confirm

    def overtaken(call):
        if call["arguments"]["employee_code"] == "001":
            with pg_store._conn() as c:
                pg_store._exec(c, "UPDATE file_transfers SET state = 'confirmed' "
                                  "WHERE name_key = ?", (A,))
            raise Shelf.error(400, said)
        return works(call)

    monkeypatch.setattr(laptop.destination, "confirm", overtaken)

    out = await _send(pg_store, laptop)

    assert out["done"] == 4 and laptop.destination.stored.count(A) == 1


@pytest.mark.parametrize(("receipt", "code"), [(17, None), ("https://x/y", "link_invalid"),
                                               (True, "link_invalid"), ("", "link_invalid")])
@pytest.mark.asyncio
async def test_a_receipt_is_an_id_kept_as_it_was_given(
        pg_store, laptop, monkeypatch, receipt, code):
    link, works, seen = laptop.destination.link, laptop.destination.confirm, []

    def linked(call):
        out = link(call)
        if call["arguments"]["employee_code"] == "001":
            out["data"]["fileId"] = receipt
        return out

    def confirm(call):
        seen.append(call["arguments"]["file_id"])
        return {"success": True} if seen[-1] == 17 else works(call)

    support.install(monkeypatch, laptop, link=linked)
    monkeypatch.setattr(laptop.destination, "confirm", confirm)

    out = await _send(pg_store, laptop)

    assert _group(out, A) == (("failed", code) if code else ("done", None))
    assert (17 in seen) is (code is None)


@pytest.mark.asyncio
async def test_a_file_sent_before_the_step_had_a_confirm_is_left_to_a_person(pg_store, laptop):
    laptop.degrade["file_move"] = "write_denied"
    await _send(pg_store, laptop, confirm=None)
    _end_run(pg_store, support.RUN)
    support.seed(pg_store, run_id="run_gui_2")

    out = await _send(pg_store, laptop, run_id="run_gui_2")

    assert out["failed"] == 4 and _group(out, A) == ("failed", "uncertain")
    assert laptop.destination.stored.count(A) == 1 and not laptop.destination.confirmed


@pytest.mark.parametrize("hosts", [[support.HOST], [BUCKET]])
@pytest.mark.asyncio
async def test_an_old_cowork_gets_no_form_and_no_host_with_a_path(
        pg_store, monkeypatch, hosts):
    support.seed(pg_store)
    old = support.Machine(pg_store, support.ready_device(pg_store, hosts=hosts), FOUR, Shelf())
    support.install(monkeypatch, old)

    out = await _send(pg_store, old)

    assert out["failed"] == 4 and _group(out, D) == ("failed", "client_outdated")
    assert "Cập nhật Cowork" in out["rows"][0]["note"]
    assert old.payloads == [] and len(old.destination.issued) == 1


@pytest.mark.asyncio
async def test_too_many_calls_waits_a_minute_whoever_says_it(pg_store, laptop, monkeypatch):
    waits, sleep = [], tools.asyncio.sleep

    async def note(seconds, *rest):
        if seconds > 50:
            waits.append(seconds)
            return await sleep(0)
        return await sleep(seconds, *rest)

    monkeypatch.setattr(tools.asyncio, "sleep", note)
    laptop.destination.answers = [""] * 5  # a gateway's own 429: no error code in its body

    out = await _send(pg_store, laptop, paced=True, rate_per_minute=600)

    assert out["done"] == 4 and laptop.destination.stored.count(A) == 1
    assert len(waits) == 5 and 50 < min(waits)
    assert max(waits) <= tools.RATE_LIMIT_WAIT_S + tools.RATE_LIMIT_JITTER_S


# ── where a file may go ─────────────────────────────────────────────────────

@pytest.mark.parametrize(("path", "covered"), [
    ("/kho/a", True), ("/kho", True), ("/kho/", True), ("/kho/a/b", True),
    ("/kho//", False), ("/kho/đ", False), ("/kho/{a}", False), ("/kho/a b", False), ("/kho-khac/a", False), ("/a", False),
    ("/kho/../a", False), ("/kho/%2e%2e/a", False), ("/kho/a%2Fb", False), ("//kho/a", False),
    ("/kho/a//b", False), ("/kho/./a", False), ("/KHO/a", False), ("", False)])
def test_a_link_must_stay_in_the_declared_bucket(path, covered):
    assert features.covers([BUCKET], support.HOST, path) is covered
    assert features.covers([support.HOST], support.HOST, path) is True
    assert features.covers([BUCKET], "other.example.test", path) is False


@pytest.mark.parametrize("raw", [f"{BUCKET}/../x", f"{BUCKET}/", f"{BUCKET}//x", f"{BUCKET}/%2e",
                                 f"{BUCKET}/a b", f"{BUCKET}?x=1", f"{BUCKET}/*",
                                 f"{support.HOST}/" + "a" * 300])
def test_a_declared_path_is_plain(raw):
    with pytest.raises(features.DeviceFeatureError):
        features.clean_upload_hosts([raw])


def test_a_declared_path_keeps_its_case():
    assert features.clean_upload_hosts([f"{support.HOST.upper()}:443/Kho/a"]) == [
        f"{support.HOST}/Kho/a"]


def _plan(**over):
    return planning.build({"server": "s", "tool": "t", "destination": "d", **Shelf.LINK, **over},
                          [])


def _answer(**upload):
    return {"data": {"upload": {"method": "POST", "url": f"https://{BUCKET}/x",
                                "fileField": "file", "fields": {"key": "k"}, **upload}}}


@pytest.mark.parametrize("bad", [
    {"fileField": None}, {"fileField": "key"}, {"fileField": "a b"}, {"fields": {"k": 1}},
    {"fields": {"k\r\nx": "v"}}, {"fields": {f"k{i}": "v" for i in range(31)}},
    {"fields": {"k": "v" * 8193}}, {"method": "DELETE"}, {"url": f"https://{BUCKET}\\x"},
    {"url": f"https://{BUCKET}/\tx"}, {"fileField": "KEY"},
    {"fields": {"key": "kho/${filename}"}}, {"fields": {"key": "k", "Success_Action_Redirect": "https://x.example.test"}}])
def test_a_form_the_machine_would_refuse_is_refused_here(bad):
    good = refusal.checked_link(_answer(), _plan(), hosts=[BUCKET], forms=True)
    assert good["method"] == "POST"
    with pytest.raises(refusal.Refused) as err:
        refusal.checked_link(_answer(**bad), _plan(), hosts=[BUCKET], forms=True)
    assert err.value.code == "link_invalid"


# ── what the system said ────────────────────────────────────────────────────

@pytest.mark.parametrize(("text", "kept"), [
    ('call failed, status: 404, response: {"success":false,"errorCode":"FILE_NOT_FOUND"}',
     "404:FILE_NOT_FOUND"),
    ("call failed, status: 429, response: API rate limit exceeded", "429:"),
    ("call failed, status: 429", "429:"),
    ('call failed, status: 400, response: {"errorCode":"Nguyễn An"}', ""),
    ("call failed, status: 502, response: <html>", ""),
    ('said: response: {"errorCode":"FILE_NOT_FOUND"}', "")])
def test_the_systems_error_code_reaches_the_step(text, kept):
    """Through the real hub hook: without it ``not_received_codes`` could never match."""
    hook = mcp_aegis_result.tool_error_hook(qualified="s.t", output_schema={}, is_write=True)
    result = {"isError": True, "content": [{"type": "text", "text": text}]}
    assert mcp_aegis_result.system_code(text) == kept
    if not kept:
        assert hook(result) is None
        return
    with pytest.raises(McpCallError) as err:
        hook(result)
    assert (err.value.reason, err.value.code, err.value.upstream_code) == ("http", "", kept)


@pytest.mark.parametrize(("exc", "code", "outside", "stop"), [
    (Shelf.error(404, "FILE_NOT_FOUND"), "not_received", False, False),
    (Shelf.error(400, "INVALID_FILE"), "refused:INVALID_FILE", False, False),
    (Shelf.error(500, "INTERNAL_ERROR"), "not_confirmed", True, False),
    (Shelf.error(408, "SLOW"), "not_confirmed", True, False),
    (McpCallActivityError("x", reason="timeout"), "not_confirmed", True, False),
    (McpCallActivityError("x", reason="schema"), "not_confirmed", False, True),
    (Shelf.error(403, "FORBIDDEN"), "not_confirmed", False, True),
    (Shelf.error(409, "CONFLICT"), "not_confirmed", False, False),
    (McpCallActivityError("x", reason="http", code="not_found"), "not_confirmed", False, False),
    (McpCallActivityError("x", reason="not_permitted"), "not_confirmed", False, True)])
def test_only_an_answer_about_the_file_ends_a_confirmation(exc, code, outside, stop):
    out = refusal.confirm_refusal(exc, frozenset({"FILE_NOT_FOUND"}))
    assert (out.code, out.outside, out.stop) == (code, outside, stop)
    assert out.final is code.startswith("refused:")


@pytest.mark.parametrize(("body", "code"), [
    ({"success": True}, None), ({}, None), ({"errorCode": None}, None),
    ({"success": False}, "not_confirmed"), ({"errorCode": "FILE_NOT_FOUND"}, "not_received"),
    ({"success": False, "errorCode": "INVALID_FILE"}, "refused:INVALID_FILE")])
def test_an_error_body_handed_back_as_an_answer_is_not_a_yes(body, code):
    out = refusal.refused_answer(body, frozenset({"FILE_NOT_FOUND"}))
    assert (out and out.code) == code


@pytest.mark.asyncio
async def test_a_no_in_a_plain_answer_of_the_link_tool_fails_that_file(
        pg_store, laptop, monkeypatch):
    link = laptop.destination.link
    support.install(monkeypatch, laptop, link=lambda c: (
        {"success": False, "errorCode": "EMPLOYEE_NOT_FOUND"}
        if c["arguments"]["employee_code"] == "002" else link(c)))

    out = await _send(pg_store, laptop)

    assert out["done"] == 3 and _group(out, B) == ("failed", "refused:EMPLOYEE_NOT_FOUND")


def test_an_employee_the_system_does_not_know_is_not_an_outage():
    out = refusal.link_refusal(Shelf.error(404, "EMPLOYEE_NOT_FOUND"))
    assert (out.code, out.outside, out.stop) == ("refused:EMPLOYEE_NOT_FOUND", False, False)


# ── what may be declared ────────────────────────────────────────────────────

@pytest.mark.parametrize("bad", [
    {"tool": ""}, {"receipt_fields": {}}, {"receipt_fields": {"a": 1}}, {"arguments": []},
    {"not_received_codes": "FILE_NOT_FOUND"}, {"not_recieved_codes": ["X"]}])
def test_a_confirm_that_cannot_work_is_refused_before_sending(bad):
    with pytest.raises(planning.PlanError):
        _plan(confirm={**Shelf.CONFIRM, **bad})


def _definition(confirm) -> dict:
    steps = [dict(s) for s in support.DEFINITION["steps"]]
    steps[2]["inputs"] = {**steps[2]["inputs"], "confirm": confirm}
    return {**support.DEFINITION, "steps": steps}


def test_the_confirm_tool_counts_for_the_approval():
    def lookup(server, tool):
        level = "L4" if tool == "confirm_file" else "L0"
        return {"effects": "write", "delegation_level": level, "destructive": False}

    definition = _definition(Shelf.CONFIRM)
    assert mcp_targets.call_targets(definition["steps"][2]["inputs"]) == [
        ("store", "issue_link"), ("store", "confirm_file")]
    assert mcp_gate.mcp_step_levels(definition, tool_lookup=lookup) == {support.STEP: "L4"}
    for bad in ("confirm_file", {}, {"tool": "${a.b}"}):
        with pytest.raises(mcp_gate.McpGateError):
            mcp_gate.mcp_step_levels(_definition(bad))
