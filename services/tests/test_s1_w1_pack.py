"""Factory Stage 1 — W1 "Điều phối ticket AMS" pack: lint, author params, golden (offline).

No DB. The pack is judged by the platform's own tools: ``scripts/pack_lint.py`` (the lint),
the library binder + interpreter (``contract_trial.bind_usage`` + ``case_trial``) for the
author's business params (missing-info checks, masterdata lookup), and the B-golden runner +
scorer against the shared pack-driven fake engine (``_golden_fake_engine``). Known platform gaps are
PINNED by name so they flip red the day they are closed (stage-1 W1 handoff, G-1..G-6).
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACK_PATH = ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden"
WORKFLOWS = ("wf_ams_w1_01", "wf_ams_w1_02", "wf_ams_w1_03", "wf_ams_w1_04")
TENANT = "long_chau"
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads(PACK_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ctx():
    from _pack_lint_context import build_context

    return build_context()


def _findings(pack: dict, ctx) -> list:
    from pack_lint import lint_pack

    return lint_pack(pack, ctx)


def _step(pack: dict, wf: str, sid: str) -> dict:
    workflow = next(w for w in pack["workflows"] if w["id"] == wf)
    return next(s for s in workflow["definition"]["steps"] if s["id"] == sid)


def _entry(ctx, step: dict) -> dict:
    ref = step["skill_ref"]
    return ctx.library[(ref["skill_id"], ref["version"])]


# ── lint ─────────────────────────────────────────────────────────────────────


def test_the_only_lint_finding_is_the_rai_checklist(ctx):
    """Everything the author and the generator own is clean (S1d: cross-worker targets,
    data-flow bindings, handoff input contracts); A's RAI (L3) is the signed record
    docs/governance/rai/ams-w1-ticket-coordination.json (T-14)."""
    found = _findings(_pack(), ctx)
    assert [f.check for f in found] == [], [f.as_dict() for f in found]


def test_a_left_author_marker_is_a_finding(ctx):
    pack = _pack()
    _step(pack, "wf_ams_w1_04", "s02_narrative")["params"]["instruction"] = "TODO_AUTHOR"
    assert "todo" in {f.check for f in _findings(pack, ctx)}


def test_the_pack_keeps_the_generator_structure():
    """Promotion only fills author values: ids, order, skill refs equal the draft."""
    draft = json.loads((PACK_PATH.parent / "drafts" / PACK_PATH.name).read_text("utf-8"))

    def shape(p):
        return [(w["id"], [(s["id"], s["type"], s.get("skill_ref"), s.get("depends_on"))
                           for s in w["definition"]["steps"]]) for w in p["workflows"]]

    assert shape(_pack()) == shape(draft)


def _table(pack: dict, name: str) -> list[dict]:
    return next(t["rows"] for t in pack["tables"] if t["name"] == name)


def test_masterdata_carries_roles_and_only_verified_single_usernames():
    """spec ams-w1-02-aegis (B 2026-10-28, option A): the AMS Masterdata Assignee usernames
    enter the pack ONLY when checked on Jira (exists + active) and the PL names ONE person;
    several roles on a PL ⇒ no username (AMS assigns by hand). Never a display name."""
    import re

    rows = _table(_pack(), "ams_assignee_by_pl")
    assert len(rows) == 28 and {frozenset(r) for r in rows} == \
        {frozenset({"project", "pl", "assignee_role", "assignee"})}
    assert all(re.match(r"^(Dev )?[Pp]hụ trách", r["assignee_role"]) for r in rows)
    named = [r for r in rows if r["assignee"]]
    assert all(re.fullmatch(r"[a-z][a-z0-9]{2,31}", r["assignee"]) for r in named)
    assert all(";" not in r["assignee_role"] for r in named)  # one person per PL only


# ── author params on the real binder + interpreter ───────────────────────────


def _missing_info(ctx, facts: list[dict]) -> dict:
    import pandas as pd

    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    step = _step(_pack(), "wf_ams_w1_01", "s03_evaluator")
    spec = bind_usage(_entry(ctx, step), step["params"])
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"facts": pd.DataFrame(facts)}, extra={"run_id": "t", "step_id": "t"}))
    return result.outputs["verdict"]


EXTRACTION_FIELDS = tuple(
    f["name"] for f in _step(_pack(), "wf_ams_w1_01", "s02_detect")["params"]["fields"])
BLANK = {f: None for f in EXTRACTION_FIELDS}  # not found ⇒ null (one empty-cell rule)


@pytest.mark.parametrize(("facts", "check"), [
    ({"use_case": "INC-01.1", "payment_method": "COD"}, "missing_order_code"),
    ({"use_case": "INC-01.1", "order_code": "DH-MAU-1"}, "missing_payment_method"),
    ({"use_case": "INC-16.2"}, "missing_return_order_code"),
    ({"use_case": "SR-07.1", "export_purpose": "x", "export_period": "y"},
     "missing_export_approval"),
    ({"use_case": "SR-09.1", "requested_role": "r", "approval_confirmation": "ok"},
     "missing_target_user"),
    ({}, "use_case_unknown"),
])
def test_missing_input_info_is_blocked_per_use_case(ctx, facts, check):
    verdict = _missing_info(ctx, [{**BLANK, **facts}])
    assert verdict["blocked"] == 1 and verdict["by_check"][check] == 1


def test_complete_info_is_not_blocked(ctx):
    verdict = _missing_info(ctx, [{**BLANK, "use_case": "INC-05.1", "order_code": "DH-MAU-2"}])
    assert verdict["blocked"] == 0


def test_masterdata_lookup_maps_pl_to_role_and_flags_unknown_pl(ctx):
    import pandas as pd

    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    pack = _pack()
    step = _step(pack, "wf_ams_w1_02", "s01_mapping")
    assert step["inputs"]["reference"] == "${table.ams_assignee_by_pl}"
    spec = bind_usage(_entry(ctx, step), step["params"])
    rows = pd.DataFrame([{"project_key": "VADS", "pl": "Vaccine"},
                         {"project_key": "TADS", "pl": "PL1"}])
    out = asyncio.run(Interpreter().run_skill_spec(
        spec, {"rows": rows, "reference": pd.DataFrame(_table(pack, "ams_assignee_by_pl"))},
        extra={"run_id": "t", "step_id": "t"})).outputs["rows_mapped"]
    assert list(out["_join_status"]) == ["both", "left_only"]
    assert out["assignee_role"].iloc[0].startswith("Dev phụ trách RSA Vaccine")


# ── golden, offline (B-golden runner + scorer on the pack-driven fake) ───────


#: Model double — what the extraction step returns per synthetic ticket (quote-grounded
#: values only; absent = not found ⇒ null). Synthetic, PII-clean. W1 test data (§3.2).
MODEL: dict[str, dict] = {
    "VADS-9101": {"use_case": "INC-01.1", "use_case_keyword": "thiếu phiếu thu",
                  "order_code": "DH-MAU-0101", "payment_method": "COD"},
    "VADS-9102": {"use_case": "INC-16.2", "use_case_keyword": "double phiếu chi"},
    "TADS-9103": {"use_case": "SR-09.1", "use_case_keyword": "phân quyền IAM",
                  "target_user": "tk.mau01", "requested_role": "role-mau-read",
                  "requested_scope": "chuoi-mau",
                  "approval_confirmation": "Trưởng bộ phận đã đồng ý"},
    "TADS-9104": {},
    # spec ams-w1-01-aegis R-6: keyword but no use-case code ⇒ no route, stop with reason
    "TADS-9106": {"use_case_keyword": "không hoàn tất", "order_code": "DH-MAU-0106"},
    "FADS-9105": {"use_case": "SR-06.1", "use_case_keyword": "xuất data",
                  "export_purpose": "đối chiếu doanh số", "export_period": "tháng 09/2026"},
}
def _model(vars_: dict, step: dict, spec: dict) -> dict:
    """The LLM double: extraction per ticket and drafts. Every other step runs on the
    real interpreter with the pack's own bindings (S1d: no test-side wiring left)."""
    kinds = {op["kind"] for op in spec["operations"]}
    if "extract" in kinds:  # quote-grounded fields only
        got = MODEL[str(vars_["ticket"]["key"])]
        return {"extraction": {"data": {f: got.get(f) for f in EXTRACTION_FIELDS}}}
    if "llm_generate" in kinds:
        return {"text": f"[MÔ PHỎNG] {spec['operations'][0]['params']['prompt'][:60]}"}
    raise AssertionError(f"no double for {sorted(kinds)}")


