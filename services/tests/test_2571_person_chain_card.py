"""#2571 — a hand that says LESS than a pending card never cancels a card whose chain a
person started (``handoff_single_card.decide`` + ``run_lineage.root_run``).

The incident, as data: the card's hand carries ``monitor='106178'`` (a person chose it in
chat), a later hand from an automatic chain carries ``monitor=''`` (nobody chose one), every
other business key equal. Before the fix that hand cancelled the card; now it yields to it.

Layers (pure ones run anywhere; ``store`` ones need PG — ``scripts/test-eks.sh``):
  * T1 ``says_less`` rows (pure) · T7 pack pin (pure) · T9 decide with a fake store (pure);
  * T2 / T3 / T4 / T4b / T5 / T8 / T10 through the real ``start_handoff`` on real
    ``runs`` / ``run_spawns`` / ``approvals`` rows; T6 ``root_run`` on real rows + a fake store.

Red when reverted (each on its own):
  * drop the ``says_less`` branch in ``decide`` → T2, T8-symmetric, T9 yield rows fail;
  * yield without the person-root check → the automatic-root rows (T3 variants, T9) fail;
  * make ``says_less`` ignore ``False`` / ``0`` as values → T1 rows fail;
  * walk before the data gate → T9 ``never walks`` fails (the store raises);
  * drop the tenant filter in ``root_run`` → T6 other-tenant / empty-tenant rows fail;
  * yield on an unresolved root → T9 ``root_unknown`` rows fail.
"""
from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest

# fixtures + helpers of the #2259 single-card tests: same lock, same approval shape
from services.tests.test_2259_handoff_single_card import (  # noqa: F401
    _card, _end, _pending, _runs)

TENANT = "fptshop"
OTHER_TENANT = "other_tenant"
PERSON, PERSON_B, OWNER = "person-a", "person-b", "sub-owner-sc"
WORKER = "wk_p71"
ITEM = "TADS-9:fields"
KEYS7 = ["monitor", "assignee", "pl", "epic", "confirmed", "monitor_only", "assign_only"]
#: the live incident, business inputs of the hand the person's chat minted ...
CARD_HAND = {"monitor": "106178", "assignee": "", "pl": "", "epic": "", "confirmed": True,
             "monitor_only": True, "assign_only": False, "chat_decided": True}
#: ... and of the hand the automatic chain sent: only ``monitor`` (and the provenance flag,
#: which is not a business key) differ.
SCAN_HAND = {**CARD_HAND, "monitor": "", "chat_decided": False}
TARGET_DEF = {"inputs": [
    {"name": "monitor", "type": "string"}, {"name": "assignee", "type": "string"},
    {"name": "pl", "type": "string"}, {"name": "epic", "type": "string"},
    {"name": "confirmed", "type": "boolean"}, {"name": "monitor_only", "type": "boolean"},
    {"name": "assign_only", "type": "boolean"}, {"name": "chat_decided", "type": "boolean"}],
    "steps": [{"id": "s1", "type": "noop"}]}
PERSON_CHAIN = "single_card_person_chain"


@pytest.fixture
def store(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
    with pg_store._conn() as conn:
        pg_store._exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub)"
                             " VALUES (%s,%s,'',%s)", (WORKER, TENANT, OWNER))
        for wf in ("wf_sc_a", "wf_sc_b", "wf_sc_c"):
            pg_store._exec(
                conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                      "created_by, definition_json) VALUES (%s,%s,%s,'published',%s,%s,%s::jsonb)",
                (wf, TENANT, wf, WORKER, OWNER, json.dumps(TARGET_DEF)))
    return pg_store


# ── helpers: roots + hands through the real code path ──────────────────────────────────────

def _person_root(store, tmp_path, who: str = PERSON, *, workflow: str = "wf_sc_a") -> str:
    """The chat shape: a run a person started, NO ``run_spawns`` row, no parent."""
    return store.create_run(workflow_id=workflow, workflow_version="",
                            inputs={"chain": TENANT, "_on_behalf_of": who},
                            workspace=str(tmp_path), initiator=who)


