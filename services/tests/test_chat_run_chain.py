"""Chat follows a run into the runs it handed work to (spec chat-inline-approval R-1, R-5).

The parent of a hand-off ends ``succeeded`` whatever the child does (real pair on CI:
``run_8883b640b06e40ec`` → ``run_0189b2d2b1b84984``, child failed, chat said done). Pure:
rows shaped like ``Store.get_run`` (no database), real walker, real composer, real relay.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from services.api import _kb_chat_follow
from services.api.auth import Principal
from services.runtime.activities import handoff as engine_handoff
from services.runtime.ai import chat_cards, chat_run_chain as chain_mod, chat_run_followup
from services.runtime.ai import chat_stream, kb_run_message, surface_cowork
from services.runtime.ai.chat_run_chain import (
    GENERIC_FAILURE, MAX_DEPTH, MAX_RUNS, STOP_DEPTH, STOP_UNREADABLE, RunChain, effective_run,
    safe_failure_reason, walk,
)
from services.runtime.ai.chat_run_followup import compose, recheck_chip_id
from services.runtime.workflow_versions import runtime_load

TENANT = "fptshop"
USER = "ams.user"


def _run(run_id: str, status: str = "succeeded", *, to: dict | None = None,
         parent: str | None = None, initiator: str = "handoff", tenant: str = TENANT,
         wf: str | None = None, **extra) -> dict:
    outputs = {step: {"run_id": child, "handoff": True, "target_workflow": f"wf_{child}"}
               for step, child in (to or {}).items()}
    return {"run_id": run_id, "workflow_id": wf or f"wf_{run_id}", "status": status,
            "tenant_id": tenant, "initiator": initiator, "parent_run_id": parent,
            "workflow_name": f"Quy trình {run_id}", "outputs_json": outputs or None,
            "inputs_json": {}, "error": None, **extra}


def _walk(rows: dict[str, dict], root: str, definitions: dict | None = None) -> RunChain:
    return walk(rows[root], read_run=rows.get,
                read_definition=lambda r: (definitions or {}).get(r["run_id"]))


def _ids(chain: RunChain) -> list[str]:
    return list(chain.run_ids)


class _Store:
    """The ``Store`` surface the chat reads, over plain rows."""

    def __init__(self, *runs: dict, approvals: tuple = ()) -> None:
        self.rows = {r["run_id"]: r for r in runs}
        self.approvals = list(approvals)

    def get_run(self, run_id):
        return self.rows.get(run_id)

    def list_steps(self, run_id):
        return []

    def list_approvals(self, status=None, run_id=None, tenant_id=None):
        return [a for a in self.approvals if (not status or a["status"] == status)
                and (not run_id or a["run_id"] == run_id)]

    def get_approval(self, approval_id):
        return next((a for a in self.approvals if a["approval_id"] == approval_id), None)

    def _conn(self):
        return _Conn()


class _Conn:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def commit(self):
        return None


def _approval(run_id: str, approval_id: str = "appr_1", status: str = "pending") -> dict:
    return {"approval_id": approval_id, "run_id": run_id, "status": status,
            "step_id": "s_approve", "approver_role": "ams.approver", "payload_json": {},
            "created_at": "2026-11-06T02:00:00+00:00", "decided_by": None, "decided_at": None,
            "comment": None}


@pytest.fixture()
def seams(monkeypatch):
    """The two reads ``message_for`` makes outside the run rows."""
    monkeypatch.setattr(surface_cowork, "guard_answer", lambda conn, **kw: None)
    monkeypatch.setattr(surface_cowork, "workflow_context",
                        lambda conn, wf, tenant: {"name": f"Tên {wf}"})
    monkeypatch.setattr(runtime_load, "definition_for_activity",
                        lambda store, wf, run_id="": ({"steps": [{"id": "s1"}]}, "live"))


# ── the walk ─────────────────────────────────────────────────────────────────

def test_the_limits_are_the_engine_s_own():
    assert chain_mod.MAX_DEPTH == engine_handoff.MAX_CHAIN_DEPTH
    assert chain_mod.HANDOFF_INITIATOR == engine_handoff.INITIATOR


def test_the_chain_reaches_the_uc_and_w1_04_through_the_reentry_boundary():
    """#2373: W1-01 → W1-02 → W1-01' → use case → W1-02 → W1-04 is 5 hand-offs deep; the walk
    follows all of them (RED with the old limit 3: it stops at the 4th run)."""
    assert MAX_DEPTH == engine_handoff.MAX_CHAIN_DEPTH == 6
    names = ["w101", "w102", "w101b", "uc", "w102b", "w104"]
    rows = {n: _run(n, to={"h": names[i + 1]} if i + 1 < len(names) else None,
                    parent=names[i - 1] if i else None, initiator=USER if i == 0 else "handoff")
            for i, n in enumerate(names)}
    chain = _walk(rows, "w101")
    assert _ids(chain) == names and chain.stopped is None


def test_a_run_with_no_handoff_reads_nothing_more():
    """RED if the walk starts reading for runs that hand nothing on (blast radius)."""
    def boom(*a):
        raise AssertionError("no extra read for a run with no hand-off")

    root = _run("p", initiator=USER)
    root["outputs_json"] = {"s1": {"run_id": "looks_like_one"}, "s2": "text"}  # no handoff: true
    chain = walk(root, read_run=boom, read_definition=boom)
    assert chain.runs == (root,) and chain.stopped is None and not chain.handed_off


def test_one_level_and_two_levels():
    rows = {"p": _run("p", to={"h": "c"}, initiator=USER),
            "c": _run("c", to={"h": "d"}, parent="p"), "d": _run("d", parent="c")}
    assert _ids(_walk(rows, "p")) == ["p", "c", "d"]
    assert _ids(_walk(rows, "c")) == ["c", "d"]


def test_past_the_depth_limit_it_stops_and_says_so():
    names = [f"r{i}" for i in range(MAX_DEPTH + 2)]
    rows = {n: _run(n, to={"h": names[i + 1]} if i + 1 < len(names) else None,
                    parent=names[i - 1] if i else None) for i, n in enumerate(names)}
    chain = _walk(rows, "r0")
    assert _ids(chain) == names[:MAX_DEPTH + 1]
    assert chain.stopped == STOP_DEPTH


def test_too_many_runs_stops_and_says_so():
    children = {f"h{i:02d}": f"c{i:02d}" for i in range(MAX_RUNS + 3)}
    rows = {"p": _run("p", to=children, initiator=USER)}
    rows.update({c: _run(c, parent="p") for c in children.values()})
    chain = _walk(rows, "p")
    assert len(chain.runs) == MAX_RUNS and chain.stopped == STOP_DEPTH


def test_a_cycle_ends():
    rows = {"a": _run("a", to={"h": "b"}, parent="b"), "b": _run("b", to={"h": "a"}, parent="a")}
    assert _ids(_walk(rows, "a")) == ["a", "b"]


def test_a_child_in_another_tenant_is_not_read_and_the_chain_says_so():
    rows = {"p": _run("p", to={"h": "x"}, initiator=USER),
            "x": _run("x", parent="p", tenant="long_chau", status="failed", error="bí mật")}
    chain = _walk(rows, "p")
    assert _ids(chain) == ["p"] and chain.stopped == STOP_UNREADABLE


def test_a_step_output_alone_does_not_open_someone_elses_run():
    """A tool or model step can return ``{handoff: true, run_id}``. RED if the walk trusts
    the output: the person would read a run that never descended from theirs."""
    other = _run("other", parent="someone_else", status="failed")
    rows = {"p": _run("p", to={"s_tool": "other"}, initiator=USER), "other": other}
    assert _ids(_walk(rows, "p", {"p": {"steps": [{"id": "s_tool", "type": "action"}]}})) == ["p"]
    person_run = _run("other", initiator="someone", parent="p")         # not a hand-off's run
    assert _ids(_walk({"p": rows["p"], "other": person_run}, "p")) == ["p"]
    wrong_target = _run("other", parent="p", wf="wf_something_else")
    assert _ids(_walk({"p": rows["p"], "other": wrong_target}, "p")) == ["p"]


def test_a_reused_child_counts_only_for_a_declared_handoff_step():
    """``activities/handoff.live_handoff`` returns a live run another parent minted."""
    rows = {"p": _run("p", to={"h": "c"}, initiator=USER),
            "c": _run("c", parent="first_parent", inputs_json={"_on_behalf_of": USER})}
    declared = {"p": {"steps": [{"id": "h", "type": "handoff"}]}}
    assert _ids(_walk(rows, "p", declared)) == ["p", "c"]


def test_several_handoffs_come_in_step_order_whatever_the_output_order():
    rows = {"p": _run("p", to={"z_first": "c1", "a_second": "c2"}, initiator=USER),
            "c1": _run("c1", parent="p"), "c2": _run("c2", parent="p")}
    definition = {"p": {"steps": [{"id": "z_first"}, {"id": "other"}, {"id": "a_second"}]}}
    assert _ids(_walk(rows, "p", definition)) == ["p", "c1", "c2"]
    rows["p"]["outputs_json"] = dict(reversed(list(rows["p"]["outputs_json"].items())))
    assert _ids(_walk(rows, "p", definition)) == ["p", "c1", "c2"]
    assert _ids(_walk(rows, "p")) == ["p", "c2", "c1"]                    # no definition: by id


@pytest.mark.parametrize("statuses,expected", [
    (["succeeded"], "r0"),
    (["failed"], "r0"),
    (["succeeded", "succeeded"], "r1"),
    (["succeeded", "running"], "r1"),
    (["succeeded", "awaiting_approval", "running"], "r1"),
    (["succeeded", "failed", "succeeded"], "r1"),
    (["succeeded", "degraded", "failed"], "r1"),
    (["succeeded", "succeeded", "cancelled"], "r2"),
    (["succeeded", "succeeded", "succeeded"], "r2"),
    (["degraded", "succeeded"], "r0"),                 # a clean child never hides the stop
    (["degraded", "running"], "r1"),
    (["running", "succeeded"], "r0"),
    (["awaiting_approval", "awaiting_approval"], "r0"),
])
def test_the_effective_run(statuses, expected):
    runs = tuple(_run(f"r{i}", s) for i, s in enumerate(statuses))
    assert effective_run(runs)["run_id"] == expected


# ── what the message says ────────────────────────────────────────────────────

@pytest.mark.parametrize("error,expected", [
    ("McpCallError: Anh/chị 90099 chưa đăng ký PAT Jira.", "Anh/chị 90099 chưa đăng ký PAT Jira."),
    ("Không có quyền ghi vào dự án.", "Không có quyền ghi vào dự án."),
    ("ValueError: session sess_x has no bound fetch worker", GENERIC_FAILURE),
    ("Activity task failed", GENERIC_FAILURE),
    ('Traceback (most recent call last): File "workflow.py" lỗi', GENERIC_FAILURE),
    ("Lỗi kết nối tới https://internal.host/api", GENERIC_FAILURE),
    ("", GENERIC_FAILURE), (None, GENERIC_FAILURE),
])
def test_a_failure_reason_is_for_people_or_it_is_generic(error, expected):
    assert safe_failure_reason({"error": error}) == expected


def _message(seams_store, root: dict):
    return kb_run_message.message_for(_Conn(), seams_store, root, turn_id="t1")


def test_a_failed_child_is_said_with_its_reason_never_as_done(seams):
    """#1910 part 2. RED when the message is composed from the parent again."""
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "failed", parent="p", error="McpCallError: Tài khoản Jira chưa có quyền.")
    message = _message(_Store(parent, child), parent)
    assert message.run_id == "c" and message.kind == "run_result" and message.phase == "failed"
    assert "Việc chạy không thành công. Lý do: Tài khoản Jira chưa có quyền." in message.text
    assert "Xong việc" not in message.text
    assert "được chuyển tiếp từ «Quy trình p»" in message.text
    assert message.text.endswith("Chi tiết lượt chạy: /runs/c")
    status = message.cards[0]
    assert status["card"] == "run_status" and status["run_id"] == "c"
    assert status["phase"] == "failed" and "Tài khoản Jira chưa có quyền" in status["status_text"]
    assert message.title == "Quy trình p"
    assert kb_run_message.envelope(message)["chain_run_ids"] == ["p", "c"]


