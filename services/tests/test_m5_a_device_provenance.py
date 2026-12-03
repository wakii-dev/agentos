"""M5 lát (a), #2689 #2690: values read on the person's machine carry no provenance and
are no untrusted source; the DB publish gate never runs the write lint.

Repro from Pha 1 (T-0: moved, asserts unchanged). Green = the gap reproduces; lát (a)
inverts them."""
from __future__ import annotations

from services.runtime.tools import mcp_provenance as pv

from ._m5_support import INJECTION, _jira_write, _outputs_from_machine, _zone_internal

# ── G-4 ──────────────────────────────────────────────────────────────────────


def test_repro_g4a_machine_outputs_carry_no_provenance(monkeypatch):
    """Gốc: edge_dispatch_kinds.py:138-169 (`_terminal_outputs` + `record_outcome`) không
    gắn nhãn nguồn. Pha 3 sẽ đảo assert này."""
    outputs = _outputs_from_machine(monkeypatch, INJECTION)
    assert outputs["caption"] == INJECTION
    assert pv.PROVENANCE_KEY not in outputs
    assert pv.is_untrusted(outputs) is False


def test_repro_g4b_write_from_device_read_has_no_untrusted_finding():
    """Gốc: mcp_provenance.py:158-169 `untrusted_sources` chỉ tính mcp_call zone external;
    bước edge_dispatch (mcp_gate.DEVICE_SUBMIT_SHAPE) không tính. Pha 3 sẽ đảo assert này."""
    read = {"id": "read", "type": "activity", "activity": "edge_dispatch",
            "inputs": {"kind": "replay_web", "expect": "result", "recording_id": "rec1",
                       "step_id": "read"}}
    definition = {"steps": [read, _jira_write(["read"], "${read.caption}")]}
    assert pv.untrusted_sources(definition, _zone_internal) == set()
    assert pv.untrusted_lineage(definition, "post", _zone_internal) == ()
    assert pv.untrusted_write_findings(definition, _zone_internal) == []


def test_repro_g4b_control_external_mcp_read_is_a_finding():
    """Đối chứng cho G-4b: cùng hình dạng nhưng nguồn là mcp_call zone external thì phát
    hiện có finding, nên `[]` ở ca device là do thiếu nhãn chứ không do bộ dò hỏng."""
    read = {"id": "read", "type": "activity", "activity": "mcp_call", "depends_on": [],
            "inputs": {"server": "meta-pages", "tool": "list_comments"},
            "mcp_for": {"op_kind": "fetch"}}
    definition = {"steps": [read, _jira_write(["read"], "${read.caption}")]}
    zones = {"meta-pages": "external", "jira": "internal"}
    findings = pv.untrusted_write_findings(definition, zones.get)
    assert [(f.step_id, f.sources) for f in findings] == [("post", ("read",))]


def test_repro_g7_db_publish_gate_never_runs_the_untrusted_write_lint(monkeypatch):
    """Gốc: lint R-7 `untrusted_write_findings` chỉ chạy ở workforce_seed/loader.py:192
    (nạp pack). Cổng publish của workflow trong DB (workflow_versions/publish.py:91
    `_assert_mcp_gate`, gọi từ publish.py:168 và store.py:171) chỉ gọi `assert_mcp_gate`.
    Workflow dạy qua Cowork nằm trong DB ⇒ không bị lint, kể cả khi nguồn là mcp_call
    vùng ngoài (đối chứng G-4b có finding). Pha 3 sẽ đảo assert này."""
    from services.runtime.tools import mcp_gate
    from services.runtime.workflow_versions import publish

    monkeypatch.setattr(mcp_gate, "db_tool_lookup", lambda cur, tenant_id: (lambda *a, **k: None))
    monkeypatch.setattr(mcp_gate, "db_notify_extra_levels", lambda *a, **k: {})
    monkeypatch.setattr(mcp_gate, "assert_mcp_gate", lambda *a, **k: None)
    calls = []
    monkeypatch.setattr(pv, "untrusted_write_findings",
                        lambda *a, **k: calls.append(a) or [object()])
    read = {"id": "read", "type": "activity", "activity": "mcp_call", "depends_on": [],
            "inputs": {"server": "meta-pages", "tool": "list_comments"},
            "mcp_for": {"op_kind": "fetch"}}
    definition = {"id": "wf_x", "steps": [read, _jira_write(["read"], "${read.caption}")]}
    publish._assert_mcp_gate(None, definition, "fptshop", "wf_x")  # no PublishRefused
    assert calls == []


def test_repro_g4b_device_step_inside_map_body_has_no_untrusted_finding():
    """Gốc: như G-4b; map step (services/runtime/map_step.py docstring) giữ thân thiết bị
    trong `map.body`, ngoài tầm `mcp_steps` / `untrusted_sources`. Pha 3 sẽ đảo assert này."""
    map_step = {"id": "map_0", "type": "noop", "kind": "map", "inputs": {},
                "map": {"over": {"param_set_id": None},
                        "body": {"device": {"activity": "edge_dispatch",
                                            "inputs": {"kind": "replay_web",
                                                       "expect": "result"}},
                                 "skill": {}},
                        "outputs": ["caption"]}}
    definition = {"steps": [map_step, _jira_write(["map_0"], "${map_0.caption}")]}
    assert pv.untrusted_sources(definition, _zone_internal) == set()
    assert pv.untrusted_write_findings(definition, _zone_internal) == []