def _scanner_root(store, tmp_path) -> str:
    """The automatic shape: ``run_spawns`` row ``origin='ticket'``, initiator ``ticket_poll``."""
    from services.runtime.triggers.spawn import mint_spawned_run, spawn_key

    ref = f"trig#ticket{uuid.uuid4().hex[:6]}"
    return mint_spawned_run(
        store, key=spawn_key("ticket", ref, ITEM), tenant_id=TENANT, origin="ticket",
        source_ref=ref, item_key=ITEM, item_version="", workflow_id="wf_sc_a",
        inputs={"chain": TENANT, "_on_behalf_of": OWNER}, initiator="ticket_poll",
        workspace=str(tmp_path)).run_id


def _hand(store, parent: str, inputs: dict, *, target: str = "wf_sc_b",
          keys: list[str] | None = None) -> dict:
    from services.runtime.activities.handoff import start_handoff

    return start_handoff(store, {
        "parent_run_id": parent, "step_id": "s07e", "target_workflow": target,
        "inputs": dict(inputs), "item_key": ITEM, "single_card": True,
        "business_keys": KEYS7 if keys is None else keys})


def _audit_rows(store, event: str) -> list[tuple[str, dict]]:
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT run_id, payload_json::text AS j FROM audit_events "
                                     "WHERE event_type=%s ORDER BY id", (event,))
    return [(r["run_id"], json.loads(r["j"])) for r in rows or []]


def _card_row(store, approval_id: int) -> dict:
    with store._conn() as conn:
        return dict(store._fetchone(
            conn, "SELECT status, decided_by, surfaced_at FROM approvals WHERE approval_id=%s",
            (approval_id,)))


def _person_card(store, tmp_path, inputs: dict | None = None, who: str = PERSON):
    """A person's chain with a hand holding a pending card → (root, hand run id, card id)."""
    root = _person_root(store, tmp_path, who)
    hand = _hand(store, root, CARD_HAND if inputs is None else inputs)
    return root, hand["run_id"], _card(store, hand["run_id"])


# ── T1: says_less (pure) ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("old", "new", "keys", "expected"), [
    ({"m": "106178"}, {"m": ""}, ["m"], True),                    # the incident
    ({"m": "106178"}, {"m": None}, ["m"], True),                  # None is blank
    ({"m": "106178"}, {}, ["m"], True),                           # absent is blank
    ({"m": "x"}, {"m": "  "}, ["m"], True),                       # whitespace is blank
    ({"m": ["a"]}, {"m": []}, ["m"], True),                       # empty list is blank
    ({"m": {"k": 1}}, {"m": {}}, ["m"], True),                    # empty dict is blank
    ({"m": ""}, {"m": None}, ["m"], True),                        # blank on both: no difference
    ({"m": "x"}, {"m": "x"}, ["m"], True),                        # equal: D empty, vacuous
    ({"m": ["b", "a"]}, {"m": ["a", "b"]}, ["m"], True),          # order is no difference
    ({"m": ""}, {}, ["m"], True),                                 # D empty (see below)
    ({"m": "x"}, {"m": "y"}, ["m"], False),                       # a value, not less
    ({"m": ""}, {"m": "y"}, ["m"], False),                        # says MORE
    ({"m": None}, {"m": "y"}, ["m"], False),
    ({"m": True}, {"m": False}, ["m"], False),                    # False is a value
    ({"m": False}, {"m": True}, ["m"], False),
    ({"m": 1}, {"m": 0}, ["m"], False),                           # 0 is a value
    ({"m": 0}, {"m": 1}, ["m"], False),
    ({"m": ["a"]}, {"m": ["a", "b"]}, ["m"], False),
    ({"m": "x", "e": "E"}, {"m": "", "e": ""}, ["m", "e"], True),       # all differing blank
    ({"m": "x", "e": ""}, {"m": "", "e": "new"}, ["m", "e"], False),    # one says more
    ({"m": "x", "a": "A"}, {"m": "", "a": "B"}, ["m", "a"], False),     # one differs, set
    ({"m": "x", "a": "A"}, {"m": "", "a": "A"}, ["m", "a"], True),
    ({"m": "x", "z": "other"}, {"m": "", "z": "different"}, ["m"], True),  # only declared keys
    ({"c": False}, {}, ["c"], True),          # card False vs omitted on the new hand: says less
    ({"c": 0}, {"c": None}, ["c"], True),     # card 0 vs None: says less (a value vs nothing)
    ({"m": "x"}, {"m": ""}, [], False),                           # empty business_keys: off
    ({"m": "x", "chat_decided": True}, {"m": "", "chat_decided": False}, [], False),
    ({"m": "x", "chat_decided": True}, {"m": "", "chat_decided": False},
     ["m", "chat_decided"], False),                               # a listed flag: False is a value
])
def test_t1_says_less(old, new, keys, expected):
    from services.runtime.activities.handoff_single_card import says_less

    assert says_less(old, new, keys) is expected


