"""approval-picker-dropdown R-7 / R-8 / R-11: names for the codes on ``GET /approvals`` rows.

Red when reverted:
  * ``attach_labels`` not called / not writing ``labels``        → test_names_attached_*
  * a name guessed without an exact value match                  → test_no_exact_match_*
  * label == value attached                                      → test_label_equal_to_value_*
  * lookup errors / timeouts escaping (any exception type)       → test_source_error_*, test_any_exception_*, test_timeout_*
  * no overall deadline / failures not cached                    → test_overall_deadline_*, test_failure_is_cached_*
  * cache shared across approvers                                → test_cache_is_per_approver
  * the 50-lookup cap, the cache                                 → test_more_than_*, test_cache_*
  * a per-input branch                                           → test_two_inputs_*
  * the permission gate in the route                             → test_route_*
"""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from services.api import _approval_labels as al
from services.api import _approval_options as ao
from services.runtime.tools.mcp_client_hub import McpCallError


def _count(outcome: str) -> float:
    return al.LABEL_LOOKUP_TOTAL.labels(outcome)._value.get()  # noqa: SLF001


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    al._CACHE.clear()  # noqa: SLF001
    clock = _Clock()
    monkeypatch.setattr(al, "_clock", clock)
    return clock


def _row(*inputs: dict, run_id: str = "r1", status: str = "pending") -> dict:
    return {"approval_id": f"ap-{run_id}", "run_id": run_id, "step_id": "s1",
            "tenant_id": "t1", "status": status, "editable_inputs": list(inputs)}


def _input(name: str = "group", value: str = "", suggested=None, multiple: bool = False,
           has_options: bool = True) -> dict:
    out = {"name": name, "value": value, "has_options": has_options}
    if suggested is not None:
        out["suggested"] = suggested
    if multiple:
        out["multiple"] = True
    return out


def _fake_choices(monkeypatch, table: dict, calls: list | None = None):
    """``table[(input name, query)]`` = answer dict, or an exception to raise."""
    async def fake(store, appr, name, *, query, token, sub, limit=20, edits=""):
        if calls is not None:
            calls.append((name, query))
        answer = table.get((name, query), {"items": [], "has_more": False, "reason": None})
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(ao, "choices", fake)


def _items(*triples) -> dict:
    return {"items": [{"value": v, "label": lb, "hint": None, **(
        {"suggested": s} if s is not None else {})} for v, lb, s in triples],
        "has_more": False, "reason": None}


def _run(rows: list[dict], sub: str = "alice") -> list[dict]:
    return asyncio.run(al.attach_labels(None, rows, token="tok", sub=sub))


def test_names_attached_for_prefilled_and_suggested_values(monkeypatch) -> None:
    _fake_choices(monkeypatch, {
        ("group", ""): _items(("g1", "Group One", True), ("g2", "Group Two", True),
                              ("g9", "Nine", False)),
        ("group", "p1"): _items(("p1", "Project One", None), ("p10", "Other", None)),
    })
    row = _row(_input(value="p1", suggested=["g1", "g2"]))
    out = _run([row])
    labels = out[0]["editable_inputs"][0]["labels"]
    assert labels == {"p1": "Project One", "g1": "Group One", "g2": "Group Two"}


def test_multiple_prefilled_one_per_line(monkeypatch) -> None:
    _fake_choices(monkeypatch, {
        ("g", "a"): _items(("a", "Alpha", None)), ("g", "b"): _items(("b", "Beta", None))})
    out = _run([_row(_input(name="g", value="a\nb\na", multiple=True))])
    assert out[0]["editable_inputs"][0]["labels"] == {"a": "Alpha", "b": "Beta"}


def test_source_error_gives_no_labels_and_does_not_raise(monkeypatch) -> None:
    before = _count("error")
    _fake_choices(monkeypatch, {("group", "p1"): McpCallError("boom")})
    out = _run([_row(_input(value="p1"))])
    assert "labels" not in out[0]["editable_inputs"][0]
    assert _count("error") == before + 1


