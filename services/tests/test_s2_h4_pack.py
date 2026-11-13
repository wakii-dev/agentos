"""Factory S2 H4 "Kiểm soát dữ liệu lương / C&B" pack (pilot WF-HR-02, HO shared).

Pinned (red when the property is broken):
  * the finished pack lints clean (only ``rai`` may remain) and differs from the generator
    draft ONLY in author data; ``--finish --check`` reproduces it;
  * the C&B rule catalogue is the pack TABLE ``cb_adjustment_rules`` bound to
    ``row_rule_check@1.1.0`` ``rules`` — a changed catalogue is a data change (same code);
  * the generated report folds every finding (rule errors, in-file duplicates, the system
    comparison) — generator rule ``report_fold`` (S2-H4) — and nothing writes back;
  * the synthetic golden passes the B-golden scorer on the shared fake engine in BOTH
    tenants, the broken set exits ≠ 0, and the planted problems are found with
    recall ≥ 0.80 (spec R-8 HR "bắt lỗi file C&B") and precision 1.0;
  * PG: installs in fptshop + long_chau, publish refused until the owner's payroll
    credential is bound, then published.
"""
from __future__ import annotations

import copy
import json

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compile_workflows, install_libraries, publish,
    realm_roles, run_golden, seed_cli, set_header_names, workflow_row,
)

PACK_ID = "hr-h4-payroll-data-control"
PACK_FILE = f"{PACK_ID}.json"
WF = "wf_hr_02"
TENANTS = ("fptshop", "long_chau")
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
SYSTEM_CSV = ROOT / "services" / "tests" / "fixtures" / "s2" / "h4_payroll_system.csv"
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}
#: spec digital-worker-factory R-8 (HR): "bắt lỗi file C&B recall ≥ 0.80".
RECALL_MIN = 0.80
UNSEEABLE = "sai_gia_tri_khong_luat"  # a plausible wrong value: the approval reviews it


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _steps(pack: dict) -> list[dict]:
    return next(w for w in pack["workflows"] if w["id"] == WF)["definition"]["steps"]


# ── offline ──────────────────────────────────────────────────────────────────


def test_the_pack_lints_with_only_the_rai_item_left():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import pack_lint
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert {f.check for f in found} <= {"rai"}, [(f.check, f.message) for f in found]
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)