def test_t1_same_business_stays_the_one_sameness():
    """``same_business`` keeps "a blank is a value" (pinned by #2259); ``says_less`` answers a
    different question and does not replace it — side by side on the same pair."""
    from services.runtime.activities.handoff_single_card import same_business, says_less

    assert same_business({"a": ""}, {}, ["a"]) is False     # the pinned row, unchanged
    assert says_less({"a": ""}, {}, ["a"]) is True          # D empty: vacuously says less
    assert same_business({"a": "x"}, {"a": ""}, ["a"]) is False
    assert says_less({"a": "x"}, {"a": ""}, ["a"]) is True


# ── T7: pack pin (pure; reads the pack, never edits it) ────────────────────────────────────

def test_t7_the_fields_handoff_step_has_single_card_and_the_seven_keys_only():
    pack = (Path(__file__).resolve().parents[1]
            / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
    steps = json.loads(pack.read_text("utf-8"))["workflows"][0]["definition"]["steps"]

    def find(node):
        if isinstance(node, dict):
            if node.get("id") == "s07e_fields_handoff":
                return node
            for v in node.values():
                if (hit := find(v)) is not None:
                    return hit
        elif isinstance(node, list):
            for v in node:
                if (hit := find(v)) is not None:
                    return hit
        return None

    step = find(steps)
    assert step is not None
    flat = json.dumps(step)
    assert '"single_card": true' in flat
    holder = step if "business_keys" in step else next(
        v for v in step.values() if isinstance(v, dict) and "business_keys" in v)
    assert sorted(holder["business_keys"]) == sorted(KEYS7)
    assert "chat_decided" not in holder["business_keys"]


# ── T9: decide with a fake store (pure) ────────────────────────────────────────────────────

class _FakeStore:
    def __init__(self):
        self.cards = {"run_card": [{"approval_id": 1, "step_id": "s05h", "status": "pending"}]}
        self.runs = {"run_card": {"status": "awaiting_approval"}}
        self.events: list[tuple[str, dict]] = []
        self.writes: list[str] = []      # every UPDATE the decision issued
        self.status_calls: list[tuple] = []

    def _now(self):
        return "now"

    @contextmanager
    def _conn(self):
        yield self

    def _fetchall(self, conn, sql, params):
        run_id = params[-1] if "decided_by" in sql else params[1]
        rows = [r for r in self.cards.get(run_id, []) if r["status"] == "pending"]
        if sql.lstrip().upper().startswith("UPDATE"):
            self.writes.append(sql)
        if sql.startswith("UPDATE approvals SET status='cancelled'"):
            for r in rows:
                r["status"] = "cancelled"
        return [dict(r) for r in rows]

    def list_approvals(self, status, run_id):
        return [r for r in self.cards.get(run_id, []) if r["status"] == status]

    def audit(self, **kw):
        self.events.append((kw.get("event_type"), kw.get("payload") or {}))

    def set_run_status(self, run_id, status, error=None):
        self.status_calls.append((run_id, status))
        self.runs[run_id] = {"status": status, "error": error}

    def get_run(self, run_id):
        return self.runs.get(run_id)


def _decide(store, new_inputs, *, old_inputs=None, keys=None, status="awaiting_approval"):
    from services.runtime.activities import handoff_single_card as sc

    found = {"run_id": "run_card", "spawn_key": "k_card", "status": status,
             "item_version": "2020-01-01T00:00:00+00:00"}
    return sc.decide(
        store, found=found, old_inputs=CARD_HAND if old_inputs is None else old_inputs,
        new_inputs=new_inputs, business_keys=KEYS7 if keys is None else keys, own_key="k_new",
        tenant_id=TENANT, target_id="wf_sc_b", item_key=ITEM, parent_run_id="run_new_parent",
        step_id="s07e", actor="a")


def _root_returns(monkeypatch, row, calls=None):
    from services.runtime import run_lineage

    def fake(store, conn, run_id, tenant_id):
        if calls is not None:
            calls.append((run_id, tenant_id))
        return row
    monkeypatch.setattr(run_lineage, "root_run", fake)


def _superseded_reason(store):
    (payload,) = [p for e, p in store.events if e == "run.handoff.superseded"]
    return payload["reason"]


def test_t9_the_incident_yields_without_any_write(monkeypatch):
    store, calls = _FakeStore(), []
    _root_returns(monkeypatch, {"run_id": "run_root", "initiator": PERSON,
                                "tenant_id": TENANT}, calls)
    verdict = _decide(store, SCAN_HAND)
    assert verdict.existing["reuse_reason"] == PERSON_CHAIN and verdict.superseded_run_ids == ()
    assert verdict.existing["run_id"] == "run_card"
    assert store.cards["run_card"][0]["status"] == "pending" and store.events == []
    assert store.runs["run_card"]["status"] == "awaiting_approval"
    assert store.writes == [] and store.status_calls == []      # no write to the card or run
    assert calls == [("run_card", TENANT)]
    assert verdict.existing["audit_extra"] == {"root_run_id": "run_root",
                                               "root_initiator_kind": "person"}


@pytest.mark.parametrize("status", ["failed", "cancelled", "succeeded"])
def test_t9_a_finished_found_hand_never_yields(monkeypatch, status):
    """The yield sits after the finished-hand rule: a person root does not keep a dead hand."""
    _root_returns(monkeypatch, {"run_id": "r", "initiator": PERSON, "tenant_id": TENANT})
    store = _FakeStore()
    verdict = _decide(store, SCAN_HAND, status=status)
    assert verdict.existing is None and verdict.superseded_run_ids == ()
    assert store.writes == []


@pytest.mark.parametrize("initiator", ["ticket_poll", "handoff", "scheduler", "system"])
def test_t9_an_automatic_root_supersedes_as_today(monkeypatch, initiator):
    store = _FakeStore()
    _root_returns(monkeypatch, {"run_id": "r", "initiator": initiator, "tenant_id": TENANT})
    verdict = _decide(store, SCAN_HAND)
    assert verdict.existing is None and verdict.superseded_run_ids == ("run_card",)
    assert store.cards["run_card"][0]["status"] == "cancelled"
    assert _superseded_reason(store) == "business_keys_changed"


@pytest.mark.parametrize("row", [None, {"run_id": "r", "initiator": "", "tenant_id": TENANT}])
def test_t9_an_unknown_root_or_empty_initiator_supersedes_with_root_unknown(monkeypatch, row):
    store = _FakeStore()
    _root_returns(monkeypatch, row)
    verdict = _decide(store, SCAN_HAND)
    assert verdict.existing is None and verdict.superseded_run_ids == ("run_card",)
    assert _superseded_reason(store) == "root_unknown"


def test_t9_a_non_blank_difference_never_walks(monkeypatch):
    from services.runtime import run_lineage

    def boom(*a, **k):
        raise AssertionError("root walked although the data gate failed")
    monkeypatch.setattr(run_lineage, "root_run", boom)
    store = _FakeStore()
    verdict = _decide(store, {**SCAN_HAND, "assignee": "someone"})
    assert verdict.superseded_run_ids == ("run_card",)
    assert _superseded_reason(store) == "business_keys_changed"


def test_t9_empty_business_keys_never_yield(monkeypatch):
    from services.runtime import run_lineage

    monkeypatch.setattr(run_lineage, "root_run", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("walked")))
    verdict = _decide(_FakeStore(), SCAN_HAND, keys=[])
    assert verdict.superseded_run_ids == ("run_card",)