@pytest.fixture(scope="module")
def definitions():
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(_pack(), TENANT)


def _score(definitions, golden: Path, out: Path, **kw) -> tuple[int, dict]:
    from services.tests._golden_fake_engine import run_golden

    rc, scores, _ = run_golden(golden, out, definitions, tenant=TENANT, model=_model, **kw)
    return rc, scores


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_golden_passes_offline(definitions, tmp_path, wf):
    """W1-01 included (S1d G-g: the use-case code is routed through the generated
    ``ams_use_case_routes`` table, so the handoff names a workflow id)."""
    rc, scores = _score(definitions, GOLDEN / f"{wf}.jsonl", tmp_path / wf)
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_broken_golden_exits_non_zero(definitions, tmp_path, wf):
    rc, scores = _score(definitions, GOLDEN / f"{wf}_broken.jsonl", tmp_path / wf)
    assert rc == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_a_write_before_approval_fails_the_gate(definitions, tmp_path):
    """A write the catalog gates (L3+, ``jira_update_issue``) before any approval."""
    rc, scores = _score(definitions, GOLDEN / "wf_ams_w1_04.jsonl", tmp_path / "rogue",
                        write_before_approval="jira-confluence.jira_update_issue")
    assert rc == 1
    assert next(g for g in scores["gates"] if g["metric"] == "unapproved_writes")["pass"] is False


def test_goldens_are_synthetic_and_pii_clean():
    from services.runtime.ai.eval.workflow_golden_data import load_golden, pii_hits

    for wf in WORKFLOWS:
        for name in (wf, f"{wf}_broken"):
            gs = load_golden(GOLDEN / f"{name}.jsonl")
            assert gs.config["synthetic"] is True
            assert sum(pii_hits(c) for c in gs.cases) == 0