def test_an_internal_error_of_a_child_never_reaches_the_chat(seams):
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "failed", parent="p", error="KeyError: 'rows' at step s03 psycopg")
    message = _message(_Store(parent, child), parent)
    assert GENERIC_FAILURE in message.text
    blob = message.text + json.dumps(message.cards, ensure_ascii=False)
    assert "psycopg" not in blob and "KeyError" not in blob


def test_a_held_message_drops_the_reason_from_the_card_too(monkeypatch, seams):
    monkeypatch.setattr(surface_cowork, "guard_answer", lambda conn, **kw: "HELD")
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "failed", parent="p", error="Không có quyền ghi vào dự án.")
    message = _message(_Store(parent, child), parent)
    assert message.text == "HELD" and "Lý do" not in message.cards[0]["status_text"]


def test_a_child_waiting_for_approval_brings_its_card_into_the_message(seams):
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "awaiting_approval", parent="p")
    message = _message(_Store(parent, child, approvals=(_approval("c"),)), parent)
    assert message.kind == "run_follow" and message.run_id == "c"
    assert [c["card"] for c in message.cards] == ["run_status", "approval"]
    card = message.cards[1]
    assert card["approval_id"] == "appr_1" and card["run_id"] == "c" and card["state"] == "pending"
    # stored in the transcript ⇒ nothing about any viewer in it (R-2)
    assert "can_decide" not in card and "blocked_reason" not in card
    assert "Có kết quả em sẽ báo" in message.text