def test_only_author_data_differs_from_the_generator_draft():
    draft = json.loads((PACKS / "drafts" / PACK_FILE).read_text(encoding="utf-8"))
    for got, src in zip(_steps(_pack()), _steps(draft), strict=True):
        fixed = {k: v for k, v in src.items() if k not in AUTHOR_KEYS}
        assert {k: v for k, v in got.items() if k not in AUTHOR_KEYS} == fixed, got["id"]
    assert _pack()["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS)}


def test_the_report_folds_every_finding_and_nothing_writes_back():
    steps = {s["id"]: s for s in _steps(_pack())}
    # S2c: the comparison (every bucket) is cut to its findings before the fold
    assert steps["s05a_findings"]["inputs"] == {"rows": "${s04c_compare.reconciled}"}
    assert steps["s05b_fold"]["inputs"] == {"first": "${s02_evaluator.exceptions}",
                                            "second": "${s03_detect.duplicates}"}
    assert steps["s05c_fold"]["inputs"] == {"first": "${s05b_fold.rows}",
                                            "second": "${s05a_findings.exceptions}"}
    assert steps["s05d_report"]["inputs"] == {"rows": "${s05c_fold.rows}"}
    assert [s["allow_tools"] for s in _pack()["mcp_servers"]] == [["list_payroll_rows"]]
    approval = steps["s06_approval"]
    assert approval["depends_on"] == ["s05d_report"]
    assert approval["approver_role"] in set().union(*realm_roles().values())


def test_the_generator_folds_only_a_workflow_with_two_or_more_findings():
    """``report_fold`` (S2-H4): WF-HR-08's report follows ONE finding table (the comparison;
    continuity is not a finding output) — it keeps its single generated report step."""
    h6 = json.loads((PACKS / "drafts" / "hr-h6-social-insurance.json").read_text("utf-8"))
    wf08 = next(w for w in h6["workflows"] if w["id"] == "wf_hr_08")
    ids = [s["id"] for s in wf08["definition"]["steps"]]
    assert "s04_report" in ids and not [i for i in ids if i.endswith("_fold")]
    draft = json.loads((PACKS / "drafts" / PACK_FILE).read_text(encoding="utf-8"))
    assert [s["id"] for s in _steps(draft)][-5:] == ["s05a_findings", "s05b_fold", "s05c_fold",
                                                      "s05d_report", "s06_approval"]


def test_the_rule_catalogue_is_a_pack_table_bound_to_the_rule_check():
    from services.runtime.operations._rule_rows import fold_rule_rows

    step = next(s for s in _steps(_pack()) if s["id"] == "s02_evaluator")
    assert step["skill_ref"] == {"skill_id": "row_rule_check", "version": "1.1.0"}
    assert step["inputs"]["rules"] == "${table.cb_adjustment_rules}"
    (table,) = _pack()["tables"]
    folded = {c["id"] for c in fold_rule_rows(table["rows"])}
    assert folded == {"so_tien_am", "vuot_tran", "khoan_muc_sai", "sai_ky", "sai_dinh_dang_ma"}
    assert not folded & {c["id"] for c in step["params"]["checks"]}  # no id clash


# ── golden on the shared fake engine ─────────────────────────────────────────


@pytest.fixture
def payroll_store(monkeypatch):
    """The payroll mock's ref (``minio://mock/tenants/<t>/mcp/payroll/…``) in the test
    object store for both tenants — the platform reads it through the ONE gateway."""
    from services.api import config
    from services.infra import s3_client
    from services.tests._object_store_fixture import InMemoryS3

    body = SYSTEM_CSV.read_bytes()
    objects = {f"mock/tenants/{t}/mcp/payroll/2026-10-mock.csv": body for t in TENANTS}
    monkeypatch.setattr(s3_client, "get_s3_client", lambda: InMemoryS3(objects))
    monkeypatch.setattr(config, "get_s3_bucket", lambda: "mock")
    return objects


def _run(tmp_path, name: str, tenant: str, pack: dict | None = None):
    workflows = compile_workflows(pack or _pack(), tenant)
    return run_golden(GOLDEN / f"{name}.jsonl", tmp_path, workflows, tenant=tenant)


def _flags(record: dict) -> dict[str, set[str]]:
    """``{line: findings}`` the result file (the fold the report writes) lists."""
    rows = record["run"]["outputs"]["s05c_fold"]["rows"]
    rows = rows["records"] if isinstance(rows, dict) else rows
    out: dict[str, set[str]] = {}
    for r in rows:
        found = [c for c in str(r.get("check_id") or "").split("; ") if c]
        found += ["trung_he_thong"] if r.get("_match") == "match" else []
        if r.get("line") and found:
            out.setdefault(str(r["line"]), set()).update(found)
    return out


def _score(tmp_path) -> dict:
    from services.runtime.ai.eval.workflow_golden_data import load_golden

    cases = {c["id"]: c for c in load_golden(GOLDEN / f"{WF}.jsonl").cases}
    records = [json.loads(line) for line in
               (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    planted = hit = flagged = 0
    missed, false_flags, wrong_class = [], [], []
    for rec in records:
        truth, found = cases[rec["id"]]["planted"], _flags(rec)
        planted += len(truth)
        hit += len(set(truth) & set(found))
        flagged += len(found)
        missed += [(rec["id"], line, cls) for line, cls in truth.items() if line not in found]
        false_flags += [(rec["id"], line) for line in found if line not in truth]
        wrong_class += [(rec["id"], line) for line, cls in truth.items()
                        if line in found and cls not in found[line]]
    return {"recall": hit / planted, "precision": hit / max(1, flagged), "missed": missed,
            "false_flags": false_flags, "wrong_class": wrong_class}


@pytest.mark.parametrize("tenant", TENANTS)
def test_the_golden_passes_every_r8_gate_in_both_tenants(tmp_path, payroll_store, tenant):
    code, scores, _ = _run(tmp_path, WF, tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    assert scores["metrics"]["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path, payroll_store):
    code, scores, _ = _run(tmp_path, f"{WF}_broken", "fptshop")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_planted_problems_are_found_with_recall_and_precision(tmp_path, payroll_store):
    _run(tmp_path, WF, "fptshop")
    result = _score(tmp_path)
    assert result["recall"] >= RECALL_MIN, result
    assert result["precision"] == 1.0 and result["false_flags"] == [], result
    assert result["wrong_class"] == [], result  # each finding names the planted problem
    assert {cls for _, _, cls in result["missed"]} <= {UNSEEABLE}, result
    assert round(result["recall"], 3) == 0.882  # 15 / 17, pinned: a regression is visible


def test_a_changed_catalogue_is_a_data_change(tmp_path, payroll_store):
    """Raise the per-line ceiling in the TABLE only: the over-ceiling line is no longer
    flagged — same code, same definitions; the real catalogue replaces rows the same way."""
    pack = copy.deepcopy(_pack())
    (table,) = pack["tables"]
    for row in table["rows"]:
        if row["check_id"] == "vuot_tran":
            row["value"] = "100000000"
    _run(tmp_path, WF, "fptshop", pack)
    assert ("cb_mixed_file_planted_problems", "L-25", "vuot_tran") in _score(tmp_path)["missed"]


def test_without_the_rule_table_recall_drops_below_the_gate(tmp_path, payroll_store):
    """The table is load-bearing: unbound, only the field-presence checks run."""
    pack = copy.deepcopy(_pack())
    step = next(s for s in _steps(pack) if s["id"] == "s02_evaluator")
    del step["inputs"]["rules"]
    _run(tmp_path, WF, "fptshop", pack)
    assert _score(tmp_path)["recall"] < RECALL_MIN


# ── PG: install → publish refused → bind → published ────────────────────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def test_installs_in_both_tenants_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-table", "library-rules", "library-reconcile",
                       "library-payroll", "library-report"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0
    for tenant in TENANTS:
        wf_id = f"{WF}.{tenant}"
        assert workflow_row(pg_conn, wf_id)["status"] == "tested"
        with pytest.raises(PublishRefused) as exc:
            publish(pg_conn, wf_id, tenant, owner)
        pg_conn.rollback()
        assert exc.value.reason == "mcp_credential"
        set_header_names(pg_conn, tenant, ["payroll"])
        assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                      owner=owner) == 1
        publish(pg_conn, wf_id, tenant, owner)
        row = workflow_row(pg_conn, wf_id)
        assert row["status"] == "published"
        definition = row["version_def"] or row["definition_json"]
        definition = json.loads(definition) if isinstance(definition, str) else definition
        rule_step = next(s for s in definition["steps"] if s["id"] == "s02_evaluator")
        assert [t["name"] for t in rule_step["config"]["tables"]] == ["cb_adjustment_rules"]
        assert rule_step["inputs"]["rules"][0]["check_id"] == "so_tien_am"  # bound rows
    assert seed_cli(["--pack", PACK_ID]) == 0  # idempotent re-seed keeps it published
    assert {workflow_row(pg_conn, f"{WF}.{t}")["status"] for t in TENANTS} == {"published"}


def test_the_runner_uploads_the_file_input_like_the_portal(tmp_path, payroll_store):
    """D-5: the golden's inline rows go through the Portal's upload door (``POST
    /v2/setup/uploads``) and the run starts with the returned key — never inline rows."""
    from services.runtime.ai.eval.workflow_golden_data import load_golden

    code, _, engine = _run(tmp_path, WF, "fptshop")
    assert code == 0
    with_file = [c for c in load_golden(GOLDEN / f"{WF}.jsonl").cases
                 if isinstance(c["trigger"]["inputs"].get("file"), list)]
    assert with_file and len(engine.uploads) == len(with_file)
    assert all(k.startswith("tenants/fptshop/uploads/") for k in engine.uploads)
