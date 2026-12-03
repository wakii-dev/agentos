"""hr-12-fptshop-tenant (#2540) — HR-12a..12f at FPT Shop, exactly as at Long Châu (pure).

* R-2: a step of an ``ho_shared`` pack picks its library definition per tenant
  (``skill_ref.skill_id: mcp_${tenant.<name>}_get_…``); the validation gates (loader, lint)
  see what EACH tenant instance publishes (``pack_v2.tenant_bound_workflows``) — a binding
  to a skill or server the pack does not declare is refused for that tenant;
* R-3: long_chau reads aegis lc-inside-hr / lc-hr-long-leave, fptshop reads ict-inside-hr /
  ict-hr-maternity / ict-hr-long-leave (aegis MR !436: maternity on its own server);
* R-8 (B 2026-11-27): the FPT Shop instance is the Long Châu one — same steps, form, file,
  approval — except the Inside server it reads (and, for 12c, the shop code column that is
  Long Châu only — spec hr-12c v10 R-13, B 2026-12-01: ``OTHER_TENANT_VALUES``).
R-4 (Long Châu publishes nothing new) is the version gate's rule: ``check_pack_versions``
compares the definition each instance publishes (test_check_pack_versions).
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import compiled_definition

ROOT = Path(__file__).resolve().parents[2]
PACK_ID = "hr-h6-social-insurance"
HR_12 = ("wf_hr_12a", "wf_hr_12b", "wf_hr_12c", "wf_hr_12d", "wf_hr_12e", "wf_hr_12f")
#: (server, tool) each tenant's instance calls, per workflow
SOURCES = {
    "wf_hr_12a": ("getResignedEmployees", "lc-inside-hr", "ict-inside-hr"),
    "wf_hr_12b": ("getMaternityLeaveEmployees", "lc-inside-hr", "ict-hr-maternity"),
    "wf_hr_12c": ("getFirstContractEmployees", "lc-inside-hr", "ict-inside-hr"),
    "wf_hr_12d": ("getMaternityEndEmployees", "lc-inside-hr", "ict-hr-maternity"),
    "wf_hr_12e": ("getSalaryChangeEmployees", "lc-inside-hr", "ict-inside-hr"),
    "wf_hr_12f": ("getLongLeaveEmployees", "lc-hr-long-leave", "ict-hr-long-leave"),
}


def _pack() -> dict:
    from services.runtime.workforce_seed.loader import load_pack

    return load_pack(PACK_ID)


def _calls(definition: dict) -> list[tuple[str, str]]:
    return [(s["inputs"]["server"], s["inputs"]["tool"]) for s in definition["steps"]
            if s.get("activity") == "mcp_call"]


def _lint(doc: dict) -> list:
    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_context import build_context
    from pack_lint import lint_pack

    return lint_pack(doc, build_context())


# ── R-1 / R-3: both tenants, each its own Inside ─────────────────────────────


@pytest.mark.parametrize("wf_id", HR_12)
def test_each_tenant_instance_reads_its_own_inside(wf_id):
    from services.runtime.workforce_seed import pack_v2

    tool, lc, fsh = SOURCES[wf_id]
    assert pack_v2.workflow_scope(_pack(), wf_id) == ["fptshop", "long_chau"]
    assert _calls(compiled_definition(_pack(), wf_id, "long_chau")) == [(lc, tool)]
    assert _calls(compiled_definition(_pack(), wf_id, "fptshop")) == [(fsh, tool)]


def test_the_fpt_shop_servers_are_declared_read_only_with_the_person_token():
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    for wf_id, (tool, _, fsh) in SOURCES.items():
        server = servers[fsh]
        assert (server["transport"], server["token_strategy"], server["delegation_level"]) == (
            "aegis", "user", "L0"), wf_id
        assert tool in server["allow_tools"]
        assert server["base_url"].endswith(f"/mcp/{fsh}")


def test_the_fpt_shop_twin_skills_are_the_long_chau_ones_on_the_ict_server():
    """Same parameters, operation, arguments and outputs: only the server differs."""
    from services.runtime.workforce_seed.loader import load_pack

    skills = {e["skill_id"]: e for e in load_pack("library-inside")["skills"]}
    for tool, lc, fsh in SOURCES.values():
        suffix = "_get_" + "".join(f"_{c.lower()}" if c.isupper() else c for c in tool[3:])[1:]
        lc_id, fsh_id = (f"mcp_{s.replace('-', '_')}{suffix}" for s in (lc, fsh))
        twin = json.loads(json.dumps(skills[lc_id], ensure_ascii=False)
                          .replace(lc_id, fsh_id).replace(f'"{lc}"', f'"{fsh}"')
                          .replace(f"mcp:{lc}.", f"mcp:{fsh}.")
                          .replace(f"({lc})", f"({fsh}, FPT Shop)")
                          .replace(f"aegis {lc}", f"aegis {fsh}"))
        assert skills[fsh_id] == twin, fsh_id


# ── R-8: the FPT Shop instance is the Long Châu one but for the source ───────


#: The ONE other per-tenant value B allowed (spec hr-12c v10 R-13, 2026-12-01: the shop code
#: column is Long Châu only) — (Long Châu text, FPT Shop text) in the compiled definition.
OTHER_TENANT_VALUES = {
    "wf_hr_12c": ('{"as": "ma_shop", "expr": "shopOrganCode"}',
                  '{"as": "ma_shop", "expr": "null"}'),
}


@pytest.mark.parametrize("wf_id", HR_12)
def test_the_fpt_shop_instance_differs_from_long_chau_only_by_its_inside_server(wf_id):
    tool, lc, fsh = SOURCES[wf_id]
    fpt = json.dumps(compiled_definition(_pack(), wf_id, "fptshop"), ensure_ascii=False)
    lcd = json.dumps(compiled_definition(_pack(), wf_id, "long_chau"), ensure_ascii=False)
    assert fpt != lcd
    for server in (lc, fsh):  # the server key and its skill id (mcp_<server>_<tool>)
        fpt, lcd = (t.replace(server, "{server}").replace(server.replace("-", "_"), "{server}")
                    for t in (fpt, lcd))
    if wf_id in OTHER_TENANT_VALUES:
        lc_text, fpt_text = OTHER_TENANT_VALUES[wf_id]
        assert lcd.count(lc_text) == 1 and fpt.count(fpt_text) == 1
        lcd, fpt = lcd.replace(lc_text, "{tenant value}"), fpt.replace(fpt_text, "{tenant value}")
    assert fpt == lcd


# ── R-2: the gates judge each tenant's binding ───────────────────────────────


def test_a_tenant_bound_to_an_undeclared_source_is_refused_by_the_lint():
    doc = _pack()
    assert _lint(doc) == []
    broken = copy.deepcopy(doc)
    broken["deployment"]["tenant_params"]["fptshop"]["hr_inside"] = "lc_unknown_hr"
    found = _lint(broken)
    assert found and all("lc_unknown_hr" in f.message for f in found), found


def test_the_bound_workflows_keep_the_canonical_id_and_follow_the_scope():
    from services.runtime.workforce_seed import pack_v2

    doc = _pack()
    [wf] = [w for w in doc["workflows"] if w["id"] == "wf_hr_12a"]
    bound = pack_v2.tenant_bound_workflows(doc, [wf])
    assert [(t, w["id"]) for t, w in bound] == [("fptshop", "wf_hr_12a"),
                                               ("long_chau", "wf_hr_12a")]
    ids = {t: w["definition"]["steps"][0]["skill_ref"]["skill_id"] for t, w in bound}
    assert ids == {"fptshop": "mcp_ict_inside_hr_get_resigned_employees",
                   "long_chau": "mcp_lc_inside_hr_get_resigned_employees"}
    assert "${tenant." in wf["definition"]["steps"][0]["skill_ref"]["skill_id"]  # input intact
    scoped = copy.deepcopy(doc)
    scoped["deployment"]["workflow_tenants"] = {"wf_hr_12a": ["long_chau"]}
    assert [t for t, _ in pack_v2.tenant_bound_workflows(scoped, [wf])] == ["long_chau"]
    single = {k: v for k, v in doc.items() if k != "deployment"}
    assert pack_v2.tenant_bound_workflows(single, [wf]) == [(None, wf)]


def test_an_unbound_tenant_parameter_fails_the_loader():
    from services.runtime.workforce_seed import PackValidationError
    from services.runtime.workforce_seed.loader import _validate_document

    doc = _pack()
    del doc["deployment"]["tenant_params"]["fptshop"]["hr_maternity"]
    with pytest.raises(PackValidationError, match="hr_maternity"):
        _validate_document(doc, "<test>")


def test_the_pack_sync_waits_for_each_tenants_own_source_library_skill():
    """Review P0: the sync's dependency check reads each instance (bound), never the raw
    ``mcp_${tenant.*}`` id — that one names no library row and would wait forever."""
    from services.runtime.workforce_seed.pack_refs import tenant_skill_refs

    refs = tenant_skill_refs(_pack())
    assert set(refs) == {"fptshop", "long_chau"}
    assert not any("${tenant." in s for r in refs.values() for s, _ in r)
    fsh = ("mcp_ict_hr_maternity_get_maternity_leave_employees", "1.0.0")
    lc = ("mcp_lc_inside_hr_get_maternity_leave_employees", "1.0.0")
    assert fsh in refs["fptshop"] and fsh not in refs["long_chau"]
    assert lc in refs["long_chau"] and lc not in refs["fptshop"]


# ── R-2: the finisher binds each tenant before it checks the declared servers ──


def _finish_h6(overlay: dict, fragments: Path | None = None) -> dict:
    sys.path.insert(0, str(ROOT / "scripts"))
    import _pack_from_template_finish as fin
    import pack_from_template as cli
    from _pack_from_template_build import _level, load_library
    from _pack_from_template_source import CATALOG

    draft = json.loads((cli.DRAFT_DIR / f"{PACK_ID}.json").read_text("utf-8"))
    return fin.finish(draft, overlay, load_library(cli.PACK_DIR),
                      lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]), PACK_ID, fragments)


def _overlay() -> dict:
    return json.loads((ROOT / "services/runtime/workforce_seed/packs/authoring"
                       / f"{PACK_ID}.json").read_text("utf-8"))


def test_the_finisher_refuses_a_tenant_bound_to_no_library_definition():
    from _pack_from_template_finish import FinishError

    assert _finish_h6(_overlay())["deployment"]["tenant_params"]["fptshop"]["hr_inside"] \
        == "ict_inside_hr"
    overlay = _overlay()
    overlay["pack"]["tenant_params"]["fptshop"]["hr_maternity"] = "ict_inside_hr"
    with pytest.raises(FinishError, match="mcp_ict_inside_hr_get_maternity_leave_employees"):
        _finish_h6(overlay)


def test_the_finisher_refuses_a_tenant_source_on_an_undeclared_server(tmp_path):
    from _pack_from_template_finish import FinishError

    src = ROOT / "services/runtime/workforce_seed/packs/authoring/fragments"
    for path in src.glob("*.json"):
        doc = json.loads(path.read_text("utf-8"))
        doc["mcp_servers"] = [s for s in doc.get("mcp_servers") or []
                              if s["server_key"] != "ict-hr-long-leave"]
        (tmp_path / path.name).write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    with pytest.raises(FinishError, match="ict-hr-long-leave"):
        _finish_h6(_overlay(), tmp_path)


def test_a_bound_tenant_scope_must_be_that_tenants_own_parameter():
    """Review P2: judged on bound definitions, a shared tool's scope value must be the
    tenant's own ``tenant_params`` value and differ per tenant — a literal fails even when
    the workflow is scoped to one tenant."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_workflow import tenant_scope_findings

    key = ("$.workflows[0].step[s1]", "ssc.search_tickets", "company_code")
    params = {"fptshop": {"ssc_company": "FPTSHOP"}, "long_chau": {"ssc_company": "LONGCHAU"}}
    assert tenant_scope_findings({"fptshop": {key: "FPTSHOP"},
                                  "long_chau": {key: "LONGCHAU"}}, params) == []
    assert tenant_scope_findings({"fptshop": {key: "FPTSHOP"}}, params) == []
    for bad in ({"fptshop": {key: "FPTSHOP"}, "long_chau": {key: "FPTSHOP"}},
                {"fptshop": {key: "OTHER"}}, {"fptshop": {key: None}}):
        [finding] = tenant_scope_findings(bad, params)
        assert finding.check == "tenants" and "tenant scope" in finding.message
