"""The person a per-item write acts as has no usable PAT ⇒ the approval stays «Chờ duyệt»
(#2156, spec ams-w1-02-aegis D-6, R-11…R-14).

Live symptom: a W1-02 card was approved while the ticket's Monitor had no PAT with the
unattended-write consent; the run then parked on ``awaiting_login`` AFTER the decision — the
card said «Đã duyệt», the ticket was never written and nobody on the approvals page knew.

#2259 (spec ams-w1-02-single-card R-7 / D-3, review P1-1 / P1-4 / P2-4): at decision time the
gate checks the CURRENT acting person by the approval step's ``actor_source`` (DATA — this
test uses made-up tool/field names on purpose: the module knows none): an amendment of
``input`` ⇒ that username; else the ticket re-read now; the ticket naming nobody ⇒ the run's
handed-over input; then the username is resolved to the directory identity BEFORE the PAT
check. Anything undetermined ⇒ the STORED ``actor_ref`` (the #2156 gate, also for systems with
no ``actor_source`` at all). «Từ chối» is gated only when a step of ``on_reject_steps`` writes
through an ``item_actor_pat`` server.

Real PostgreSQL clone + real DDL + the in-memory vault double, through the real routes. The
only stubs: the Temporal signal delivery (recorded), the hub read ``mcp_options.call_read``
(the catalog SQL above it is real), the run's definition, and the directory lookup.

Red when reverted:
  * ``with_actor_readiness`` dropped from ``list_approvals``      → test_*_list_*
  * ``refuse_if_actor_not_ready`` dropped from ``decide``         → test_approve_*_is_409_*
  * reject gated only by ``on_reject_steps`` item writes (P2-4)   → test_reject_*
  * current person replaced by the stored ``actor_ref``           → test_current_*
  * the amended username not resolved (raw into subject_of)       → test_amended_*
  * ticket naming nobody not falling back to the run input        → test_ticket_names_nobody_*
  * undetermined person not falling back to ``actor_ref`` (#2156) → test_fallback_*
  * consent filter (TD-2089) in ``actor_can_comment``             → test_personal_consent_*
  * no ``actor_ref`` on the card row ⇒ nothing checked (AD-W2-15)  → test_card_without_*
  * DirectoryUnavailableError skipped (AD-W2-13)                  → test_directory_down_*
  * HOME PAT read in ``actor_can_comment`` (OQ-9)                 → test_home_pat_*
  * the gate in ``decide_refusal``                                → test_decide_refusal_*
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import Principal, make_dev_token
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.mcp_person_pat import AUTO_COMMENT_CONSENT_VERSION

from ._mcp_credentials_support import SERVER, TENANT, future, mcp_step, seed, vault  # noqa: F401

MONITOR = "giamsat.mau"  # AgentOS usernames
OTHER = "giamsat.moi"
MONITOR_EMAIL = "giamsat.mau@example.com"  # the directory identities they resolve from
OTHER_EMAIL = "giamsat.moi@example.com"
PAT = "pat-monitor-MMMM1111MMMM2222"  # synthetic, test-only
APPROVER = "finance.approver"
READ_TOOL, RESOLVE_TOOL = "get_item", "get_person"
#: The approval step's actor source — generic names (no ticket system is assumed).
SOURCE = {"input": "owner", "item_input": "item_ref", "read_tool": READ_TOOL,
          "read_arg": "ref", "read_field": "owner_login", "resolve_tool": RESOLVE_TOOL,
          "resolve_arg": "login", "resolve_field": "mail"}
#: System usernames (an employee code is one) → directory identity.
LOGINS = {"u-mau": MONITOR_EMAIL, "u-moi": OTHER_EMAIL, "66096": OTHER_EMAIL}


#: The reject-side definitions whose rejection writes nothing as the acting person (P2-4).
NO_REJECT_WRITE = pytest.mark.parametrize(
    "reject", [None, "notify"], ids=["no-reject-steps", "reject-writes-nothing"])


def _bearer(username: str = APPROVER) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _definition(*, source: object = SOURCE, reject: str | None = "write") -> dict:
    """The run's definition: the approval (``actor_source`` + ``on_reject_steps``) and a reject
    step that writes on SERVER (``write``) or does nothing on any server (``notify``)."""
    approval: dict = {"id": "s05_approval", "type": "approval"}
    if source is not None:
        approval["actor_source"] = source
    steps = [approval]
    if reject is not None:
        approval["on_reject_steps"] = ["s05r_note"]
        steps.append({**mcp_step("s05r_note", "comment", "tracker-comment"),
                      "depends_on": ["s05_approval"]} if reject == "write"
                     else {"id": "s05r_note", "type": "activity", "activity": "notify",
                           "depends_on": ["s05_approval"]})
    return {"steps": steps}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def directory(monkeypatch) -> None:
    from services.runtime import directory_subject as ds

    users = {MONITOR_EMAIL: MONITOR, OTHER_EMAIL: OTHER}
    monkeypatch.setattr(ds, "find_enabled_user_by_email",
                        lambda email: {"username": users[email]} if email in users else None)


@pytest.fixture
def tools(store, pg_conn) -> None:
    """The read + resolve tools on the write row's server (catalog rows, real SQL)."""
    with pg_conn.cursor() as cur:
        for i, tool in enumerate((READ_TOOL, RESOLVE_TOOL)):
            cur.execute(
                "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                " input_schema, output_schema, effects, delegation_level, idempotency) "
                "VALUES (%s, %s, %s, %s, '{}'::jsonb, '{}'::jsonb, 'read', 'L0', 'none')",
                (f"mcpt_src{i}", TENANT, SERVER, tool))
    pg_conn.commit()