def test_an_approval_card_of_another_run_is_not_shown_on_this_one(seams):
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "running", parent="p")
    stale = chat_cards.approval_from_row(_approval("p", "appr_parent"))
    message = kb_run_message.message_for(_Conn(), _Store(parent, child), parent, turn_id="t1",
                                         approval_card=stale)
    assert [c["card"] for c in message.cards] == ["run_status"]


def test_a_child_offers_no_recheck_chip_because_the_chip_cannot_work_on_it(seams):
    """``prepare_recheck`` only re-runs the caller's OWN run; a child's initiator is
    ``handoff``, so the chip would answer 404."""
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "degraded", parent="p", error="Chưa làm được bước cuối.")
    message = _message(_Store(parent, child), parent)
    assert "Chưa làm được bước cuối." in message.text
    assert all(c["card"] != "next_steps" for c in message.cards)
    assert "kiểm lại" not in message.text


def test_the_platform_stamps_on_a_child_are_not_the_request(seams):
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "running", parent="p")
    child["inputs_json"] = {"ticket": "FADS-1", "chain": TENANT, "_on_behalf_of": USER,
                            "_handoff": {"parent_run_id": "p"}}
    text = _message(_Store(parent, child), parent).text
    assert "• ticket: FADS-1" in text
    assert "_handoff" not in text and "_on_behalf_of" not in text


