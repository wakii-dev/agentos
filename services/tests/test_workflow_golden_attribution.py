"""D-4 / D-5: the golden harness drives the platform like the Portal and attributes the
mocks' calls per run.

* D-4 — a detached hand-off child (another workflow, its own golden) calls the same mock
  servers; E2E-4 SR-05.1 / SR-10.1 read ``calls.jira…get_issue`` 2 instead of 1. With the
  mock counting per ``X-AgentOS-Run``, ``calls`` / ``writes`` are the CASE run's and the
  children's go to ``calls_children``; a stray poll (no run) counts for no case.
* D-5 — a table-valued file input is uploaded through ``/v2/setup/uploads`` and replaced
  by its key; nothing is uploaded (no request) when no input is a table.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json

from services.runtime.ai.eval.workflow_golden_data import build_view
from services.runtime.ai.eval.workflow_golden_files import (
    handoff_children,
    rows_to_csv,
    upload_file_inputs,
)

GET = "jira-confluence.get_issue"


def _stats(**by_run):
    return {"jira-confluence": {"calls": {GET: sum(c.get(GET, 0) for c in by_run.values())},
                                "calls_by_run": by_run,
                                "writes": [{"tool": "jira-confluence.add_comment",
                                            "run_id": "child_1"}]}}


def test_calls_and_writes_are_the_case_runs_and_children_are_apart():
    record = {"runs": {"case": "run_1", "children": ["child_1"]},
              "mock": {"final": _stats(run_1={GET: 1}, child_1={GET: 1}, **{"": {GET: 3}})}}
    view = build_view(record)
    assert view["calls"] == {GET: 1}
    assert view["calls_children"] == {GET: 1}
    assert view["writes"] == 0  # the child's comment is not this case's write


def test_without_run_ids_the_totals_are_read():
    view = build_view({"mock": {"final": _stats(run_1={GET: 1}, child_1={GET: 1})}})
    assert view["calls"] == {GET: 2} and view["writes"] == 1


class _Response:
    def __init__(self, status: int, body: dict):
        self.status_code, self._body, self.text = status, body, json.dumps(body)

    def json(self):
        return self._body


def test_table_file_inputs_are_uploaded_and_replaced_by_their_keys():
    sent: list = []

    async def request(method, path, user, *, files=None, json_body=None):
        sent.append((method, path, files))
        if method == "GET":
            return _Response(200, {"inputs": [{"name": "file", "type": "file"},
                                              {"name": "files", "type": "file[]"},
                                              {"name": "items", "type": "array"}]})
        return _Response(200, {"key": f"tenants/t/uploads/up_{len(sent)}.csv"})

    rows = [{"line": "L-01", "amount": 200000}, {"line": "L-02", "amount": 300000, "x": "y"}]
    inputs = {"file": rows, "files": [rows, rows], "items": [{"a": 1}], "period": "2026-10"}
    out = asyncio.run(upload_file_inputs(request, "wf_x", "hr.operator", inputs))
    assert out["file"] == "tenants/t/uploads/up_2.csv"
    assert out["files"] == ["tenants/t/uploads/up_3.csv", "tenants/t/uploads/up_4.csv"]
    assert out["items"] == [{"a": 1}] and out["period"] == "2026-10"  # not file inputs
    assert [(m, p) for m, p, _ in sent].count(("POST", "/v2/setup/uploads")) == 3
    body = sent[1][2]["file"][1].decode("utf-8-sig")
    assert list(csv.DictReader(io.StringIO(body))) == [
        {"line": "L-01", "amount": "200000", "x": ""},
        {"line": "L-02", "amount": "300000", "x": "y"}]
    assert rows_to_csv([{"a": None}]).decode("utf-8-sig").splitlines()[0] == "a"


def test_a_fixture_file_input_is_uploaded_with_its_own_bytes_and_type(tmp_path):
    """E2E-4b (kind): HR-08 sent ``uploads/mau-nop-che-do-bhxh.xlsx`` — a key no tenant
    owns — so ``fill_template`` was refused by the object-key scope. A non-table file is
    written ``{"fixture_file": name}`` and goes through the upload door like the Portal's."""
    from pathlib import Path

    import pytest

    from services.runtime.ai.eval.workflow_golden_files import fixture_bytes

    (tmp_path / "mau.xlsx").write_bytes(b"PK-xlsx-bytes")
    sent: list = []

    async def request(method, path, user, *, files=None, json_body=None):
        sent.append((method, path, files))
        if method == "GET":
            return _Response(200, {"inputs": [{"name": "tpl", "type": "file"}]})
        return _Response(200, {"key": "tenants/t/uploads/up_9.xlsx"})

    out = asyncio.run(upload_file_inputs(request, "wf_x", "hr.operator",
                                         {"tpl": {"fixture_file": "mau.xlsx"}, "n": 1},
                                         files_dir=tmp_path))
    assert out == {"tpl": "tenants/t/uploads/up_9.xlsx", "n": 1}
    name, body, kind = sent[1][2]["file"]
    assert (name, body) == ("mau.xlsx", b"PK-xlsx-bytes") and kind.endswith("spreadsheetml.sheet")
    for bad in ("../mau.xlsx", ".hidden", "sub/mau.xlsx"):
        with pytest.raises(ValueError, match="plain file name"):
            fixture_bytes(tmp_path, bad)
    with pytest.raises(ValueError, match="not found"):
        fixture_bytes(Path(tmp_path), "absent.xlsx")


def test_no_table_input_means_no_request():
    async def request(*_a, **_k):
        raise AssertionError("no request expected")

    inputs = {"period": "2026-10", "ids": ["a", "b"]}
    assert asyncio.run(upload_file_inputs(request, "wf_x", "u", inputs)) == inputs


def test_handoff_children_are_walked_and_an_unreadable_one_is_still_attributed():
    runs = {"child_1": {"outputs": {"s9_handoff": {"handoff": True, "run_id": "child_2"}}},
            "child_2": {"outputs": {}}}
    settled: list = []

    async def settle(run_id):
        settled.append(run_id)
        return runs.get(run_id)

    parent = {"outputs": {"s5_handoff": {"handoff": True, "run_id": "child_1"},
                          "s6_handoff": {"handoff": True, "run_id": "child_x"},
                          "s7": {"skipped": True}}}
    got = asyncio.run(handoff_children(None, parent, "u", settle=settle))
    assert got == ["child_1", "child_x", "child_2"] and settled == got