def test_t9_d_empty_with_a_person_root_yields_and_with_an_automatic_root_supersedes(monkeypatch):
    """V3-1: blank-vs-absent is no difference for ``says_less`` but ``same_business`` says
    different; the person's card is kept, an automatic card is replaced exactly as today."""
    old, new = {**CARD_HAND, "monitor": ""}, {k: v for k, v in CARD_HAND.items()
                                              if k != "monitor"}
    _root_returns(monkeypatch, {"run_id": "r", "initiator": PERSON, "tenant_id": TENANT})
    assert _decide(_FakeStore(), new, old_inputs=old).existing["reuse_reason"] == PERSON_CHAIN
    store = _FakeStore()
    _root_returns(monkeypatch, {"run_id": "r", "initiator": "ticket_poll", "tenant_id": TENANT})
    assert _decide(store, new, old_inputs=old).superseded_run_ids == ("run_card",)


# ── T6 pure: root_run on a fake store (shapes a real DB cannot hold) ───────────────────────

class _Chain:
    def __init__(self, rows):
        self.rows = rows

    def _fetchone(self, conn, sql, params):
        row = self.rows.get(params[0])
        if row is None:
            return None
        if len(params) > 1 and str(row.get("tenant_id") or "") != params[1]:
            return None
        return dict(row)