def test_over_the_limit_the_message_says_so_and_links_the_run(seams):
    names = [f"r{i}" for i in range(MAX_DEPTH + 2)]
    rows = [_run(n, to={"h": names[i + 1]} if i + 1 < len(names) else None,
                 parent=names[i - 1] if i else None,
                 initiator=USER if i == 0 else "handoff") for i, n in enumerate(names)]
    message = _message(_Store(*rows), rows[0])
    assert f"dài hơn {MAX_DEPTH} nấc" in message.text and f"/runs/r{MAX_DEPTH}" in message.text


def test_the_tables_of_the_run_that_handed_on_stay_in_the_message(monkeypatch, seams):
    """Spec chat-run-result-tables: a run's result tables are in its message. RED if the
    move to the child drops them."""
    monkeypatch.setattr(kb_run_message, "_result_card", lambda store, run, **kw:
                        {"card": "run_result", "run_id": run["run_id"]}
                        if run["run_id"] == "p" else None)
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "failed", parent="p")
    message = _message(_Store(parent, child), parent)
    assert [c["card"] for c in message.cards] == ["run_status", "run_result"]
    assert message.cards[1]["run_id"] == "p"


# ── a run with no hand-off: exactly as before ────────────────────────────────

GOLD_CARD = {"card": "run_status", "run_id": "p", "workflow_id": "wf_p", "phase": "failed",
             "step_index": 0, "steps_total": 1, "step_id": None,
             "status_text": "Việc chạy không thành công.", "degraded_reason": None,
             "artifacts": []}


def test_no_handoff_message_is_byte_for_byte_what_it_was(seams):
    """Literal copied from ``origin/ci`` (dc19754e) output. RED on ANY change."""
    run = _run("p", "failed", initiator=USER, error="ValueError: secret detail")
    message = _message(_Store(run), run)
    assert message.text == ("«Tên wf_p»: Việc chạy không thành công.\n"
                            "Chi tiết lượt chạy: /runs/p")
    assert list(message.cards) == [GOLD_CARD]
    assert kb_run_message.envelope(message) == {"run_id": "p", "kind": "run_result",
                                                "phase": "failed", "cards": [GOLD_CARD]}
    assert message.title == "Tên wf_p"


def test_no_handoff_degraded_still_offers_the_recheck_chip(seams):
    run = _run("p", "degraded", initiator=USER, error="Chưa đăng nhập.")
    message = _message(_Store(run), run)
    assert message.cards[-1]["options"][0]["id"] == recheck_chip_id("p")
    assert "chain_run_ids" not in kb_run_message.envelope(message)


def test_compose_without_a_chain_keeps_the_stamps_rule_out_of_real_inputs():
    run = _run("p", "running", initiator=USER)
    run["inputs_json"] = {"username": "90001"}
    message = compose(run=run, steps=[], definition={}, name="N", guard=lambda t: None)
    assert "• username: 90001" in message.text