@pytest.fixture
def system(monkeypatch, tools, directory) -> dict:
    """The system's answers: ``now`` = the login the item names NOW (``""`` = nobody);
    ``logins`` = what the resolve tool knows; ``down`` = every call refused; ``calls`` =
    ``(server, tool, arguments, token, sub)`` asked; ``definition`` = the run's definition."""
    from services.runtime.tools import mcp_options as mo
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.workflow_versions import runtime_load

    state: dict = {"now": "u-mau", "logins": dict(LOGINS), "down": False, "calls": [],
                   "definition": _definition()}

    async def _call_read(conn, *, tenant_id, server, tool, arguments, principal_token,
                         principal_sub=None, worker_id=None, usage=None, **_kw):
        assert tenant_id == TENANT
        state["calls"].append((server, tool, dict(arguments), principal_token, principal_sub))
        if state["down"]:
            raise McpCallError("hệ thống không trả lời", reason="http")
        if tool == READ_TOOL:
            return SimpleNamespace(output={"owner_login": state["now"]})
        return SimpleNamespace(output={"mail": state["logins"].get(arguments["login"], "")})

    monkeypatch.setattr(mo, "call_read", _call_read)
    monkeypatch.setattr(runtime_load, "definition_for_activity",
                        lambda *a, **k: (state["definition"], "test"))
    return state


@pytest.fixture
def signals(monkeypatch) -> list[dict]:
    sent: list[dict] = []

    async def _deliver(approval_id, appr, status, *args, **kwargs):
        sent.append({"approval_id": approval_id, "status": status})
        return {"approval_id": approval_id, "status": status, "terminal": True}

    monkeypatch.setattr(app_module, "_deliver_approval_signal", _deliver)
    return sent


@pytest.fixture
def store(monkeypatch, pg_store, pg_conn):
    from services.api import routes_runs

    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
    monkeypatch.setattr(app_module, "_store", pg_store)
    monkeypatch.setattr(routes_runs, "_get_store", lambda: pg_store)
    seed(pg_conn, strategy="item_actor_pat")  # the per-item write's server, tenant fptshop
    return pg_store


def _row(actor_ref: str | None = MONITOR, *, actor: str = "item") -> dict:
    row = {"step_id": "s06b[0]", "server": SERVER, "tool": "search", "conditional": False,
           "arguments": {"issue_key": "TADS-1", "body": "Đã gắn Monitor."}, "actor": actor,
           "actor_name": actor_ref or "", "ticket": "TADS-1", "ticket_url": ""}
    if actor_ref is not None:
        row["actor_ref"] = actor_ref
    return row


