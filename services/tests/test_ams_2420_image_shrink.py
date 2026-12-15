"""#2420 (owner, aegis#311 MR !316; TADS-67492 run_75c42de099ae4b06): the aegis image shrink of
``jira-files.jira_get_attachment`` reaches every AMS picture download, and its new errors are
read by CODE (specs ams-inc-03-1-aegis + ams-inc-03-2-aegis, Changelog «#2420 (owner)»).

Pinned (red when the property is broken):
  * library ``mcp_jira_files_jira_get_attachment@1.1.0`` APPENDED beside the untouched 1.0.0:
    optional integer inputs ``max_px`` / ``max_bytes`` bound to the tool's own arguments (an
    absent one is left out of the call), outputs ``resized`` / ``original_size_bytes``;
  * the mock contract (tools/mcp_mock/fixtures/jira-files.json) takes both limits with aegis's
    ranges and answers the new errors in aegis's forwarded form;
  * the hub reads an aegis 422 as ``invalid_arguments`` (business, final) and a 503 as
    ``upstream_unavailable`` (system, the activity's retries) — ``mcp_aegis_result
    .CALL_STATUS_REASONS``; a 500 keeps the generic path;
  * every AMS step that downloads a picture for OCR pins 1.1.0 and passes the TENANT's limits
    (``deployment.tenant_params.<tenant>.image_max_bytes`` / ``image_max_px``, bound at install
    as ``${tenant.sr021_log_retention_days}`` is); W1-01's text-attachment read keeps 1.0.0;
  * a refused download is told apart by ``report[i].code`` of the for_each, never its text;
  * the golden cases: a large picture shrunk by aegis is read ⇒ paid; a 422 ⇒ the requester is
    asked again (W1-04, nothing held); a 503 ⇒ fetch_failed, a system fault, nothing handed on —
    and the limits reach the tool as the integers 300000 / 1600.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.workforce_seed import load_pack, pack_v2
from services.tests._golden_fake_engine import (
    PACKS, GoldenMocks, compile_workflows, load_pack_file, run_golden,
)
from services.tests._w2_inc032_doubles import doubles

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
SKILL, SERVER, TOOL = "mcp_jira_files_jira_get_attachment", "jira-files", "jira_get_attachment"
W1, W2, W3 = ("ams-w1-ticket-coordination.json", "ams-w2-order-payment-investigation.json",
              "ams-w3-finance-reconciliation.json")
W4 = "ams-w4-channel-integration-check.json"
LIMITS = {"image_max_bytes": "300000", "image_max_px": "1600"}
#: every step that downloads a picture to OCR it: (pack, workflow, step, the step that derives
#: the limits from the tenant data)
IMAGE_FETCHES = [(W2, "wf_ams_inc_03_1", "s02a_jira_get_attachment", "s00b_ticket_facts"),
                 (W2, "wf_ams_inc_03_2", "s02a_jira_get_attachment", "s00b_ticket_facts"),
                 (W3, "wf_ams_inc_12_1", "s02a_jira_get_attachment", "s00b_ticket_facts"),
                 (W3, "wf_ams_inc_12_2", "s02a_jira_get_attachment", "s00b_ticket_facts"),
                 (W1, "wf_ams_w1_01", "s08d_confirm_image_fetch", "s08a_confirm_source"),
                 (W4, "wf_ams_inc_02_2", "s01e_jira_get_attachment", "s00b_media_check")]  # #2389
W7 = "ams-w7-data-export.json"
#: #2613: W7 «Xuất dữ liệu» (shared block ams_data_export) downloads template / confirm pictures
#: (ib_image_fetch) with the tenant limits too. A block carries no ``${tenant.*}`` (the finish
#: server check binds no tenant for block steps), so each fragment declares the two limits as
#: inputs whose default is ``${tenant.<name>}``, bound per instance at install; ib_facts reads them.
W7_IMAGE_FETCHES = [(W7, wf, "ib_image_fetch", "ib_facts")
                    for wf in ("wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1")]
#: #2954: SR-09.1 (W6) reads confirm pictures through the shared block ams_confirm_evidence — same rule
W7_IMAGE_FETCHES.append(("ams-w6-access-config-admin.json", "wf_ams_sr_09_1", "ib_image_fetch", "ib_facts"))
#: #2613: for_each downloads of SPREADSHEET templates (ib_sheet_fetch): not pictures, so no shrink
#: limits — the tool applies max_px / max_bytes to PNG/JPEG/WebP only.
SHEET_FETCHES = [(W7, wf, "ib_sheet_fetch")
                 for wf in ("wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1")]
#: the workflows whose image-text step tells a refused download from a failed one
REFUSAL_READERS = [(W2, "wf_ams_inc_03_1"), (W2, "wf_ams_inc_03_2"), (W3, "wf_ams_inc_12_1")]
CASES = {"wf_ams_inc_03_1": ("large_images_shrunk_by_aegis_are_read_paid",
                             "image_refused_422_by_aegis_asks_the_requester_again",
                             "image_busy_503_is_a_system_fault_not_asked"),
         "wf_ams_inc_03_2": ("large_images_shrunk_by_aegis_are_read_paid_voucher_used",
                             "image_not_shrinkable_422_asks_the_requester_again")}


def _defs() -> dict[tuple[str, str], dict]:
    return {(e["skill_id"], e["version"]): e for e in load_pack("library-atlassian-aegis")["skills"]}


def _tool() -> dict:
    import tools.mcp_mock as mock

    return next(t for t in mock.load_fixture(SERVER)["tools"] if t["name"] == TOOL)


def _step(pack: dict, wf_id: str, step_id: str) -> dict:
    wf = next(w for w in pack_v2.pack_workflows(pack) if w["id"] == wf_id)
    return next(s for s in wf["definition"]["steps"] if s["id"] == step_id)


def _derived(step: dict) -> dict[str, str]:
    return {d["as"]: d["expr"] for d in step["params"]["derivations"]}


# ── library + mock contract ──────────────────────────────────────────────────


def test_1_1_0_declares_the_shrink_inputs_and_outputs_and_1_0_0_is_untouched():
    from services.runtime.workforce_seed.skill_library import apply_params

    new, old = _defs()[(SKILL, "1.1.0")], _defs()[(SKILL, "1.0.0")]
    inputs = {i["name"]: i for i in new["spec"]["inputs"]}
    for name in ("max_px", "max_bytes"):
        assert (inputs[name]["type"], inputs[name]["required"]) == ("integer", False), name
    assert inputs["attachment_id"]["required"] is True
    assert {"resized", "original_size_bytes"} <= {o["name"] for o in new["spec"]["outputs"]}
    (op,) = new["spec"]["operations"]
    assert op["params"]["arguments"] == {"attachment_id": "${attachment_id}",
                                         "max_px": "${max_px}", "max_bytes": "${max_bytes}"}
    (old_op,) = old["spec"]["operations"]
    assert old_op["params"]["arguments"] == {"attachment_id": "${attachment_id}"}
    # a usage without the limits sends none of them (never "" nor an unresolved ${…})
    bare = apply_params(new["spec"], {"attachment_id": "10001"}, "t")
    assert bare["operations"][0]["params"]["arguments"] == {"attachment_id": "10001"}


def test_the_mock_contract_takes_the_limits_and_answers_the_new_errors():
    import tools.mcp_mock as mock

    tool = _tool()
    props = tool["input_schema"]["properties"]
    assert tool["input_schema"]["required"] == ["attachment_id"]
    assert (props["max_px"]["type"], props["max_px"]["minimum"], props["max_px"]["maximum"]) \
        == ("integer", 64, 8192)
    assert (props["max_bytes"]["type"], props["max_bytes"]["minimum"],
            props["max_bytes"]["maximum"]) == ("integer", 10000, 3000000)
    assert {"resized", "original_size_bytes"} <= set(tool["output_schema"]["properties"])
    for mode, status in (("__image_not_shrinkable__", 422), ("__image_unreadable__", 422),
                         ("__image_too_many_pixels__", 422), ("__image_busy__", 503)):
        text = mock.tool_error_text(tool["fixtures"][mode])
        assert text.startswith(f"call failed, status: {status}, response: "), mode
        assert mode.strip("_") in text, mode


# ── hub: the status becomes a bounded code ───────────────────────────────────


@pytest.mark.parametrize(("mode", "reason", "code", "kind", "final"), [
    ("__image_not_shrinkable__", "schema", "invalid_arguments", "business", True),
    ("__image_unreadable__", "schema", "invalid_arguments", "business", True),
    ("__image_too_many_pixels__", "schema", "invalid_arguments", "business", True),
    ("__image_busy__", "http", "upstream_unavailable", "system", False),
])
def test_the_hub_reads_the_aegis_status_into_a_bounded_code(mode, reason, code, kind, final):
    import tools.mcp_mock as mock
    from services.runtime import run_faults
    from services.runtime.tools.mcp_aegis_result import tool_error_hook
    from services.runtime.tools.mcp_args_check import call_is_final
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_wire import tool_output

    tool = _tool()
    result = {"isError": True, "content": [{"type": "text",
                                            "text": mock.tool_error_text(tool["fixtures"][mode])}]}
    hook = tool_error_hook(qualified=f"{SERVER}.{TOOL}", output_schema=tool["output_schema"],
                           is_write=False)
    with pytest.raises(McpCallError) as err:
        tool_output(result, qualified=f"{SERVER}.{TOOL}", tool_error=hook)
    assert (err.value.reason, err.value.code) == (reason, code)
    assert run_faults.classify(reason, code) == kind
    assert call_is_final(err.value) is final


def test_a_500_keeps_the_generic_path():
    from services.runtime.tools.mcp_aegis_result import tool_error_hook

    hook = tool_error_hook(qualified=f"{SERVER}.{TOOL}", output_schema=_tool()["output_schema"],
                           is_write=False)
    text = _tool()["fixtures"]["__server_error__"]["$tool_error"]
    assert hook({"isError": True, "content": [{"type": "text", "text": text}]}) is None


# ── the packs: pin, tenant data, refusal by code ─────────────────────────────


@pytest.mark.parametrize(("pack_file", "wf_id", "step_id", "facts"), IMAGE_FETCHES)
def test_every_picture_download_pins_1_1_0_with_the_tenant_limits(pack_file, wf_id, step_id,
                                                                    facts):
    pack = load_pack_file(pack_file)
    step = _step(pack, wf_id, step_id)
    assert step["skill_ref"] == {"skill_id": SKILL, "version": "1.1.0"}
    assert step["params"] == {
        "attachment_id": "${image.id}",
        "max_bytes": "${" + facts + ".rows_derived.0.image_max_bytes}",
        "max_px": "${" + facts + ".rows_derived.0.image_max_px}"}
    derived = _derived(_step(pack, wf_id, facts))
    for name in LIMITS:
        assert derived[name] == (f"int('${{tenant.{name}}}') if regex_match("
                                 f"'${{tenant.{name}}}', '^[0-9]+$') else None"), name
    params = pack_v2.tenant_params(pack)
    for tenant in ("fptshop", "long_chau"):
        assert {k: params[tenant][k] for k in LIMITS} == LIMITS, tenant
    for tenant in pack_v2.workflow_scope(pack, wf_id):  # bound per instance at install
        view = pack_v2.instance_view(pack, tenant)
        bound = _derived(_step(view, pack_v2.instance_id(wf_id, tenant, True), facts))
        for name, value in LIMITS.items():
            assert bound[name] == (f"int('{value}') if regex_match('{value}', '^[0-9]+$') "
                                   "else None"), (tenant, name)
            assert "${tenant." not in bound[name]


def test_no_other_picture_download_is_left_on_1_0_0():
    """Generic: every for_each download through this skill in an AMS pack is in the list
    above; the one single read (W1-01 s01c, a TEXT attachment) keeps 1.0.0 and no limits."""
    found = set()
    for path in sorted(PACKS.glob("ams-*.json")):
        pack = json.loads(path.read_text(encoding="utf-8"))
        for wf in pack_v2.pack_workflows(pack):
            for s in (wf.get("definition") or {}).get("steps") or []:
                if (s.get("skill_ref") or {}).get("skill_id") == SKILL and s.get("for_each"):
                    found.add((path.name, wf["id"], s["id"]))
    assert found == ({(p, w, s) for p, w, s, _ in IMAGE_FETCHES + W7_IMAGE_FETCHES}
                     | set(SHEET_FETCHES) | {(W4, "wf_ams_inc_02_1", "s00j_get_attachment"),  # #3204: 1.2.0 (degrade)
                                           (W4, "wf_ams_inc_02_2", "s01e2_web_get_attachment")})  # #3227: 1.2.0 (degrade)
    text = _step(load_pack_file(W1), "wf_ams_w1_01", "s01c_jira_get_attachment")
    assert text["skill_ref"]["version"] == "1.0.0" and set(text["params"]) == {"attachment_id"}


@pytest.mark.parametrize(("pack_file", "wf_id", "step_id", "facts"), W7_IMAGE_FETCHES)
def test_w7_picture_downloads_pin_1_1_0_with_the_tenant_limits(pack_file, wf_id, step_id, facts):
    pack = load_pack_file(pack_file)
    step = _step(pack, wf_id, step_id)
    assert step["skill_ref"] == {"skill_id": SKILL, "version": "1.1.0"}
    assert step["params"] == {
        "attachment_id": "${image.id}",
        "max_bytes": "${" + facts + ".rows_derived.0.image_max_bytes}",
        "max_px": "${" + facts + ".rows_derived.0.image_max_px}"}
    facts_step = _step(pack, wf_id, facts)
    derived = _derived(facts_step)
    for name in LIMITS:
        assert facts_step["inputs"]["rows"][0][f"{name}_cfg"] == "${" + name + "?}"
        assert derived[name] == (f"int(cell_text(col['{name}_cfg'])) if regex_match("
                                 f"cell_text(col['{name}_cfg']), '^[0-9]+$') else None"), name
    params = pack_v2.tenant_params(pack)
    for tenant in ("fptshop", "long_chau"):
        assert {k: params[tenant][k] for k in LIMITS} == LIMITS, tenant
    wf = next(w for w in pack_v2.pack_workflows(pack) if w["id"] == wf_id)
    assert {i["name"]: i["default"] for i in wf["definition"]["inputs"]
            if i["name"] in LIMITS} == {n: "${tenant." + n + "}" for n in LIMITS}
    for tenant in pack_v2.workflow_scope(pack, wf_id):  # bound per instance at install
        view = pack_v2.instance_view(pack, tenant)
        inst = next(w for w in view["workflows"]
                    if w["id"] == pack_v2.instance_id(wf_id, tenant, True))
        assert {i["name"]: i["default"] for i in inst["definition"]["inputs"]
                if i["name"] in LIMITS} == LIMITS, tenant


@pytest.mark.parametrize(("pack_file", "wf_id", "step_id"), SHEET_FETCHES)
def test_spreadsheet_downloads_pin_1_1_0_without_picture_limits(pack_file, wf_id, step_id):
    step = _step(load_pack_file(pack_file), wf_id, step_id)
    assert step["skill_ref"] == {"skill_id": SKILL, "version": "1.1.0"}
    assert step["params"] == {"attachment_id": "${file.id}"}


@pytest.mark.parametrize(("pack_file", "wf_id"), REFUSAL_READERS)
def test_a_refused_download_is_read_by_its_code_never_by_its_text(pack_file, wf_id):
    derived = _derived(_step(load_pack_file(pack_file), wf_id, "s02c_image_text"))
    assert derived["refused_codes"] == "['invalid_arguments']"
    assert "map_value('code', r, '')" in derived["refused_idx"]
    assert "image_" not in derived["refused_idx"] and "422" not in derived["refused_idx"]
    assert "k not in col['refused_idx']" in derived["failed_idx"]


# ── the golden cases, with the arguments aegis receives ──────────────────────


def _one(tmp_path: Path, wf_id: str, case_id: str) -> Path:
    lines = (GOLDEN / f"{wf_id}.jsonl").read_text(encoding="utf-8").splitlines()
    picked = [ln for ln in lines[1:] if json.loads(ln)["id"] == case_id]
    assert len(picked) == 1, case_id
    one = tmp_path / "one.jsonl"
    one.write_text("\n".join([lines[0], *picked]) + "\n", encoding="utf-8")
    return one


@pytest.mark.parametrize(("wf_id", "case_id"), [(w, c) for w, cs in CASES.items() for c in cs])
def test_the_case_passes_and_the_limits_reach_aegis_as_integers(tmp_path, monkeypatch, wf_id,
                                                                  case_id):
    sent: list[dict] = []
    real = GoldenMocks.run

    def spy(self, server, tool, arguments, **kw):
        if (server, tool) == (SERVER, TOOL):
            sent.append(dict(arguments))
        return real(self, server, tool, arguments, **kw)

    monkeypatch.setattr(GoldenMocks, "run", spy)
    tenant = "long_chau"
    code, scores, _ = run_golden(_one(tmp_path, wf_id, case_id), tmp_path / "out",
                                 compile_workflows(load_pack_file(W2), tenant), tenant=tenant,
                                 **doubles(monkeypatch, wf_id))
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert sent, "no picture was downloaded"
    for arguments in sent:
        assert (arguments["max_bytes"], arguments["max_px"]) == (300000, 1600), arguments
        assert not isinstance(arguments["max_bytes"], str), arguments