# ── after the stream: the run-end hook reaches the child ─────────────────────

@pytest.fixture()
def rows(monkeypatch, seams):
    """Doubles the ``kb_message`` row door; the rest of the hook is real."""
    written: list = []
    links: dict[str, str] = {}

    def _write(conn, *, tenant_id, conversation_id, message):
        key = (message.run_id, message.kind)
        if key not in [(m.run_id, m.kind) for _c, m in written]:
            written.append((conversation_id, message))
            links.setdefault(message.run_id, conversation_id)
        return f"msg_{message.run_id}_{message.kind}", True

    monkeypatch.setattr(kb_run_message, "write", _write)
    monkeypatch.setattr(kb_run_message, "conversation_of",
                        lambda conn, tenant_id, run_id: links.get(run_id))
    return SimpleNamespace(written=written, links=links)


def test_the_parent_ending_writes_the_child_s_wait_then_the_child_ending_writes_its_result(rows):
    """Window closed on the parent ⇒ parent ends ⇒ message about the parked child ⇒ decision
    ⇒ child ends ⇒ its result. RED when ``post_result`` looks only at the run it was given,
    or drops a non-``run_result`` message."""
    rows.links["p"] = "conv_1"
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "awaiting_approval", parent="p")
    store = _Store(parent, child, approvals=(_approval("c"),))
    assert kb_run_message.post_result("p", store=store) == "msg_c_run_follow"
    assert kb_run_message.post_result("p", store=store) == "msg_c_run_follow"  # signalled twice
    child["status"] = "failed"
    child["error"] = "Không có quyền ghi vào dự án."
    assert kb_run_message.post_result("c", store=store) == "msg_c_run_result"
    assert [(c, m.run_id, m.kind) for c, m in rows.written] == [
        ("conv_1", "c", "run_follow"), ("conv_1", "c", "run_result")]
    assert "Không có quyền ghi vào dự án." in rows.written[1][1].text


def test_a_child_that_ends_first_finds_the_conversation_through_its_parent(rows):
    rows.links["p"] = "conv_1"
    store = _Store(_run("p", to={"h": "c"}, initiator=USER), _run("c", parent="p"))
    assert kb_run_message.post_result("c", store=store) == "msg_c_run_result"
    assert rows.written[0][0] == "conv_1"


def test_a_child_does_not_cross_a_tenant_to_find_a_conversation(rows):
    rows.links["p"] = "conv_other"
    store = _Store(_run("p", to={"h": "c"}, tenant="long_chau"), _run("c", parent="p"))
    assert kb_run_message.post_result("c", store=store) is None


def test_a_grandchild_is_reached_when_the_child_ends(rows):
    rows.links["c"] = "conv_1"
    store = _Store(_run("p", to={"h": "c"}, initiator=USER),
                   _run("c", to={"h": "d"}, parent="p"), _run("d", "running", parent="c"))
    assert kb_run_message.post_result("c", store=store) == "msg_d_run_follow"
    assert kb_run_message.envelope(rows.written[0][1])["chain_run_ids"] == ["c", "d"]


def test_a_run_outside_any_conversation_still_writes_nothing(rows):
    store = _Store(_run("p", to={"h": "c"}, initiator=USER), _run("c", parent="p"))
    assert kb_run_message.post_result("c", store=store) is None
    assert rows.written == []


# ── the live turn ────────────────────────────────────────────────────────────

VIEWER = Principal(username=USER, email="", name="", roles=["ams.approver"], groups=[],
                   tenant_id=TENANT)


def _follow(monkeypatch, store, root: dict, **prepared) -> list[tuple[str, dict]]:
    from services.api import _chat_dispatch, _kb_chat_viewer, _kb_db
    from services.runtime.ai import kb_answer_store

    monkeypatch.setattr(_kb_chat_follow, "tool_reply_now", lambda prepared: None)
    monkeypatch.setattr(_chat_dispatch, "tool_reply_now", lambda prepared: None)
    monkeypatch.setattr(_kb_db, "kb_connection", _Conn)
    monkeypatch.setattr(kb_answer_store, "create_conversation", lambda *a, **kw: "conv_new")
    monkeypatch.setattr(kb_run_message, "write", lambda conn, *, tenant_id, conversation_id,
                        message: (f"msg_{message.run_id}", True))
    monkeypatch.setattr(_kb_chat_viewer, "viewer_cards",
                        lambda cards, principal, *, store: [dict(c) for c in cards])
    from services.api import routes_chat_gateway

    monkeypatch.setattr(routes_chat_gateway, "_pending_approval",
                        lambda store, run_id, tenant_id: next(
                            iter(store.list_approvals(status="pending", run_id=run_id)), None))
    payload = {"run_id": root["run_id"], "workflow_id": root["workflow_id"], "store": store,
               "steps_total": 1, **prepared}

    async def go():
        return [f async for f in _kb_chat_follow.follow_stream(
            payload, principal=VIEWER, tenant_id=TENANT, turn_id="t1", conversation_id=None)]

    out = []
    for block in asyncio.run(go()):
        name, data = block.strip().split("\n", 1)
        out.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