def test_source_reason_without_items_gives_no_labels(monkeypatch) -> None:
    _fake_choices(monkeypatch, {("group", "p1"): {"items": [], "has_more": False,
                                                  "reason": "Không tải được danh sách"}})
    out = _run([_row(_input(value="p1"))])
    assert "labels" not in out[0]["editable_inputs"][0]


def test_no_exact_match_is_not_attached(monkeypatch) -> None:
    # the source answered with a different value (prefix / fuzzy hit): never guess a name
    _fake_choices(monkeypatch, {("group", "p1"): _items(("p10", "Ten", None))})
    out = _run([_row(_input(value="p1"))])
    assert "labels" not in out[0]["editable_inputs"][0]


def test_label_equal_to_value_is_not_attached(monkeypatch) -> None:
    _fake_choices(monkeypatch, {("group", "p1"): _items(("p1", "p1", None))})
    out = _run([_row(_input(value="p1"))])
    assert "labels" not in out[0]["editable_inputs"][0]


def test_unsuggested_item_of_the_empty_query_is_not_a_suggestion_label(monkeypatch) -> None:
    _fake_choices(monkeypatch, {("group", ""): _items(("g1", "Group One", False))})
    out = _run([_row(_input(suggested=["g1"]))])
    assert "labels" not in out[0]["editable_inputs"][0]


def test_timeout_returns_within_bound_and_no_labels(monkeypatch) -> None:
    before = _count("timeout")
    monkeypatch.setattr(al, "LOOKUP_TIMEOUT_S", 0.05)

    async def slow(*_a, **_k):
        await asyncio.sleep(5)

    monkeypatch.setattr(ao, "choices", slow)
    started = time.perf_counter()
    out = _run([_row(_input(value="p1"))])
    elapsed = time.perf_counter() - started
    assert elapsed < 2 and "labels" not in out[0]["editable_inputs"][0]
    assert _count("timeout") == before + 1


def test_more_than_the_cap_lookups_only_the_first_ones_run(monkeypatch) -> None:
    calls: list = []
    over = al.MAX_LOOKUPS + 10
    table = {("g", f"v{i}"): _items((f"v{i}", f"Name {i}", None)) for i in range(over)}
    _fake_choices(monkeypatch, table, calls)
    value = "\n".join(f"v{i}" for i in range(over))
    out = _run([_row(_input(name="g", value=value, multiple=True))])
    assert len(calls) == al.MAX_LOOKUPS
    labels = out[0]["editable_inputs"][0]["labels"]
    assert len(labels) == al.MAX_LOOKUPS and "v0" in labels and f"v{over - 1}" not in labels


def test_cache_hit_does_not_call_the_source_twice(monkeypatch, _fresh) -> None:
    calls: list = []
    _fake_choices(monkeypatch, {("group", "p1"): _items(("p1", "Project One", None))}, calls)
    first = _run([_row(_input(value="p1"))])
    before = _count("cache")
    second = _run([_row(_input(value="p1"))])
    assert calls == [("group", "p1")]
    assert _count("cache") == before + 1
    assert second[0]["editable_inputs"][0]["labels"] == first[0]["editable_inputs"][0]["labels"]
    _fresh.now += al.CACHE_TTL_S + 1  # expired: read again
    _run([_row(_input(value="p1"))])
    assert len(calls) == 2


def test_cache_is_per_tenant_and_run(monkeypatch) -> None:
    calls: list = []
    _fake_choices(monkeypatch, {("group", "p1"): _items(("p1", "Project One", None))}, calls)
    _run([_row(_input(value="p1"), run_id="r1")])
    other = _row(_input(value="p1"), run_id="r2")
    other["tenant_id"] = "t2"
    _run([other])
    assert len(calls) == 2


def test_two_inputs_with_different_sources_use_the_same_path(monkeypatch) -> None:
    calls: list = []
    _fake_choices(monkeypatch, {
        ("project", "P"): _items(("P", "Project P", None)),
        ("role", "R"): _items(("R", "Role R", None))}, calls)
    out = _run([_row(_input(name="project", value="P"), _input(name="role", value="R"))])
    ins = out[0]["editable_inputs"]
    assert ins[0]["labels"] == {"P": "Project P"} and ins[1]["labels"] == {"R": "Role R"}
    assert sorted(calls) == [("project", "P"), ("role", "R")]


