"""Factory S3i-gen — the platform side of the Stage 3 integration requests: readiness lint +
the publish door, the dispatcher contract derived from the packs, the fake engine's
``for_each`` guard order and machine-step double, the new library versions, the mock modes
and the MCP requirements doc. Each test goes red when its change is reverted.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_finish as finish_mod  # noqa: E402
import _pack_lint_readiness as readiness  # noqa: E402
from _pack_lint_context import build_context  # noqa: E402

from services.runtime.devices import recording_readiness  # noqa: E402
from services.tests import _golden_fake_engine as fake  # noqa: E402

PACKS = ROOT / "services/runtime/workforce_seed/packs"
FIXTURES = ROOT / "tools/mcp_mock/fixtures"


def _pack(stem: str) -> dict:
    return json.loads((PACKS / f"{stem}.json").read_text(encoding="utf-8"))


def _wf(pack: dict, wid: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wid)


@pytest.fixture(scope="module")
def ctx():
    return build_context()


# ── readiness: planned tools + unbound recordings stay 'tested' ────────────────


def _compiled(pack: dict, wid: str) -> dict:
    from services.runtime.workforce_seed import loader
    from _pack_lint_checks import resolve_usages

    wf = _wf(pack, wid)
    steps, found = resolve_usages(wf, build_context(), "$")
    assert not found
    return loader.published_definition(pack, wf, steps)


def test_a_planned_tool_keeps_its_workflow_out_of_published(ctx):
    # INC-02.1 (#2321) and INC-02.2 (#2389) moved to aegis: no W4 workflow calls the planned fptshop-web
    # any more, so INC-04.1 (Facebook, planned) is the held example; INC-02.2 is no longer held by a tool.
    pack = _pack("ams-w4-channel-integration-check")
    wf = _wf(pack, "wf_ams_inc_04_1")
    definition = _compiled(pack, "wf_ams_inc_04_1")
    assert wf["status"] == "tested"
    assert readiness.check_readiness(wf, definition, ctx, "$") == []
    found = readiness.check_readiness({**wf, "status": "published"}, definition, ctx, "$")
    assert {f.check for f in found} == {"planned_tool"}
    wf22 = _wf(pack, "wf_ams_inc_02_2")
    found22 = readiness.check_readiness({**wf22, "status": "published"}, _compiled(pack, "wf_ams_inc_02_2"),
                                        ctx, "$")
    assert "planned_tool" not in {f.check for f in found22}


def test_an_external_platform_says_it_waits_for_the_external_gateway(ctx):
    pack = _pack("ams-w4-channel-integration-check")
    wf = {**_wf(pack, "wf_ams_inc_04_1"), "status": "published"}
    found = readiness.check_readiness(wf, _compiled(pack, "wf_ams_inc_04_1"), ctx, "$")
    assert [f.check for f in found] == ["planned_tool"]
    assert "mcp-external-gateway" in found[0].message


#: The NVC-portal machine step INC-06.1 1.0.3 carried in W4 (#2025 moved INC-06.1 to W2 without it):
#: kept here as the one shape of a required, unbound recording step.
_DEVICE_STEP = {"activity": "edge_dispatch", "id": "s99_device", "type": "activity",
                "inputs": {"kind": "replay_web", "run_id": "${run_id}", "step_id": "s99_device"},
                "outputs": ["object_key", "sha256", "bytes"],
                "recording": {"channel": "carrier-portals", "effect": "read", "required": True,
                              "system": "Portal của từng NVC",
                              "reason": "Cần bản ghi thao tác từ một phiên thật của người dùng"},
                "retry_policy": {"initial_interval_s": 60, "max_attempts": 0, "max_interval_s": 900},
                "title": "Đối chiếu trạng thái trên portal NVC (bước máy)"}


def test_an_unbound_recording_keeps_its_workflow_out_of_published(ctx):
    pack = copy.deepcopy(_pack("ams-w4-channel-integration-check"))
    wf = _wf(pack, "wf_ams_inc_18_1")
    steps = wf["definition"]["steps"]
    steps.append({**copy.deepcopy(_DEVICE_STEP), "depends_on": [steps[-1]["id"]]})
    definition = _compiled(pack, "wf_ams_inc_18_1")
    published = {**wf, "status": "published"}
    assert [f.check for f in readiness.check_readiness(published, definition, ctx, "$")] == ["recording"]
    bound = copy.deepcopy(definition)
    next(s for s in bound["steps"] if s["id"] == "s99_device")["inputs"]["recording_id"] = "rec_x"
    assert readiness.check_readiness(published, bound, ctx, "$") == []


class _Cur:
    def __init__(self, row):
        self.row = row

    def execute(self, *_a):
        return None

    def fetchone(self):
        return self.row


def test_the_publish_door_refuses_an_unbound_machine_step():
    from services.runtime.workflow_versions.publish import PublishRefused
    from services.runtime.workflow_versions.published import PublishContext, pre_publish_hooks

    from services.runtime.workflow_versions import published

    published._load_default_hooks()
    assert recording_readiness.HOOK_NAME in pre_publish_hooks()
    definition = {"steps": [{"id": "s03a_device", "activity": "edge_dispatch",
                             "inputs": {"kind": "replay_web", "step_id": "s03a_device"},
                             "recording": {"reason": "Cần bản ghi thao tác trên portal NVC"}}]}
    ctx = PublishContext(workflow_id="wf_x", tenant_id="long_chau", version_id=None,
                         version=None, definition=definition)
    with pytest.raises(PublishRefused) as exc:
        recording_readiness._publish_hook(_Cur(None), ctx)
    assert exc.value.reason == "device_recording" and "portal NVC" in str(exc.value)
    definition["steps"][0]["inputs"]["recording_id"] = "rec_real_session"
    recording_readiness._publish_hook(_Cur(None), ctx)  # bound ⇒ no refusal


# ── the dispatcher follows the packs (W1) ──────────────────────────────────────


def test_the_dispatcher_targets_every_published_route_workflow():
    w1 = _pack("ams-w1-ticket-coordination")
    # the dispatcher = the step carrying the allowlist (by role, not its positional id —
    # the generator renumbers ids when a row is split, #1604). Since #1845 / #2140 (97b56d82,
    # 9bcc177b) the W1-02 hand-offs s07e / s07f also carry an allowlist (only wf_ams_w1_02) and
    # precede it in the pack, so the dispatcher is the allowlist reaching past W1-02.
    step = next(s for s in _wf(w1, "wf_ams_w1_01")["definition"]["steps"]
                if set((s.get("params") or {}).get("allowed_targets") or ()) - {"wf_ams_w1_02"})
    allowed = step["params"]["allowed_targets"]
    published = {w["id"] for p in PACKS.glob("ams-w[2-7]-*.json")
                 for w in json.loads(p.read_text(encoding="utf-8"))["workflows"]
                 if w["status"] == "published"}
    routed = {r["workflow_id"] for t in w1["tables"] if t["name"] == "ams_use_case_routes"
              for r in t["rows"]}
    assert published & routed <= set(allowed)
    assert {"wf_ams_inc_18_1", "wf_ams_inc_09_1", "wf_ams_inc_10_1"} <= set(allowed)
    assert "wf_ams_inc_02_1" in allowed  # published since #2321 T-9 ⇒ a target (it was 'tested' before)


def test_derive_adds_published_targets_and_their_required_inputs():
    pack = {"tables": [{"name": "t_routes", "columns": [{"name": "use_case"},
                                                         {"name": "workflow_id"}],
                        "rows": [{"use_case": "A", "workflow_id": "wf_a"},
                                 {"use_case": "B", "workflow_id": "wf_b"}]}],
            "workflows": [{"id": "wf_d", "status": "tested", "definition": {"steps": [
                {"id": "s1_route", "inputs": {"reference": "${table.t_routes}"}},
                {"id": "s2_action", "params": {"target_workflow": "${s1_route.rows_mapped.0.x}",
                                               "handoff_inputs": {"k": "${k}"}},
                 "_derive": {"allowed_targets": "published_routes",
                             "handoff_inputs": "${x.{name}?}"}}]}}]}
    a = {"workflows": [{"id": "wf_a", "status": "published", "definition": {"steps": [],
         "inputs": [{"name": "k", "required": True}, {"name": "phone", "required": True}]}}]}
    b = {"workflows": [{"id": "wf_b", "status": "tested", "definition": {"steps": []}}]}
    packs = {"d": pack, "a": a, "b": b}
    finish_mod.derive_dispatch(packs)
    params = pack["workflows"][0]["definition"]["steps"][1]["params"]
    assert params["allowed_targets"] == ["wf_a"]
    assert params["handoff_inputs"] == {"k": "${k}", "phone": "${x.phone?}"}
    assert "_derive" not in pack["workflows"][0]["definition"]["steps"][1]


# ── fake engine parity: for_each guard per item (H5 IR-2) ──────────────────────


def test_a_for_each_guard_is_evaluated_per_item_with_the_item_bound():
    eng = fake.GoldenEngine.__new__(fake.GoldenEngine)
    calls = []
    eng._for_each = lambda run, state, step: calls.append(step["id"]) or {"items": []}
    eng._execute = lambda *a: pytest.fail("not a for_each step")
    step = {"id": "s1", "type": "ai_generated", "guard": "item.ok",
            "for_each": {"over": "${xs}", "as": "item"}}

    class _Compiled:
        definition = {"steps": [step]}

    run = {"run_id": "r1", "steps": [], "outputs": {}, "approvals": []}
    eng._state = {"r1": {"vars": {"xs": [{"ok": True}]}, "compiled": _Compiled(), "cursor": 0}}
    eng._advance(run)
    assert calls == ["s1"]  # dispatched — the step-level guard (item unbound) was not applied


# ── machine-step double ────────────────────────────────────────────────────────


def test_the_device_double_refuses_an_unbound_recording_and_serves_a_bound_one():
    from services.tests._golden_fake_device import DeviceStore

    store = DeviceStore()
    with pytest.raises(ValueError, match="recording_missing"):
        store.run({"kind": "replay_web", "step_id": "s3"})
    store.seed_records([{"recording_id": "rec_1", "outputs": {"object_key": "k"}}])
    assert store.run({"kind": "replay_web", "recording_id": "rec_1"}) == {"object_key": "k"}
    assert store.stats()["calls"] == {"agentos-device.replay_web": 2}


# ── library: new versions only (old entries unchanged) ─────────────────────────


def _entry(pack: str, sid: str, version: str) -> dict:
    return next(s for s in _pack(pack)["skills"]
                if s["skill_id"] == sid and s["version"] == version)


def test_min_group_size_never_goes_below_five():
    e = _entry("library-hr", "grouped_summary_report", "1.1.0")
    p = next(x for x in e["parameters"] if x["name"] == "min_group_size")
    assert p["default"] == 5 and not p["required"]
    flagged = next(o for o in e["spec"]["operations"] if o["id"] == "flagged")
    assert "max(5, num('${min_group_size}'))" in json.dumps(flagged)
    assert _entry("library-hr", "grouped_summary_report", "1.0.0")["spec"]["outputs"] == [
        {"name": "summary", "type": "table"}, {"name": "report", "type": "file"}]


def test_a_small_monitoring_group_is_not_enough_sample_never_passing():
    e = _entry("library-hr", "group_pass_rate", "1.1.0")
    det = next(o for o in e["spec"]["operations"] if o["id"] == "adverse_impact")
    assert [c["id"] for c in det["params"]["checks"]] == ["duoi_nguong_4_5", "khong_du_mau"]


def test_new_lookup_and_output_versions():
    # a changed input contract is a NEW skill (R-20): phone required, reached by binding only
    promo = _entry("library-promotion", "mcp_promotion_find_vouchers_by_phone", "1.0.0")
    assert {(p["name"], p["required"]) for p in promo["parameters"]} == {
        ("phone", True), ("promotion_code", False), ("from", False), ("to", False)}
    assert promo["spec"]["provenance"]["library_key"].endswith("#by_phone")
    assert [s["version"] for s in _pack("library-promotion")["skills"]
            if s["skill_id"] == "mcp_promotion_get_voucher_status"] == ["1.0.0"]
    lines = _entry("library-rsa", "mcp_rsa_get_order_lines", "1.0.1")
    assert "einvoice_no" in {o["name"] for o in lines["spec"]["outputs"]}
    cust = _entry("library-rsa", "mcp_rsa_get_customer", "1.0.1")
    assert {"lcv_code", "tcqg_code"} <= {o["name"] for o in cust["spec"]["outputs"]}
    proj = _entry("library-rsa", "mcp_rsa_check_return", "1.0.1")["spec"]["provenance"]
    assert proj["input_projection"]["input"] == "lines"


# ── mock modes for the untested branches (W5, W6, W4) ──────────────────────────


def _tool(server: str, name: str) -> dict:
    data = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    return next(t for t in data["tools"] if t["name"] == name)


def test_the_mock_modes_exist():
    assert _tool("rsa-vaccine", "get_customer")["fixture_by_argument"] == "customer_code"
    assert "KH-MOCK-0099" in _tool("rsa-vaccine", "get_customer")["fixture_overrides"]
    assert _tool("ptt-notify", "list_messages")["fixtures"]["__none__"] == {"messages": []}
    assert _tool("rsa-vaccine", "list_calls")["fixtures"]["__none__"] == {"calls": []}
    assert _tool("epayment", "get_approver")["fixtures"]["__no_manager__"]["manager_username"] == ""
    assert _tool("dsms", "get_shop")["fixtures"]["__not_found__"]["name"] == ""
    assert _tool("omni", "search_comments")["fixtures"]["__none__"] == {"comments": []}


# ── MCP requirements doc ───────────────────────────────────────────────────────


def test_the_requirements_ask_fptshop_and_list_social_platforms_apart():
    sys.path.insert(0, str(ROOT / "docs/integrations/_tools"))
    import build_mcp_requirements as req

    model = req.build_model()
    asked = {s.key for s in model.systems}
    assert "fptshop-web" in asked and "facebook" not in asked
    assert {t.server for t in model.external} == {"facebook"}
    from _mcp_req_xlsx import note_text

    web = next(s for s in model.systems if s.key == "fptshop-web")
    assert web.tools and all("ĐANG LÊN KẾ HOẠCH" in note_text(t) for t in web.tools)