def test_the_stream_follows_the_child_in_the_same_turn(monkeypatch, seams):
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "awaiting_approval", parent="p")
    frames = _follow(monkeypatch, _Store(parent, child, approvals=(_approval("c"),)), parent)
    assert [n for n, _ in frames] == ["card", "card", "done"]
    assert [(d["run_id"], d["phase"]) for _, d in frames[:2]] == [
        ("p", "succeeded"), ("c", "awaiting_approval")]
    done = frames[-1][1]
    assert done["intent"] == "run_follow" and done["message_id"] == "msg_c"
    assert [c["card"] for c in done["cards"]] == ["run_status", "approval"]
    assert done["cards"][1]["run_id"] == "c"


def test_the_stream_reports_a_failed_child_as_failed(monkeypatch, seams):
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "failed", parent="p", error="Không có quyền ghi vào dự án.")
    done = _follow(monkeypatch, _Store(parent, child), parent)[-1][1]
    assert done["intent"] == "run_result" and done["cards"][0]["phase"] == "failed"
    assert "Không có quyền ghi vào dự án." in done["reply"] and "Xong việc" not in done["reply"]


def test_no_handoff_stream_is_byte_for_byte_what_it_was(monkeypatch, seams):
    run = _run("p", initiator=USER)
    frames = _follow(monkeypatch, _Store(run), run)
    status = {**GOLD_CARD, "phase": "succeeded", "status_text": "Xong việc."}
    assert frames == [("card", status), ("done", {
        "reply": "«Tên wf_p»: Xong việc.\nChi tiết lượt chạy: /runs/p", "verdict": "answered",
        "tier": "intent", "intent": "run_result", "scope": None, "scope_options": [],
        "citations": [], "contact": "", "turn_id": "t1", "conversation_id": "conv_new",
        "message_id": "msg_p", "standalone_question": None, "clarify_options": [],
        "cards": [status]})]


def test_the_chain_shares_one_relay_window(monkeypatch, seams):
    """RED when each run of the chain gets its own ``RELAY_MAX_SECONDS``: a chain could then
    hold the HTTP response open several times the ceiling."""
    seen: list[float] = []
    real = chat_stream.relay_run_status

    async def spy(**kw):
        seen.append(kw["max_seconds"])
        async for card in real(**kw):
            yield card

    monkeypatch.setattr(chat_stream, "relay_run_status", spy)
    monkeypatch.setattr(chat_stream, "RELAY_MAX_SECONDS", 100.0)
    parent = _run("p", to={"h": "c"}, initiator=USER)
    _follow(monkeypatch, _Store(parent, _run("c", parent="p")), parent)
    assert len(seen) == 2 and all(s <= 100.0 for s in seen) and seen[1] <= seen[0]


def test_the_chain_stops_following_when_the_window_is_gone(monkeypatch, seams):
    monkeypatch.setattr(chat_stream, "RELAY_MAX_SECONDS", 0.0)
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", "awaiting_approval", parent="p")
    frames = _follow(monkeypatch, _Store(parent, child), parent)
    assert [d["run_id"] for n, d in frames if n == "card"] == ["p"]
    assert frames[-1][1]["intent"] == "run_follow"      # the message still says the truth
    assert frames[-1][1]["cards"][0]["run_id"] == "c"


def test_a_reused_child_of_another_person_is_not_read_into_this_chat():
    """``live_handoff`` looks across parents and people: same item, another person's run. RED
    when a declared step is enough: their inputs, result tables and error would reach this chat."""
    rows = {"p": _run("p", to={"h": "c"}, initiator=USER),
            "c": _run("c", "failed", parent="first_parent", error="bí mật",
                      inputs_json={"_on_behalf_of": "someone.else"})}
    declared = {"p": {"steps": [{"id": "h", "type": "handoff"}]}}
    chain = _walk(rows, "p", declared)
    assert _ids(chain) == ["p"] and chain.stopped == STOP_UNREADABLE