def test_rows_not_pending_or_without_picker_are_not_read(monkeypatch) -> None:
    calls: list = []
    _fake_choices(monkeypatch, {}, calls)
    rows = [_row(_input(value="x"), status="approved"), _row(_input(value="x", has_options=False))]
    _run(rows)
    assert calls == []


def test_any_exception_type_is_swallowed_not_a_500(monkeypatch) -> None:
    before = _count("error")
    _fake_choices(monkeypatch, {("a", "x"): ValueError("bad source"),
                                ("b", "y"): KeyError("k"), ("c", "z"): ao.refused({"c": "no"})})
    out = _run([_row(_input(name="a", value="x"), _input(name="b", value="y"),
                      _input(name="c", value="z"))])
    assert all("labels" not in f for f in out[0]["editable_inputs"])
    assert _count("error") == before + 3


def test_overall_deadline_bounds_the_whole_call(monkeypatch) -> None:
    monkeypatch.setattr(al, "TOTAL_TIMEOUT_S", 0.2)
    monkeypatch.setattr(al, "LOOKUP_TIMEOUT_S", 30.0)  # each read alone would not time out

    async def slow(*_a, **_k):
        await asyncio.sleep(30)

    monkeypatch.setattr(ao, "choices", slow)
    rows = [_row(_input(name=f"n{i}", value=f"v{i}")) for i in range(20)]
    started = time.perf_counter()
    out = _run(rows)
    assert time.perf_counter() - started < 3
    assert all("labels" not in f for r in out for f in r["editable_inputs"])


def test_failure_is_cached_briefly_then_retried(monkeypatch, _fresh) -> None:
    calls: list = []
    _fake_choices(monkeypatch, {("group", "p1"): McpCallError("down")}, calls)
    _run([_row(_input(value="p1"))])
    _run([_row(_input(value="p1"))])
    assert len(calls) == 1  # the dead source is not hit again on the next poll
    _fresh.now += al.NEGATIVE_TTL_S + 1
    _run([_row(_input(value="p1"))])
    assert len(calls) == 2


def test_cache_is_per_approver(monkeypatch) -> None:
    calls: list = []
    _fake_choices(monkeypatch, {("group", "p1"): _items(("p1", "Project One", None))}, calls)
    _run([_row(_input(value="p1"))], sub="alice")
    out = _run([_row(_input(value="p1"))], sub="bob")
    assert len(calls) == 2  # bob's name is read with bob's token, not borrowed from alice
    assert out[0]["editable_inputs"][0]["labels"] == {"p1": "Project One"}


def test_cached_reads_do_not_use_cap_slots_and_skipped_is_counted(monkeypatch) -> None:
    calls: list = []
    over = al.MAX_LOOKUPS + 10
    table = {("g", f"v{i}"): _items((f"v{i}", f"Name {i}", None)) for i in range(over)}
    _fake_choices(monkeypatch, table, calls)
    _run([_row(_input(name="g", value="v0\nv1", multiple=True))])  # 2 cached
    before = _count("skipped")
    value = "\n".join(f"v{i}" for i in range(over))
    out = _run([_row(_input(name="g", value=value, multiple=True))])
    assert len(calls) == 2 + al.MAX_LOOKUPS  # the 2 cached did not take slots
    assert _count("skipped") == before + (over - 2 - al.MAX_LOOKUPS)
    assert {"v0", "v1"} <= set(out[0]["editable_inputs"][0]["labels"])

# ---- route level (#3081) ---------------------------------------------------------------