def _card(store, rows: list[dict] | None = None, *, owner: str = "u-mau") -> tuple[str, str]:
    """A pending card whose STORED acting person is MONITOR; ``owner`` = the run's
    handed-over login (``actor_source.input``)."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", ("wf_actor_ready", "n", "published"))
    run_id = store.create_run("wf_actor_ready", "1",
                              {"chain": TENANT, "owner": owner, "item_ref": "TADS-1"},
                              workspace="/tmp/ws", initiator="finance.lead")
    store.set_run_status(run_id, "awaiting_approval")
    payload = {"title": "Gắn Monitor TADS-1",
               "planned_actions": [_row()] if rows is None else rows}
    return run_id, store.create_approval(run_id, "s05_approval", APPROVER, payload)


def _register(conn, vault, consent: str = AUTO_COMMENT_CONSENT_VERSION,
              person: str = MONITOR) -> None:
    mc.register_credential(conn, vault, tenant_id=TENANT, owner_sub=person, server_key=SERVER,
                           secret=PAT if person == MONITOR else f"{PAT}-{person}",
                           expires_at=future(), consent_text_version=consent,
                           actor=person)
    conn.commit()


def _listed(client, approval_id: str) -> dict:
    r = client.get("/approvals?status=pending", headers=_bearer())
    assert r.status_code == 200, r.text
    return next(a for a in r.json() if a["approval_id"] == approval_id)


def _gap(actor: str) -> list[dict]:
    return [{"actor": actor, "system": SERVER, "system_label": "Tracker"}]


MISSING = _gap(MONITOR)  # the STORED ref, as the list (and the fallback) names it


def _decide(client, appr: str, status: str, **extra):
    body = {"status": status, **extra}
    if status == "rejected":
        body.setdefault("reason_note", "Monitor sai người, từ chối.")
    return client.post(f"/approvals/{appr}/decide", json=body, headers=_bearer())


def _gate(store, appr, **kw):
    from services.api._approval_actor_ready import refuse_if_actor_not_ready

    return asyncio.run(refuse_if_actor_not_ready(store, store.get_approval(appr), appr, **kw))


def _missing_of(store, appr, **kw) -> list[dict] | None:
    from services.api.errors import AppException

    try:
        _gate(store, appr, **kw)
    except AppException as exc:
        return exc.extensions["missing"]
    return None


# ── LIST: the stored ref, plus the server's reject rule ───────────────────────────────

def test_monitor_without_pat_shows_on_the_list_as_not_ready(client, store, system):
    _, appr = _card(store)
    assert _listed(client, appr)["actor_readiness"] == {
        "ready": False, "missing": MISSING, "reject_blocked": True}
    assert system["calls"] == []  # the list never reads the ticket system


@NO_REJECT_WRITE
def test_reject_not_blocked_on_the_list_when_the_reject_steps_write_nothing_as_them(
        client, store, system, reject):
    system["definition"] = _definition(reject=reject)
    _, appr = _card(store)
    assert _listed(client, appr)["actor_readiness"] == {
        "ready": False, "missing": MISSING, "reject_blocked": False}


def test_personal_consent_pat_is_not_ready(client, store, pg_conn, vault, system):
    _register(pg_conn, vault, consent=mc.PERSONAL_PAT_CONSENT_VERSION)  # TD-2089
    _, appr = _card(store)
    assert _listed(client, appr)["actor_readiness"]["ready"] is False


# ── DECISION: the current acting person ──────────────────────────────────────────────

def test_approve_while_not_ready_is_409_and_writes_nothing(client, store, signals, system):
    run_id, appr = _card(store)
    r = _decide(client, appr, "approved")
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["code"] == "APPROVAL_ACTOR_NOT_READY"
    assert body["type"].endswith("/approval-actor-not-ready")
    assert body["reason"] == "actor_not_ready" and body["missing"] == _gap(MONITOR_EMAIL)
    assert MONITOR_EMAIL in body["detail"] and "duyệt" in body["detail"]
    assert [(c[1], c[2]) for c in system["calls"]] == [
        (READ_TOOL, {"ref": "TADS-1"}), (RESOLVE_TOOL, {"login": "u-mau"})]
    row = store.get_approval(appr)
    assert row["status"] == "pending" and not row["decided_by"] and row["signatures"] == []
    assert store.get_run(run_id)["status"] == "awaiting_approval"
    assert signals == []  # no signal ⇒ no comment / field update / transition


def test_reject_while_not_ready_is_409_when_a_reject_step_writes_as_them(
        client, store, signals, system):
    run_id, appr = _card(store)
    r = _decide(client, appr, "rejected")
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["code"] == "APPROVAL_ACTOR_NOT_READY" and body["missing"] == _gap(MONITOR_EMAIL)
    assert "từ chối" in body["detail"]  # the sentence names what was refused
    assert store.get_approval(appr)["status"] == "pending"
    assert store.get_run(run_id)["status"] == "awaiting_approval"
    assert signals == []


@NO_REJECT_WRITE
def test_reject_goes_through_when_no_reject_step_writes_as_them(
        client, store, signals, system, reject):
    """P2-4: a card whose rejection writes nothing as the Monitor can always be rejected."""
    system["definition"] = _definition(reject=reject)
    _, appr = _card(store)
    assert _decide(client, appr, "approved").status_code == 409  # approve still gated
    r = _decide(client, appr, "rejected")
    assert r.status_code == 200, r.text
    assert [s["status"] for s in signals] == ["rejected"]


@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_registering_the_pat_clears_the_card_and_the_decision_goes_through(
        client, store, pg_conn, vault, signals, system, status):
    _, appr = _card(store)
    assert _listed(client, appr)["actor_readiness"]["ready"] is False
    _register(pg_conn, vault)
    assert _listed(client, appr)["actor_readiness"] == {
        "ready": True, "missing": [], "reject_blocked": False}
    r = _decide(client, appr, status)
    assert r.status_code == 200, r.text
    assert store.get_approval(appr)["status"] == status
    assert [s["status"] for s in signals] == [status]


@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_current_monitor_not_the_stored_one_is_checked(
        client, store, pg_conn, vault, signals, system, status):
    """TADS-67138: the card was made for MONITOR; the item names OTHER now."""
    _register(pg_conn, vault)  # the STORED Monitor is ready, the CURRENT one is not
    system["now"] = "u-moi"
    _, appr = _card(store)
    assert _listed(client, appr)["actor_readiness"]["ready"] is True  # the list: stored ref
    r = _decide(client, appr, status)
    assert r.status_code == 409, r.text
    assert r.json()["missing"] == _gap(OTHER_EMAIL)
    assert signals == []
    _register(pg_conn, vault, person=OTHER)  # …and once the current one registers
    assert _decide(client, appr, status).status_code == 200


def test_current_monitor_is_ready_though_the_stored_one_is_not(
        client, store, pg_conn, vault, signals, system):
    _register(pg_conn, vault, person=OTHER)
    system["now"] = "u-moi"
    _, appr = _card(store)
    assert _listed(client, appr)["actor_readiness"]["ready"] is False  # stored ref: not ready
    assert _decide(client, appr, "approved").status_code == 200


def test_ticket_is_read_through_the_shared_read_door_as_the_approver(store, system):
    _, appr = _card(store)
    assert _missing_of(store, appr, token="approver-bearer", sub=APPROVER) == _gap(MONITOR_EMAIL)
    assert system["calls"] == [
        (SERVER, READ_TOOL, {"ref": "TADS-1"}, "approver-bearer", APPROVER),
        (SERVER, RESOLVE_TOOL, {"login": "u-mau"}, "approver-bearer", APPROVER)]


def test_amended_username_is_resolved_before_the_pat_check(store, pg_conn, vault, system):
    """Rule 1 + 3: the approver picked an employee-code login; the gate checks the PERSON it
    resolves to (never ``66096`` as an AgentOS username) and does not read the ticket."""
    _, appr = _card(store)
    assert _missing_of(store, appr, amendments={"owner": "66096"}) == _gap(OTHER_EMAIL)
    assert [(c[1], c[2]) for c in system["calls"]] == [(RESOLVE_TOOL, {"login": "66096"})]
    _register(pg_conn, vault, person=OTHER)
    assert _missing_of(store, appr, amendments={"owner": "66096"}) is None


def test_an_earlier_amendment_of_the_card_is_the_one_checked(store, pg_conn, vault, system):
    from services.runtime import approval_amendments as aa

    run_id, appr = _card(store)
    aa.record(store, approval=store.get_approval(appr), run=store.get_run(run_id),
              changes={"owner": ("u-mau", "u-moi")}, actor=APPROVER)
    assert _missing_of(store, appr) == _gap(OTHER_EMAIL)  # a PATCH without the owner
    _register(pg_conn, vault, person=OTHER)
    assert _missing_of(store, appr) is None
    assert READ_TOOL not in {c[1] for c in system["calls"]}


def test_ticket_names_nobody_falls_back_to_the_handed_over_input(store, system):
    """Rule 2: the item names nobody now ⇒ the run's handed-over login (here OTHER's)."""
    system["now"] = ""
    _, appr = _card(store, owner="u-moi")
    assert _missing_of(store, appr) == _gap(OTHER_EMAIL)
    assert system["calls"][-1][1:3] == (RESOLVE_TOOL, {"login": "u-moi"})


# ── rule 4: undetermined ⇒ the STORED actor_ref (#2156 regression) ───────────────────

@pytest.mark.parametrize("source", [None, {"input": "owner"}, "owner"],
                         ids=["no-actor-source", "incomplete", "not-an-object"])
@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_fallback_without_actor_source_checks_the_stored_ref(
        client, store, pg_conn, vault, signals, system, source, status):
    """A system with no ``actor_source`` (any non-Jira tracker) keeps the #2156 gate."""
    system["definition"] = _definition(source=source)
    _, appr = _card(store)
    r = _decide(client, appr, status)
    assert r.status_code == 409, r.text
    assert r.json()["missing"] == MISSING
    assert system["calls"] == []  # nothing to read with
    _register(pg_conn, vault)
    assert _decide(client, appr, status).status_code == 200