def _row(run_id, parent=None, initiator=PERSON, tenant=TENANT):
    return {"run_id": run_id, "parent_run_id": parent, "initiator": initiator,
            "tenant_id": tenant}


def test_t6_root_run_fake_store_shapes():
    from services.runtime.activities.handoff import MAX_DEPTH
    from services.runtime.run_lineage import root_run

    ok = _Chain({"c": _row("c", "b", "handoff"), "b": _row("b", "a", "handoff"), "a": _row("a")})
    assert root_run(ok, None, "c", TENANT)["run_id"] == "a"
    assert root_run(_Chain({"a": _row("a")}), None, "a", TENANT)["initiator"] == PERSON
    missing_parent = _Chain({"c": _row("c", "gone", "handoff")})
    assert root_run(missing_parent, None, "c", TENANT) is None
    cycle = _Chain({"a": _row("a", "b"), "b": _row("b", "a")})
    assert root_run(cycle, None, "a", TENANT) is None
    deep = {f"r{i}": _row(f"r{i}", f"r{i + 1}") for i in range(MAX_DEPTH + 5)}
    deep[f"r{MAX_DEPTH + 5}"] = _row(f"r{MAX_DEPTH + 5}")
    assert root_run(_Chain(deep), None, "r0", TENANT) is None
    assert root_run(ok, None, "c", "") is None and root_run(ok, None, "", TENANT) is None
    other = _Chain({"c": _row("c", "a", "handoff"), "a": _row("a", tenant=OTHER_TENANT)})
    assert root_run(other, None, "c", TENANT) is None
    legacy = _Chain({"c": _row("c", "a", "handoff"), "a": _row("a", tenant="")})
    assert root_run(legacy, None, "c", TENANT) is None