def test_the_list_does_not_look_names_up(monkeypatch) -> None:
    """#3081: names are read for the ONE approval the approver opens. A list-wide budget starved
    the later pickers of a many-shop card, so ``GET /approvals`` must not spend it at all."""
    from services.api import _approval_actor_ready, _approval_visibility
    from services.api import _approval_list as lst

    rows = [_row(_input(value="p1"))]
    monkeypatch.setattr(_approval_visibility, "with_scan_labels", lambda store, p, r: r)
    monkeypatch.setattr(ao, "with_editable_inputs", lambda store, r: r)
    monkeypatch.setattr(_approval_actor_ready, "with_actor_readiness", lambda store, r: r)

    async def boom(*_a, **_k):
        raise AssertionError("GET /approvals read the names of the codes")

    monkeypatch.setattr(al, "attach_labels", boom)
    monkeypatch.setattr(ao, "choices", boom)
    out = asyncio.run(lst.enrich(None, SimpleNamespace(username="alice"), rows))
    assert out and "labels" not in out[0]["editable_inputs"][0]


def test_card_labels_names_the_codes_of_one_approval(monkeypatch) -> None:
    seen: list = []
    approval = _row(_input(name="group", value="p1"), _input(name="role", value="R"))["approval_id"]
    row = _row(_input(name="group", value="p1"), _input(name="role", value="R"))
    monkeypatch.setattr(ao, "with_editable_inputs", lambda store, r: r)

    async def fake(store, appr, name, *, query, token, sub, limit=20, edits=""):
        seen.append((name, token, sub))
        return {"group": _items(("p1", "Project One", None)),
                "role": _items(("R", "Role R", None))}[name]

    monkeypatch.setattr(ao, "choices", fake)
    out = asyncio.run(al.card_labels(None, row, token="tok", sub="alice"))
    assert out == {"group": {"p1": "Project One"}, "role": {"R": "Role R"}}
    assert sorted(seen) == [("group", "tok", "alice"), ("role", "tok", "alice")] and approval


def test_card_labels_leaves_out_an_input_with_no_name(monkeypatch) -> None:
    row = _row(_input(name="group", value="p1"), _input(name="role", value="R"))
    monkeypatch.setattr(ao, "with_editable_inputs", lambda store, r: r)

    async def fake(store, appr, name, *, query, token, sub, limit=20, edits=""):
        if name == "role":
            raise McpCallError("down")
        return _items(("p1", "Project One", None))

    monkeypatch.setattr(ao, "choices", fake)
    out = asyncio.run(al.card_labels(None, row, token="tok", sub="alice"))
    assert out == {"group": {"p1": "Project One"}}  # the dead source leaves its codes: still an answer


def test_card_labels_of_a_settled_approval_is_empty(monkeypatch) -> None:
    calls: list = []
    _fake_choices(monkeypatch, {}, calls)
    row = _row(_input(value="p1"), status="approved")
    monkeypatch.setattr(ao, "with_editable_inputs", lambda store, r: r)
    assert asyncio.run(al.card_labels(None, row, token="tok", sub="alice")) == {} and calls == []


@pytest.fixture
def route(monkeypatch):
    from services.api import routes_approval_labels as rl
    from services.api import routes_approvals

    state = {"row": _row(_input(value="p1")), "gate": None}
    store = object()
    monkeypatch.setattr(routes_approvals, "_get_store", lambda: store)

    def decidable(s, approval_id, p):
        if state["gate"] is not None:
            raise state["gate"]
        assert s is store and approval_id == "ap-r1"
        return state["row"]

    monkeypatch.setattr(routes_approvals, "_decidable", decidable)
    monkeypatch.setattr(ao, "with_editable_inputs", lambda s, r: r)
    return SimpleNamespace(
        state=state,
        call=lambda: asyncio.run(rl.approval_labels(
            "ap-r1", SimpleNamespace(username="alice"), creds=SimpleNamespace(credentials="tok"))))


def test_route_returns_the_names_of_the_opened_approval_as_the_ui_reads_them(route, monkeypatch) -> None:
    import json

    seen: list = []

    async def fake(store, appr, name, *, query, token, sub, limit=20, edits=""):
        seen.append((token, sub))
        return _items(("p1", "Project One", None))

    monkeypatch.setattr(ao, "choices", fake)
    wire = json.loads(json.dumps(route.call()))
    # lib/approvalAmendments.ts reads exactly this: {labels: {<input name>: {<value>: <name>}}}
    assert wire == {"labels": {"group": {"p1": "Project One"}}}
    assert seen == [("tok", "alice")]  # read AS the approver