def test_fallback_when_the_system_is_down(store, pg_conn, vault, system):
    system["down"] = True
    _, appr = _card(store)
    assert _missing_of(store, appr) == MISSING
    assert _missing_of(store, appr, status="rejected") == MISSING
    _register(pg_conn, vault)
    assert _missing_of(store, appr) is None


def test_fallback_when_the_login_resolves_to_nobody(store, system):
    system["logins"] = {}
    _, appr = _card(store)
    assert _missing_of(store, appr) == MISSING
    assert _missing_of(store, appr, amendments={"owner": "u-moi"}) == MISSING


def test_fallback_when_no_server_lists_the_tool(store, pg_conn, system):
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM mcp_server_tools WHERE tool_name IN (%s, %s)",
                    (READ_TOOL, RESOLVE_TOOL))
    pg_conn.commit()
    _, appr = _card(store)
    assert _missing_of(store, appr) == MISSING
    assert system["calls"] == []


# ── nothing to check ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("rows", [
    [_row(None)],                    # a card created before #2156: no actor_ref (AD-W2-15)
    [_row("")],                      # no Monitor named: the for_each fallback's business
    [_row(MONITOR, actor="owner")],  # not a per-item write
    [],
], ids=["legacy-row", "blank-actor", "owner-row", "no-rows"])
@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_card_without_a_pat_attributed_row_is_not_checked(
        client, store, signals, system, rows, status):
    _, appr = _card(store, rows)
    assert "actor_readiness" not in _listed(client, appr)
    r = _decide(client, appr, status)
    assert r.status_code == 200, r.text
    assert system["calls"] == []  # nothing PAT-attributed ⇒ no read