# ── PG tests: real rows, real start_handoff ────────────────────────────────────────────────

def test_t2_the_incident_the_scanner_hand_yields_to_the_persons_card(store, tmp_path):
    chat_root = _person_root(store, tmp_path)
    first = _hand(store, chat_root, CARD_HAND)
    card = _card(store, first["run_id"])
    before = _card_row(store, card)
    scan_root = _scanner_root(store, tmp_path)

    out = _hand(store, scan_root, SCAN_HAND)

    assert out["reused"] is True and out["reuse_reason"] == PERSON_CHAIN
    assert out["run_id"] == first["run_id"] and out["child_status"] == "awaiting_approval"
    assert store.get_run(first["run_id"])["status"] == "awaiting_approval"
    after = _card_row(store, card)
    assert after["status"] == "pending" and after["decided_by"] is None
    assert after["surfaced_at"] == before["surfaced_at"]
    assert _runs(store) == 1 and _pending(store) == [first["run_id"]]
    assert _audit_rows(store, "run.handoff.superseded") == []
    assert _audit_rows(store, "approval.cancelled") == []
    reused = _audit_rows(store, "run.handoff.reused")
    assert [(r, p["reuse_reason"]) for r, p in reused] == [(scan_root, PERSON_CHAIN)]
    assert reused[0][1]["root_run_id"] == chat_root
    assert reused[0][1]["root_initiator_kind"] == "person"


def test_t3_reverse_order_a_person_hand_with_a_monitor_supersedes_the_scanner_card(
        store, tmp_path):
    scan_root = _scanner_root(store, tmp_path)
    first = _hand(store, scan_root, SCAN_HAND)
    card = _card(store, first["run_id"])
    out = _hand(store, _person_root(store, tmp_path), CARD_HAND)
    assert out["reused"] is False and out["superseded_run_ids"] == [first["run_id"]]
    assert _card_row(store, card)["status"] == "cancelled"


def test_t3_a_blank_hand_over_an_automatic_card_supersedes_as_today(store, tmp_path):
    first = _hand(store, _scanner_root(store, tmp_path), CARD_HAND)
    card = _card(store, first["run_id"])
    out = _hand(store, _scanner_root(store, tmp_path), SCAN_HAND)
    assert out["reused"] is False and out["superseded_run_ids"] == [first["run_id"]]
    assert _card_row(store, card)["status"] == "cancelled"
    ((_, payload),) = _audit_rows(store, "run.handoff.superseded")
    assert payload["reason"] == "business_keys_changed"


def test_t4_an_expired_person_card_lets_the_next_hand_mint(store, tmp_path):
    from services.runtime.approval_expiry import expire_overdue

    _, run_id, card = _person_card(store, tmp_path)
    with store._conn() as conn:
        store._exec(conn, "UPDATE approvals SET expires_at = NOW() - interval '1 hour' "
                          "WHERE approval_id=%s", (card,))
    assert expire_overdue(store) == [run_id]
    out = _hand(store, _scanner_root(store, tmp_path), SCAN_HAND)
    assert out["reused"] is False and out["run_id"] != run_id


@pytest.mark.parametrize("how", ["cancelled", "failed", "succeeded"])
def test_t4b_a_finished_found_hand_never_yields(store, tmp_path, how):
    _, run_id, _card_id = _person_card(store, tmp_path)
    if how == "succeeded":
        _end(store, run_id)
    else:
        store.set_run_status(run_id, how)
    out = _hand(store, _scanner_root(store, tmp_path), SCAN_HAND)
    assert out["reused"] is False and out["run_id"] != run_id
    assert PERSON_CHAIN not in json.dumps(_audit_rows(store, "run.handoff.reused"))