def test_route_is_200_with_codes_when_the_lookup_raises(route, monkeypatch) -> None:
    async def boom(*_a, **_k):
        raise OSError("down")

    monkeypatch.setattr(ao, "choices", boom)
    assert route.call() == {"labels": {}}


def test_route_refuses_whoever_may_not_decide_this_approval(route, monkeypatch) -> None:
    from fastapi import HTTPException

    calls: list = []
    _fake_choices(monkeypatch, {}, calls)
    route.state["gate"] = HTTPException(403, "not yours")
    with pytest.raises(HTTPException) as err:
        route.call()
    assert err.value.status_code == 403 and calls == []  # no source is read for a refused caller


def test_route_is_mounted_and_needs_the_decide_permission(monkeypatch) -> None:
    from services.api import authz_evaluator, routes_approvals

    route = next(r for r in routes_approvals.router.routes
                 if getattr(r, "path", "") == "/approvals/{approval_id}/labels")
    assert route.methods == {"GET"}
    asked: list = []
    monkeypatch.setattr(authz_evaluator, "authorize",
                        lambda p, key, **k: asked.append(key) or SimpleNamespace(allow=True))
    gate = next(d.call for d in route.dependant.dependencies
                if d.call.__qualname__.startswith("require_permission."))
    gate(SimpleNamespace(username="alice"))
    assert asked == ["approvals.decide"]  # the permission of deciding, as the /options route


def test_a_prefilled_suggestion_is_named_by_the_suggestions_read_only(monkeypatch) -> None:
    """#2672: a card that prefills its single suggestion (approval-card-prefill) on every picker
    must not spend two reads per field — the second one ran the call out of its time budget and
    left the names as codes (SR-05.1, TADS-68161)."""
    calls: list = []
    _fake_choices(monkeypatch, {("province", ""): _items(("26", "Hà Nam", True), ("10", "Bến Tre", False))},
                  calls)
    out = _run([_row(_input(name="province", value="26", suggested=["26"]))])
    assert calls == [("province", "")]
    assert out[0]["editable_inputs"][0]["labels"] == {"26": "Hà Nam"}


def test_a_code_only_suggestion_takes_the_source_name() -> None:
    """#2672 (TADS-68209): a ``suggested`` ${ref} gives only the code; the source row with the same
    value (and its name) was dropped as a duplicate, so the card showed «80002», never «Kho tổng Hà Nội»."""
    from services.runtime.tools.mcp_options import Choice

    merged = ao.merge_suggested([Choice("80002", "80002")],
                                [Choice("80001", "Kho tổng HCM"), Choice("80002", "Kho tổng Hà Nội")])
    assert [(c.value, c.label, mark) for c, mark in merged] == [
        ("80002", "Kho tổng Hà Nội", True), ("80001", "Kho tổng HCM", False)]
    # a suggestion that already has its own name keeps it
    own = ao.merge_suggested([Choice("80002", "Tên của lượt")], [Choice("80002", "Kho tổng Hà Nội")])
    assert [(c.label, mark) for c, mark in own] == [("Tên của lượt", True)]


def test_a_field_with_suggestions_only_is_not_looked_up(monkeypatch) -> None:
    """#2760: an address / a shop name is free text — the run suggests it, no list can name it.
    Looking it up spent 9 of the 25 reads of an SR-05.1 card (cap 50 per list call)."""
    calls: list = []
    _fake_choices(monkeypatch, {("province", ""): _items(("26", "Hà Nam", True))}, calls)
    address = {**_input(name="shop_address", value="1 Đường Mẫu", suggested=["1 Đường Mẫu"]), "has_source": False}
    province = {**_input(name="province", value="26", suggested=["26"]), "has_source": True}
    out = _run([_row(address, province)])
    assert calls == [("province", "")]
    assert "labels" not in out[0]["editable_inputs"][0]
    assert out[0]["editable_inputs"][1]["labels"] == {"26": "Hà Nam"}