def test_other_statuses_are_not_gated(store, system):
    _, appr = _card(store)
    _gate(store, appr, status="cancelled")
    assert system["calls"] == []


def test_two_rows_of_one_person_and_system_name_them_once(client, store, system):
    _, appr = _card(store, [_row(), {**_row(), "step_id": "s07c[0]", "tool": "transition"}])
    assert _listed(client, appr)["actor_readiness"]["missing"] == MISSING
    assert _missing_of(store, appr) == _gap(MONITOR_EMAIL)
    assert [c[1] for c in system["calls"]] == [READ_TOOL, RESOLVE_TOOL]  # one read per item


def test_directory_down_is_not_missing(store, monkeypatch):
    from services.api._approval_actor_ready import actor_gaps
    from services.runtime import directory_subject as ds
    from services.runtime.keycloak_client import DirectoryUnavailableError

    def _down(_email):
        raise DirectoryUnavailableError("keycloak directory not reachable")

    monkeypatch.setattr(ds, "find_enabled_user_by_email", _down)
    _, appr = _card(store, [_row("GiamSat@example.com")])
    assert actor_gaps(store, store.get_approval(appr)) == []  # AD-W2-13: never blocks


def test_decide_refusal_names_the_missing_pat(store):
    from services.api.routes_approvals import decide_refusal

    _, appr = _card(store)
    approver = Principal(username=APPROVER, email="", name="", roles=[APPROVER], groups=[],
                         tenant_id=TENANT)
    assert "PAT" in (decide_refusal(store, appr, approver) or "")


# ── OQ-9: a HOME-tenant PAT under a live grant is what the call would use ────────────

def test_home_pat_under_a_grant_counts_as_ready(monkeypatch):
    from services.runtime.tools import mcp_person_pat as mpp
    from services.runtime.workers import cross_tenant_staff as xts

    asked: list[str] = []

    def _cred(conn, *, tenant_id, person, server_key, system, consent_text_version=None):
        asked.append(tenant_id)
        assert consent_text_version == AUTO_COMMENT_CONSENT_VERSION
        return {"id": "cred_home"} if tenant_id == "long_chau" else None

    monkeypatch.setattr(mpp, "person_credential", _cred)
    monkeypatch.setattr(mpp, "system_of", lambda conn, **kw: SERVER)
    state = {"access": xts.Access("active", SimpleNamespace(tenant_id="long_chau"))}
    monkeypatch.setattr(xts, "access", lambda conn, **kw: state["access"])

    def ready() -> bool:
        return mpp.actor_can_comment(None, tenant_id=TENANT, person=MONITOR, server_key=SERVER)

    assert ready() is True and asked == [TENANT, "long_chau"]  # run tenant first (AD-1)
    state["access"] = xts.Access("none")
    assert ready() is False
    state["access"] = xts.Access("revoked", SimpleNamespace(tenant_id="long_chau"))
    assert ready() is False  # the call would refuse finally — not ready, nothing raised