def test_t5_person_vs_person_and_same_monitor(store, tmp_path):
    root_a, run_a, card_a = _person_card(store, tmp_path)
    again = _hand(store, _person_root(store, tmp_path, PERSON_B), CARD_HAND)
    assert again["run_id"] == run_a and again["reuse_reason"] == "single_card_bumped"
    other = _hand(store, _person_root(store, tmp_path, PERSON_B),
                  {**CARD_HAND, "monitor": "999"})
    assert other["reused"] is False and other["superseded_run_ids"] == [run_a]
    assert _card_row(store, card_a)["status"] == "cancelled"


def test_t8_a_non_blank_difference_beside_a_blank_monitor_supersedes(store, tmp_path):
    _, run_id, card = _person_card(store, tmp_path)
    out = _hand(store, _scanner_root(store, tmp_path),
                {**SCAN_HAND, "assignee": "someone"})
    assert out["reused"] is False and out["superseded_run_ids"] == [run_id]
    assert _card_row(store, card)["status"] == "cancelled"


def test_t8_symmetric_a_set_epic_on_the_card_and_blank_on_the_scanner_yields(store, tmp_path):
    _, run_id, card = _person_card(store, tmp_path, {**CARD_HAND, "epic": "EP-1"})
    out = _hand(store, _scanner_root(store, tmp_path), {**SCAN_HAND, "epic": ""})
    assert out["reuse_reason"] == PERSON_CHAIN and out["run_id"] == run_id
    assert _card_row(store, card)["status"] == "pending"


def test_t10_a_blank_on_the_card_and_a_value_on_the_new_hand_supersedes(store, tmp_path):
    _, run_id, card = _person_card(store, tmp_path, SCAN_HAND)
    out = _hand(store, _scanner_root(store, tmp_path), CARD_HAND)
    assert out["reused"] is False and out["superseded_run_ids"] == [run_id]


def test_t6_root_run_on_real_rows(store, tmp_path):
    from services.runtime.run_lineage import root_run

    person = _person_root(store, tmp_path)
    mid = _hand(store, person, CARD_HAND)["run_id"]
    third = store.create_run(workflow_id="wf_sc_c", workflow_version="",
                             inputs={"chain": TENANT, "_on_behalf_of": PERSON},
                             workspace=str(tmp_path), initiator="handoff")
    scan = _scanner_root(store, tmp_path)
    blank = _person_root(store, tmp_path, "")
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET parent_run_id=%s WHERE run_id=%s", (mid, third))
        legacy = store.create_run(workflow_id="wf_sc_a", workflow_version="", inputs={},
                                  workspace=str(tmp_path), initiator=PERSON)
        store._exec(conn, "UPDATE runs SET parent_run_id=%s WHERE run_id=%s", (legacy, third))
        cyc_a = store.create_run(workflow_id="wf_sc_a", workflow_version="",
                                 inputs={"chain": TENANT}, workspace=str(tmp_path),
                                 initiator=PERSON)
        cyc_b = store.create_run(workflow_id="wf_sc_a", workflow_version="",
                                 inputs={"chain": TENANT}, workspace=str(tmp_path),
                                 initiator=PERSON)
        store._exec(conn, "UPDATE runs SET parent_run_id=%s WHERE run_id=%s", (cyc_b, cyc_a))
        store._exec(conn, "UPDATE runs SET parent_run_id=%s WHERE run_id=%s", (cyc_a, cyc_b))
        # legacy (empty tenant) ancestor → unknown
        assert root_run(store, conn, third, TENANT) is None
        store._exec(conn, "UPDATE runs SET parent_run_id=%s WHERE run_id=%s", (mid, third))
        assert root_run(store, conn, third, TENANT)["run_id"] == person   # 2 levels
        assert root_run(store, conn, person, TENANT)["initiator"] == PERSON
        assert root_run(store, conn, scan, TENANT)["initiator"] == "ticket_poll"
        assert root_run(store, conn, blank, TENANT)["initiator"] == ""
        assert root_run(store, conn, cyc_a, TENANT) is None            # cycle
        assert root_run(store, conn, third, OTHER_TENANT) is None      # other tenant
        assert root_run(store, conn, "run_missing", TENANT) is None
