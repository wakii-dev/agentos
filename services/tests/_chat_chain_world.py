"""The world of :mod:`services.tests.test_chat_chain_golden`: real chat write / read paths over
runs shaped like the CI chain ``kbc_ec04a0920c3c`` (synthetic data, no email, no phone).

Real: the route that opens the conversation (``_prepare_turn``), the SSE relay
(``follow_stream``), the run-end hook (``post_result``), the recap writer (``run_recap.post``),
the transcript read (``message_page`` + ``with_viewer_state``), and every workflow definition
(the AMS packs). Faked: the run / step / approval rows, the intent gateway, the output guard and
the recap model.

A scenario moves the runs by hand, so ordering (relay vs hook, parent vs child, client leaving)
is a script, never a race.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from services.api.auth import Principal

TENANT = "fptshop"
USER = "ams.user"
APPROVER = Principal(username=USER, email="", name="", roles=["ams.approver"], groups=[],
                     tenant_id=TENANT)
TICKET = "FADS-53455"
#: Longer than the stored title (``kb_answer_store.TITLE_CHARS``), as a pasted link can be.
LINK = f"https://reqs.frt.vn/browse/{TICKET}?" + "focusedCommentId=1&page=comment-tabpanel&" * 3
ORDER = "314381061191792399454012"

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"

NO_MONITOR = "Ticket chưa có Monitor — đã chuyển AMS gắn Monitor."
NOT_ESCALATED = ("Kết luận không cần chuyển đội dự án: giao AMS (Monitor) theo dõi, giữ nguyên "
                 "trạng thái ticket.")
REMINDED = "Đã nhắc 3 lần, requester chưa phản hồi"


@lru_cache(maxsize=1)
def workflows() -> dict[str, dict[str, Any]]:
    """``workflow id → {name, domain, definition}`` of every AMS pack."""
    found = {}
    for path in sorted(PACKS.glob("ams-*.json")):
        for item in json.loads(path.read_text(encoding="utf-8")).get("workflows") or ():
            found[item["id"]] = {"name": item["name"], "domain": item.get("domain") or "",
                                 "definition": item["definition"]}
    return found


def table(step: str, *rows: dict) -> tuple[str, dict]:
    return step, {"table": list(rows)}


def derived(step: str, **values: Any) -> tuple[str, dict]:
    return step, {"rows_derived": [values]}


class RunStore:
    """The ``Store`` surface the chat reads, over plain rows."""

    def __init__(self, connect: Callable[[], Any]) -> None:
        self.connect = connect
        self.runs: dict[str, dict] = {}
        self.steps: dict[str, list[dict]] = {}
        self.approvals: list[dict] = []

    def get_run(self, run_id):
        run = self.runs.get(run_id)
        return dict(run) if run else None

    def list_steps(self, run_id):
        return list(self.steps.get(run_id, []))

    def list_approvals(self, status=None, run_id=None, tenant_id=None):
        return [a for a in self.approvals if (not status or a["status"] == status)
                and (not run_id or a["run_id"] == run_id)]

    def get_approval(self, approval_id):
        return next((a for a in self.approvals if a["approval_id"] == approval_id), None)

    def list_artifacts(self, run_id):
        return []

    def _conn(self):
        return self.connect()


class World:
    """One chat and its runs. ``connect()`` yields a ``kb_*`` connection (memory or PG)."""

    def __init__(self, monkeypatch, connect: Callable[[], Any]) -> None:
        self.store = RunStore(connect)
        self.connect = connect
        self.conversation = ""
        #: Every ``(parent run, step)`` the script handed work off through.
        self.handed: list[tuple[str, str]] = []
        #: Called once, from inside the next message compose (the output guard).
        self.during_compose: Callable[[], None] | None = None
        self._wire(monkeypatch)

    def _wire(self, monkeypatch) -> None:
        from services.api import (_chat_dispatch, _kb_chat_follow, _kb_db, routes_approvals,
                                  routes_chat_gateway, routes_kb_chat)
        from services.runtime.ai import chat_stream, run_recap, surface_cowork
        from services.runtime.workflow_versions import runtime_load

        @contextmanager
        def connection():
            with self.connect() as conn:
                yield conn

        monkeypatch.setattr(_kb_db, "kb_connection", connection)
        monkeypatch.setattr(routes_kb_chat, "portal_turn", lambda *a, **kw: [])
        monkeypatch.setattr(runtime_load, "definition_for_activity",
                            lambda store, wf, run_id="": (workflows()[wf]["definition"], "live"))
        def guard_answer(conn, **kw):
            hook, self.during_compose = self.during_compose, None
            if hook:
                hook()

        monkeypatch.setattr(surface_cowork, "guard_answer", guard_answer)
        monkeypatch.setattr(_kb_chat_follow, "tool_reply_now", lambda prepared: None)
        monkeypatch.setattr(_chat_dispatch, "tool_reply_now", lambda prepared: None)
        monkeypatch.setattr(routes_approvals, "_get_store", lambda: self.store)
        monkeypatch.setattr(routes_approvals, "decide_refusal", lambda store, aid, p: None)
        monkeypatch.setattr(
            routes_chat_gateway, "_pending_approval",
            lambda store, run_id, tenant_id: next(
                iter(store.list_approvals(status="pending", run_id=run_id)), None))
        real_relay = chat_stream.relay_run_status

        async def quick_relay(**kw):
            async for card in real_relay(**{**kw, "poll_seconds": 0.001}):
                yield card

        monkeypatch.setattr(chat_stream, "relay_run_status", quick_relay)
        # the recap model (and the switches that decide whether one is asked for)
        monkeypatch.setattr(run_recap, "enabled", lambda store, tenant: True)
        monkeypatch.setattr(run_recap, "self_hosted", lambda: True)
        monkeypatch.setattr(run_recap, "_facts", lambda store, run: {"workflow": ""})
        monkeypatch.setattr(run_recap, "compose", lambda facts, **kw: run_recap.Recap(
            "verified", text="Em đã hoàn tất việc này.", action="none"))
        monkeypatch.setattr(run_recap, "schedule", lambda run_id, conv, *, tenant_id:
                            run_recap.post(run_id, conv, tenant_id=tenant_id, store=self.store))
        from services.runtime import run_summary

        monkeypatch.setattr(run_summary, "load", lambda run_id, store=None: None)

    # ── runs ──────────────────────────────────────────────────────────────────

    def start(self, run_id: str, workflow: str, *, parent: str | None = None,
              inputs: dict | None = None, rows: tuple = ()) -> None:
        self.store.runs[run_id] = {
            "run_id": run_id, "workflow_id": workflow, "status": "running", "tenant_id": TENANT,
            "initiator": "handoff" if parent else USER, "parent_run_id": parent,
            "workflow_name": workflows()[workflow]["name"], "outputs_json": None,
            "inputs_json": inputs or {}, "error": None}
        self.rows(run_id, *rows)

    def rows(self, run_id: str, *outputs: tuple, status: str = "succeeded") -> None:
        have = {r["step_id"]: r for r in self.store.steps.get(run_id, [])}
        for step_id, out in outputs:
            have[step_id] = {"step_id": step_id, "status": status, "outputs_json": out}
        self.store.steps[run_id] = list(have.values())

    def park(self, run_id: str, step: str) -> None:
        self.store.runs[run_id]["status"] = "awaiting_approval"
        self.store.approvals.append({
            "approval_id": f"appr_{run_id}", "run_id": run_id, "status": "pending",
            "step_id": step, "approver_role": "ams.approver", "payload_json": {},
            "created_at": "2026-12-09T17:00:43+00:00", "decided_by": None, "decided_at": None,
            "comment": None})

    def approve(self, run_id: str) -> None:
        for row in self.store.approvals:
            if row["run_id"] == run_id:
                row.update(status="approved", decided_by=USER,
                           decided_at="2026-12-09T17:01:30+00:00")
        self.store.runs[run_id]["status"] = "running"

    def hand_off(self, parent: str, step: str, child: str, workflow: str, **kw: Any) -> None:
        self.start(child, workflow, parent=parent, **kw)
        self.handed.append((parent, step))
        run = self.store.runs[parent]
        run["outputs_json"] = {**(run["outputs_json"] or {}),
                               step: {"run_id": child, "handoff": True,
                                      "target_workflow": workflow}}

    def end(self, run_id: str, status: str = "succeeded", *, skipped: tuple = (),
            error: str | None = None) -> None:
        """The run ends: every declared-skip step has a row except ``skipped`` (the engine
        writes none for a hand-off it did not take), then the run row."""
        definition = workflows()[self.store.runs[run_id]["workflow_id"]]["definition"]
        have = {r["step_id"] for r in self.store.steps.get(run_id, [])}
        self.rows(run_id, *[(s["id"], {}) for s in definition["steps"]
                            if s.get("degrade_when_skipped") and s["id"] not in have
                            and s["id"] not in skipped])
        self.store.runs[run_id].update(status=status, error=error)

    def hook(self, run_id: str) -> None:
        from services.runtime.ai import kb_run_message

        kb_run_message.post_result(run_id, store=self.store)

    # ── the chat ──────────────────────────────────────────────────────────────

    def ask(self, text: str = LINK) -> str:
        """The person's first message, through the route's own preparation."""
        from services.api import routes_kb_chat

        with self.connect() as conn:
            body = routes_kb_chat.ChatBody(message=text)
            list(routes_kb_chat._prepare_turn(conn, APPROVER, TENANT, body, "t1"))  # noqa: SLF001
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM kb_conversation WHERE tenant_id = %s AND "
                            "user_sub = %s ORDER BY created_at DESC LIMIT 1", (TENANT, USER))
                self.conversation = cur.fetchone()["id"]
        return self.conversation

    def relay(self, run_id: str, *, on_card: Callable[[int, dict], bool] | None = None) -> None:
        """Follow ``run_id`` as the Portal tab does. ``on_card(n, card)`` moves the world after
        the n-th card; returning ``False`` closes the tab there."""
        from services.api import _kb_chat_follow

        run = self.store.runs[run_id]
        prepared = {"run_id": run_id, "workflow_id": run["workflow_id"], "store": self.store,
                    "steps_total": len(workflows()[run["workflow_id"]]["definition"]["steps"]),
                    "plan": None}

        async def go():
            stream = _kb_chat_follow.follow_stream(
                prepared, principal=APPROVER, tenant_id=TENANT, turn_id="t1",
                conversation_id=self.conversation)
            seen = 0
            async for block in stream:
                name, data = block.strip().split("\n", 1)
                payload = json.loads(data.removeprefix("data: "))
                if name == "event: error":
                    raise AssertionError(f"relay failed: {payload}")
                if name == "event: card":
                    seen += 1
                    if on_card and on_card(seen, payload) is False:
                        await stream.aclose()
                        return

        asyncio.run(go())

    def transcript(self) -> tuple[str, list[dict]]:
        """``(conversation title, messages)`` as a reload shows them."""
        from services.api._kb_chat_viewer import with_viewer_state
        from services.runtime.ai import kb_answer_store

        with self.connect() as conn:
            title = kb_answer_store.get_conversation(conn, TENANT, self.conversation)["title"]
            page = kb_answer_store.list_message_page(conn, TENANT, self.conversation, limit=100)
        return title, with_viewer_state(page["messages"], APPROVER)