def test_a_refused_child_is_the_run_spoken_about_not_a_clean_sibling():
    """A refused approval ends ``succeeded``. RED when only the status is read: the clean sibling
    after it would turn the message into "Xong việc"."""
    refused = _run("a", parent="p", outcome="rejected")
    runs = (_run("p", to={"h": "a", "i": "b"}, initiator=USER), refused, _run("b", parent="p"))
    assert effective_run(runs) is refused


def test_a_refused_child_is_said_as_refused_on_the_badge_too(seams):
    """R-4, the reject path. RED when the card keeps the phase's own "Xong việc."."""
    parent = _run("p", to={"h": "c"}, initiator=USER)
    child = _run("c", parent="p", outcome="rejected", outcome_detail={"reason": "Sai số tiền"})
    message = _message(_Store(parent, child), parent)
    assert "Yêu cầu không được duyệt. Lý do: Sai số tiền" in message.text
    assert message.cards[0]["status_text"] == chat_cards.REJECTED_TEXT
    assert "Xong việc" not in json.dumps(message.cards, ensure_ascii=False)


@pytest.mark.parametrize("error", [
    "HandoffTargetNotAllowed: quy trình đích 'wf_a' không nằm trong allowed_targets ['wf_b'] của bước",
    "Không kết nối được máy 10.1.2.3",
    "Không kết nối được db.agentos.svc tới cổng",
    "Hết giờ khi gọi tới cổng :8443",
])
def test_a_vietnamese_error_quoting_ids_or_addresses_stays_internal(error):
    """Engine refusals are Vietnamese but carry ids; RED when "has diacritics" is enough."""
    assert safe_failure_reason({"error": error}) == GENERIC_FAILURE


def test_a_nested_error_type_prefix_is_not_quoted():
    error = "ActivityError: ApplicationError: Tài khoản Jira chưa có quyền."
    assert safe_failure_reason({"error": error}) == "Tài khoản Jira chưa có quyền."


def test_request_rows_hide_platform_stamps_and_handed_over_inputs():
    """Real CI message of run_10af77f2a842403c showed the object key and ``_spawn_key``."""
    definition = {"inputs": [
        {"name": "issue_key", "label": "Mã ticket"},
        {"name": "evidence_ref", "label": "Ảnh bằng chứng", "handoff_only": True}]}
    rows = chat_run_followup.request_rows(definition, {
        "issue_key": "FADS-1", "evidence_ref": "minio://bucket/tenants/t/runs/r/a.png",
        "_spawn_key": "sha256:abc", "_handoff": {"step_id": "s"}, "_on_behalf_of": "someone"})
    assert rows == [("Mã ticket", "FADS-1")]


def test_request_rows_show_a_list_input_as_a_person_reads_it():
    """#2021: UAT INC-08.1 showed "Các mã đơn hàng: ['A', 'B']" (``str`` of the list)."""
    definition = {"inputs": [{"name": "order_codes", "label": "Các mã đơn hàng"},
                             {"name": "note", "label": "Ghi chú"}]}
    rows = chat_run_followup.request_rows(definition, {
        "order_codes": ["26111000001", "26111000002"], "note": [None, ""]})
    assert rows == [("Các mã đơn hàng", "26111000001, 26111000002")]


# ── #2372: a REUSED child of another chain, waiting on an approval the asker may decide ──

def _reused_rows(child_status: str = "awaiting_approval", **child_extra) -> dict:
    parent = _run("p", to={"h": "c"}, initiator=USER)
    parent["outputs_json"]["h"].update(reused=True)
    child = _run("c", child_status, parent="scanner_run", inputs_json={
        "_on_behalf_of": "factory.admin", "ticket_note": "bí mật"}, **child_extra)
    return {"p": parent, "c": child}


def _borrow(rows: dict, allow=lambda run: True) -> RunChain:
    return walk(rows["p"], read_run=rows.get, read_definition=lambda r: None, may_decide=allow)


def test_a_reused_child_waiting_on_an_approval_the_asker_may_decide_is_in_the_chain():
    """RED when ``_borrowable`` is removed: the card of FADS-52384 (run_92ad…) never reaches the chat."""
    chain = _borrow(_reused_rows())
    assert _ids(chain) == ["p", "c"] and chain.borrowed == {"c"} and chain.stopped is None
    assert chain.effective["run_id"] == "c"


def test_a_reused_child_the_asker_may_not_decide_stays_unreadable():
    chain = _borrow(_reused_rows(), allow=lambda run: False)
    assert _ids(chain) == ["p"] and chain.stopped == STOP_UNREADABLE and not chain.borrowed
    rows = _reused_rows()
    assert _ids(walk(rows["p"], read_run=rows.get, read_definition=lambda r: None)) == ["p"]


@pytest.mark.parametrize("child_extra", [
    {"tenant": "long_chau"}, {"initiator": "someone"}, {"wf": "wf_other"}])
def test_a_reused_child_failing_the_platform_checks_stays_unreadable(child_extra):
    assert _ids(_borrow(_reused_rows(**child_extra))) == ["p"]


def test_only_a_waiting_reused_child_is_borrowed_and_never_one_not_reused():
    assert _ids(_borrow(_reused_rows("failed", error="bí mật"))) == ["p"]
    assert _ids(_borrow(_reused_rows("succeeded"))) == ["p"]
    rows = _reused_rows()
    rows["p"]["outputs_json"]["h"].pop("reused")      # same child, but not a REUSE
    assert _ids(_borrow(rows)) == ["p"]


def test_a_borrowed_child_shows_only_its_status_and_pending_card(seams):
    rows = _reused_rows()
    store = _Store(rows["p"], rows["c"], approvals=(_approval("c"),))
    message = kb_run_message.message_for(_Conn(), store, rows["p"], turn_id=None,
                                         may_decide=lambda run: True)
    assert [c["card"] for c in message.cards] == ["run_status", "approval"]
    assert message.run_id == "c" and message.cards[1]["approval_id"] == "appr_1"
    assert "bí mật" not in json.dumps(message.cards, ensure_ascii=False) + message.text
    assert "•" not in message.text and "chuyển tiếp từ" not in message.text


def test_a_borrowed_run_quotes_no_skip_reason_of_the_other_chain():
    """RED when ``compose`` calls ``skip_notice`` for a borrowed run: the reason, interpolated
    from the other person's step outputs, would ride on the «chờ duyệt» headline."""
    definition = {"steps": [
        {"id": "s01_read", "type": "transform", "inputs": {}},
        {"id": "s02_check", "type": "transform", "inputs": {}, "depends_on": ["s01_read"],
         "guard": "s01_read.ok",
         "degrade_when_skipped": {"reason": "Chưa tra được.", "cases": [
             {"when": "not s01_read.ok",
              "reason": "Chưa tra được (${s01_read.error}) — AMS kiểm tra lại."}]}}]}
    rows = [{"step_id": "s01_read", "status": "succeeded",
             "outputs_json": {"ok": False, "error": "Mã nội bộ của người khác ZZ-9"}}]
    run = _run("c", "awaiting_approval", inputs_json={})

    def text(borrowed):
        ctx = chain_mod.ChainContext(borrowed=borrowed, run_ids=("p", "c"))
        return compose(run=run, steps=rows, definition=definition, name="n", turn_id=None,
                       guard=lambda t: None, chain=ctx).text

    assert "ZZ-9" in text(False)          # the own-chain path still says it (control)
    assert "ZZ-9" not in text(True) and "Chưa tra được" not in text(True)


def test_the_stream_never_relays_the_progress_of_a_borrowed_run(monkeypatch, seams):
    """RED when ``_next`` hands a borrowed run to ``relay_run_status``: its phase and
    ``degraded_reason`` (another person's error) would stream. Only the message shows it."""
    from services.api import _kb_chat_viewer

    rows = _reused_rows()
    rows["c"]["error"] = "bí mật của người khác"
    store = _Store(rows["p"], rows["c"], approvals=(_approval("c"),))
    monkeypatch.setattr(_kb_chat_viewer, "asker_may_decide", lambda s, p: lambda run: True)
    frames = _follow(monkeypatch, store, rows["p"])
    assert [(d["run_id"], d["phase"]) for n, d in frames if n == "card"] == [("p", "succeeded")]
    done = frames[-1][1]
    assert [c["card"] for c in done["cards"]] == ["run_status", "approval"]
    assert "bí mật" not in json.dumps(frames, ensure_ascii=False)


def test_a_borrowed_run_whose_gate_closes_is_not_followed_or_shown(monkeypatch, seams):
    from services.api import _kb_chat_viewer

    rows = _reused_rows()
    store = _Store(rows["p"], rows["c"], approvals=(_approval("c"),))
    monkeypatch.setattr(_kb_chat_viewer, "asker_may_decide", lambda s, p: lambda run: False)
    frames = _follow(monkeypatch, store, rows["p"])
    assert all(d.get("run_id") != "c" for _, d in frames if "run_id" in d)
    assert frames[-1][1]["cards"][0]["run_id"] == "p"
