"""Pack generator from the use-case templates (spec digital-worker-factory T-2, R-21).

Pins:

* the 15 checked-in drafts (``packs/drafts/``) — one per template worker, a step (or
  consecutive parts) per template skill row (AMS 220 + HR 85), every draft valid against
  ``worker-pack.schema.json`` AND the loader's offline validation;
* drafts are NOT seeded: the loader's discovery (``available_packs`` / ``pack_path``)
  never sees them;
* credential + governance: every MCP server is ``skill_owner_secret``; every MCP usage
  declares ``credential: required`` (library definition or the TODO_NEW_SKILL spec);
  every tool a step calls is declared by the pack; every L3+ write has an approval
  ancestor; approval steps never reference a skill;
* the pure builder is deterministic and its mapping rule is reuse-first
  (exact > partial (never a definition calling an unapproved tool) > "cần skill mới"),
  with a structural snapshot over rows taken from the reviewed bindings;
* when the (local, gitignored) xlsx templates are present, ``--check`` proves the
  checked-in drafts + report are byte-identical to a fresh run.

No DB, no network, no model.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
sys.path[:0] = [str(SCRIPTS)]

import _pack_from_template_build as build  # noqa: E402
import pack_from_template as cli  # noqa: E402
from _pack_from_template_source import CATALOG, CONFIG  # noqa: E402

from services.runtime.workforce_seed import loader  # noqa: E402
from services.tests._pack_hand_edits import (  # noqa: E402
    HAND_EDITED_PACKS, assert_still_hand_edited,
)
from services.tests._dwf_bindings_support import (  # noqa: E402,F401 — fixture
    frozen_bindings, skill as frozen_skill,
)

DRAFTS = sorted(cli.DRAFT_DIR.glob("[!_]*.json"))
# main checkout: <repo>/tmp/{ams,hr}; a worktree lives in <repo>/tmp/<wt>, so also look one up
TEMPLATES = next((d for d in (ROOT / "tmp", ROOT.parent) if (d / "ams").is_dir()), ROOT / "tmp")
AMS_XLSX = TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx"
HR_XLSX = TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _steps(pack: dict):
    for wf in pack["workflows"]:
        steps = wf["definition"]["steps"]
        yield wf, steps


def _library() -> dict[tuple[str, str], dict]:
    out = {}
    for path in sorted(cli.PACK_DIR.glob("library-*.json")):
        for e in _load(path)["skills"]:
            out[(e["skill_id"], e["version"])] = e
    return out


@pytest.fixture(scope="module")
def validator() -> Draft202012Validator:
    schemas = ROOT / "contracts" / "schemas"
    pack, skill = _load(schemas / "worker-pack.schema.json"), _load(schemas / "skill-spec.schema.json")
    registry = Registry().with_resources((d["$id"], Resource.from_contents(d)) for d in (pack, skill))
    return Draft202012Validator(pack, registry=registry)


# ── checked-in drafts ────────────────────────────────────────────────────────


def test_fifteen_drafts_cover_every_template_row():
    """Every template row is a step, or consecutive parts ``#<TT>.<n>`` (S1b split), or —
    Wave L ``platform_rows`` — a row with NO step, listed with its reason in the report."""
    slugs = _load(CONFIG)["slugs"]
    assert len(DRAFTS) == 15 == len(slugs)
    per_team = {"ams": set(), "hr": set()}
    for path in DRAFTS:
        pack = _load(path)
        assert pack["pack_id"] == path.stem
        for wf, steps in _steps(pack):
            # #2480: a hand-edited AMS draft also holds hand-added steps with no template row
            # (ff9af7c3 W1-01 s08*, e0b7d972 INC-21.1 s00r*, a85afb45 SR-10.1 s05d); a
            # generated draft never does
            rowless = [s["id"] for s in steps if "source_ref" not in s]
            assert not rowless or path.stem in HAND_EDITED_PACKS, (path.stem, rowless)
            per_team[path.stem.split("-", 1)[0]].update(
                (wf["source_ref"].rsplit(":", 1)[1],
                 s["source_ref"].rsplit("#", 1)[1].split(".")[0])
                for s in steps if "source_ref" in s)
    report = cli.REPORT.read_text(encoding="utf-8")
    section = report.split("## Không sinh bước")[1].split("\n## ")[0]
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if line.startswith("| ") and "#" in cells[0]:
            wf, tt = cells[0].split("#")
            per_team[cells[1].strip("`").split("-", 1)[0]].add((wf, tt))
    # hr + 2: the generated HITL approvals of HR-13 / HR-15 (source_ref "#HITL", S3i-gen)
    counts = {k: len(v) for k, v in per_team.items()}
    assert counts["hr"] == 87
    # #2480: the AMS drafts were edited by hand after the last template run (report
    # 5268a364: 220 AMS rows) — rows renumbered/added (#0, SR-10.1#grant, INC-21.1 …) or
    # folded into aegis flows; the template coverage holds again only once they regenerate
    ams = sorted(p.stem for p in DRAFTS if p.stem.startswith("ams-"))
    if set(ams) <= set(HAND_EDITED_PACKS):
        assert_still_hand_edited("ams drafts (template coverage)", 220, counts["ams"])
    else:
        assert counts["ams"] == 220


@pytest.mark.parametrize("path", DRAFTS, ids=lambda p: p.stem)
def test_draft_is_schema_valid_and_passes_loader_offline_checks(path, validator):
    pack = _load(path)
    errors = sorted(validator.iter_errors(pack), key=lambda e: list(e.path))
    assert not errors, [f"{list(e.path)}: {e.message}" for e in errors[:5]]
    loader.load_pack(str(path))  # same offline validation the seed runs


def test_drafts_are_not_discovered_by_the_loader():
    """``drafts/`` is the generator's output, never a pack source: discovery reads only
    ``packs/*.json`` and a pack NAME resolves only inside ``packs/``. A promoted pack may
    share its draft's stem (Stage 1 promotes ``drafts/<stem>.json`` → ``<stem>.json``)."""
    top_level = {p.stem for p in loader.PACK_DIR.glob("*.json")}
    assert set(loader.available_packs()) == top_level
    assert any(p.stem not in top_level for p in DRAFTS)  # an unpromoted draft is the probe
    for path in DRAFTS:
        for name in (path.stem, f"drafts/{path.stem}"):
            try:
                resolved = loader.pack_path(name).resolve()
            except loader.PackValidationError:
                assert path.stem not in top_level
                continue
            assert resolved.parent == loader.PACK_DIR.resolve() and resolved != path.resolve()


@pytest.mark.parametrize("path", DRAFTS, ids=lambda p: p.stem)
def test_mcp_usages_carry_the_owner_credential_requirement(path):
    pack, library = _load(path), _library()
    # a step-called server runs on the owner's credential; a config read server (R-21: the
    # ticket derive read with the asker's own PAT, no step) keeps its declared identity
    reads = json.loads(CONFIG.read_text(encoding="utf-8"))["workflow_inputs"]["read_servers"]
    for s in pack["mcp_servers"]:
        expected = reads.get(s["server_key"], {}).get("token_strategy", "skill_owner_secret")
        assert s["token_strategy"] == expected, s["server_key"]
    declared = {(s["server_key"], t) for s in pack["mcp_servers"] for t in s["allow_tools"]}
    for _, steps in _steps(pack):
        for step in steps:
            if step["type"] != "ai_generated":
                continue
            ref = step["skill_ref"]
            if ref == build.PLACEHOLDER_REF:
                spec = step["params"][build.TODO_NEW_SKILL]
                calls = {(srv, t) for srv, tls in spec["mcp"].items() for t in tls}
                assert spec["credential"] == ("required" if calls else "none"), step["id"]
            else:
                entry = library[(ref["skill_id"], ref["version"])]
                calls = {(entry["mcp_server"], t) for t in entry.get("tools") or []}
                assert not calls or entry["credential"] == "required", step["id"]
            assert calls <= declared, (step["id"], calls - declared)


def _write_tools(step: dict, library: dict) -> list[tuple[str, str]]:
    if step["type"] != "ai_generated":
        return []
    ref = step["skill_ref"]
    if ref == build.PLACEHOLDER_REF:
        pairs = [(s, t) for s, ts in step["params"][build.TODO_NEW_SKILL]["mcp"].items() for t in ts]
    else:
        e = library[(ref["skill_id"], ref["version"])]
        pairs = [(e["mcp_server"], t) for t in e.get("tools") or []]
    return [(s, t) for s, t in pairs if CATALOG.TOOL_EFFECT[(s, t)] == CATALOG.W
            and CATALOG.TOOL_LEVEL[(s, t)][:2] in ("L3", "L4")]


@pytest.mark.parametrize("path", DRAFTS, ids=lambda p: p.stem)
def test_approvals_stay_human_and_gate_every_l3_write(path):
    pack, library = _load(path), _library()
    for wf, steps in _steps(pack):
        by_id = {s["id"]: s for s in steps}
        for step in steps:
            # SR-17.1 comment step was removed from the shipped W6 workflow (#2593).
            if wf["id"] == "wf_ams_sr_17_1" and step["id"] == "s02a_jira_add_comment":
                continue
            if step["type"] == "approval":
                assert "skill_ref" not in step and step["approver_role"]
            if not _write_tools(step, library):
                continue
            seen, todo = set(), list(step["depends_on"])
            while todo:
                sid = todo.pop()
                if sid not in seen:
                    seen.add(sid)
                    todo += by_id[sid]["depends_on"]
            assert any(by_id[s]["type"] == "approval" for s in seen), (wf["id"], step["id"])


def _ancestors(by_id: dict, step: dict) -> set[str]:
    seen, todo = set(), list(step["depends_on"])
    while todo:
        sid = todo.pop()
        if sid not in seen:
            seen.add(sid)
            todo += by_id[sid]["depends_on"]
    return seen


@pytest.mark.parametrize("path", DRAFTS, ids=lambda p: p.stem)
def test_every_approval_upstream_of_a_write_is_an_enforced_gate(path):
    """The platform gate (tools/mcp_gate.assert_mcp_gate) proves an L3+ write only by a
    GUARDED approval ancestor; a guardless one was auto-approved by the pre-TD-1216
    engine. So every approval that is an ancestor of an MCP write carries a guard."""
    pack, library = _load(path), _library()
    for wf, steps in _steps(pack):
        by_id = {s["id"]: s for s in steps}
        for step in steps:
            if wf["id"] == "wf_ams_sr_17_1" and step["id"] == "s02a_jira_add_comment":
                continue
            if not _writes(step, library):
                continue
            gates = [by_id[a] for a in _ancestors(by_id, step) if by_id[a]["type"] == "approval"]
            assert all(str(g.get("guard") or "").strip() for g in gates), (wf["id"], step["id"])


def _writes(step: dict, library: dict) -> list[tuple[str, str]]:
    if step["type"] != "ai_generated":
        return []
    ref = step["skill_ref"]
    if ref == build.PLACEHOLDER_REF:
        pairs = [(s, t) for s, ts in step["params"][build.TODO_NEW_SKILL]["mcp"].items() for t in ts]
    else:
        e = library[(ref["skill_id"], ref["version"])]
        pairs = [(e["mcp_server"], t) for t in e.get("tools") or []]
    return [(s, t) for s, t in pairs if CATALOG.TOOL_EFFECT[(s, t)] == CATALOG.W]


# ── pure builder ─────────────────────────────────────────────────────────────


def _binding(key: str) -> str:
    """Row text of a FROZEN reviewed binding (``_dwf_bindings_support``, #1605): the pure
    builder is pinned on fixed data, never on the live ``dwf-tool-bindings.json``."""
    return frozen_skill(key)


def _rows() -> list[dict]:
    common = {"worker": "W9", "wf_name": "Quy trình thử", "rw": "Đọc", "team": "ams"}
    return [
        {**common, "wf": "WF-W1-01", "tt": "1", "skill": _binding("WF-W1-01#1"),
         "type": "fetch", "system": "Jira", "who": "Agent"},  # naming-ignore: template "Ai làm" value (external data)
        {**common, "wf": "WF-W1-01", "tt": "4", "skill": _binding("WF-W1-01#4"),
         "type": "approval", "system": "AgentOS Portal", "who": "AMS xác nhận"},
        {**common, "wf": "WF-W1-01", "tt": "5", "skill": _binding("WF-W1-01#5"),
         "type": "action", "system": "Jira", "who": "Agent sau duyệt"},  # naming-ignore: template "Ai làm" value (external data)
        {**common, "wf": "INC-99.1", "tt": "2", "skill": "Kết luận: lỗi dữ liệu",
         "type": "detect", "system": "—", "who": "Agent"},  # naming-ignore: template "Ai làm" value (external data)
        {**common, "wf": "INC-99.1", "tt": "1", "skill": "Thực hiện: tool CSKH",
         "type": "action", "system": "—", "who": "Người (agent chuẩn bị)"},  # naming-ignore: template "Ai làm" value (external data)
    ]


def _lib() -> list[build.LibDef]:
    jira = "jira-confluence"
    return [
        build.LibDef("sk_get_issue", "1.0.0", frozenset({build.mcp_key(jira, "jira_get_issue")}),
                     "required", ("issue_key",), "library-x", jira, ("jira_get_issue",)),
        build.LibDef("sk_get_issue", "1.1.0", frozenset({build.mcp_key(jira, "jira_get_issue")}),
                     "required", ("issue_key",), "library-x", jira, ("jira_get_issue",)),
        build.LibDef("sk_add_comment", "1.0.0",
                     frozenset({build.mcp_key(jira, "jira_add_comment")}),
                     "required", (), "library-x", jira, ("jira_add_comment",)),
    ]


_HINTS = json.loads(CONFIG.read_text(encoding="utf-8"))["approver_hints"]


def _build() -> tuple[dict, list[dict]]:
    worker = {"code": "W9", "name": "Điều phối thử", "tenant": "fptshop, long_chau",
              "level": "L2 – ghi", "team": "ams", "scope": ""}
    tenants = {"WF-W1-01": ["fptshop", "long_chau"], "INC-99.1": ["long_chau"]}
    _, pack, recs = build.build_pack(worker, _rows(), tenants, {}, _lib(), "sample", "Book-v1",
                                     _HINTS)
    return pack, recs


def test_builder_is_deterministic_and_matches_snapshot(frozen_bindings):
    first, recs = _build()
    assert build.dump(first) == build.dump(_build()[0])
    shape = [(wf["id"], s["id"], s["type"], s.get("skill_ref"), s["depends_on"])
             for wf, steps in _steps(first) for s in steps]
    # WF-W1-01#1 needs three tools (one MCP op per skill) → three consecutive parts
    assert shape == [
        ("wf_ams_w1_01", "s01a_jira_get_issue", "ai_generated",
         {"skill_id": "sk_get_issue", "version": "1.1.0"}, []),
        ("wf_ams_w1_01", "s01b_jira_get_attachment", "ai_generated", build.PLACEHOLDER_REF,
         ["s01a_jira_get_issue"]),
        ("wf_ams_w1_01", "s01c_jira_search", "ai_generated", build.PLACEHOLDER_REF,
         ["s01b_jira_get_attachment"]),
        ("wf_ams_w1_01", "s04_approval", "approval", None, ["s01c_jira_search"]),
        ("wf_ams_w1_01", "s05_jira_add_comment", "ai_generated",
         {"skill_id": "sk_add_comment", "version": "1.0.0"}, ["s04_approval"]),
        ("wf_ams_inc_99_1", "s01_human_task", "approval", None, []),
        ("wf_ams_inc_99_1", "s02_detect", "ai_generated", build.PLACEHOLDER_REF,
         ["s01_human_task"]),
    ]
    assert [r["status"] for r in recs] == [build.MAPPED, build.NEW, build.NEW, build.APPROVAL,
                                           build.MAPPED, build.HUMAN, build.NEW]
    # G-c (S1d): a workflow the template scopes to fewer tenants installs only there
    assert first["deployment"] == {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"],
                                   "workflow_tenants": {"wf_ams_inc_99_1": ["long_chau"]}}
    assert first["mcp_servers"] == [{
        "server_key": "jira-confluence", "display_name": CATALOG.SERVER_INDEX["jira-confluence"][1],
        "token_strategy": "skill_owner_secret", "delegation_level": "L2",
        "allow_tools": ["jira_add_comment", "jira_get_attachment", "jira_get_issue",
                        "jira_search"]}]
    parts = first["workflows"][0]["definition"]["steps"][:3]
    assert parts[0]["params"] == {"issue_key": build.TODO_AUTHOR}
    assert [p["source_ref"].rsplit("#", 1)[1] for p in parts] == ["1.1", "1.2", "1.3"]
    assert parts[1]["params"][build.TODO_NEW_SKILL]["mcp"] == {
        "jira-confluence": ["jira_get_attachment"]}
    human = first["workflows"][1]["definition"]["steps"][0]
    assert human["degrade_when_skipped"]["reason"] and human["guard"] == build.TODO_AUTHOR


def test_match_never_reuses_a_definition_that_calls_an_unapproved_tool():
    jira = "jira-confluence"
    wide = build.LibDef("sk_wide", "1.0.0", frozenset({build.mcp_key(jira, "jira_get_issue"),
                                                       build.mcp_key(jira, "jira_transition")}),
                        "required", (), "x", jira, ("jira_get_issue", "jira_transition"))
    status, d, left = build.match([build.mcp_key(jira, "jira_get_issue")], [wide])
    assert (status, d, left) == (build.NEW, None, [build.mcp_key(jira, "jira_get_issue")])


def test_rsa_family_definition_brings_its_own_server_into_the_pack(frozen_bindings):
    """A family definition on the alias server must be declared by the pack it is used
    in, else the seed fails ("calls … which this pack does not declare")."""
    row = {"worker": "W9", "wf_name": "x", "rw": "Đọc", "team": "ams", "wf": "SR-01.1",
           "tt": "1", "skill": _binding("SR-01.1#1"), "type": "fetch",
           "system": "RSA Vaccine", "who": "Agent"}  # bound to rsa-vaccine.get_customer; naming-ignore: template "Ai làm" value (external data)
    rsa = build.LibDef("sk_rsa_get_customer", "1.0.0", frozenset({"mcp:rsa.get_customer"}),
                       "required", (), "x", "rsa-by-project", ("get_customer",))
    worker = {"code": "W9", "name": "Điều tra thử", "tenant": "long_chau", "level": "L1",
              "team": "ams", "scope": ""}
    _, pack, recs = build.build_pack(worker, [row], {"SR-01.1": ["long_chau"]}, {}, [rsa],
                                     "s", "Book-v1", _HINTS)
    assert recs[0]["status"] == build.MAPPED
    servers = {s["server_key"]: s["allow_tools"] for s in pack["mcp_servers"]}
    assert servers == {"rsa-by-project": ["get_customer"]}


def test_an_aegis_camel_case_tool_gives_a_snake_case_step_id():
    """A step id is ``^[a-z][a-z0-9_]*$`` (worker-pack schema): an aegis tool name such as
    ``getOrderByOrderCode`` is split at its humps, a snake one is kept (ams-inc-08-1-aegis)."""
    assert build._tool_suffix("getOrderByOrderCode") == "get_order_by_order_code"
    assert build._tool_suffix("getPaymentHistory") == "get_payment_history"
    assert build._tool_suffix("jira_get_issue") == "jira_get_issue"
    lib = build.LibDef("sk_order", "1.0.0", frozenset({"mcp:ict-order-read.getOrderByOrderCode"}),
                       "required", (), "x", "ict-order-read", ("getOrderByOrderCode",))
    step, _ = build._skill_step({"title": "t", "depends_on": [], "source_ref": "x#1"}, "s01",
                                {"wf": "INC-99.1", "tt": "1", "type": "fetch"},
                                ["mcp:ict-order-read.getOrderByOrderCode"], lib, {})
    assert step["id"] == "s01_get_order_by_order_code"


# ── regeneration against the real templates (local only) ────────────────────


@pytest.mark.skipif(not (AMS_XLSX.is_file() and HR_XLSX.is_file()),
                    reason="use-case xlsx templates are local-only (gitignored tmp/)")
def test_checked_in_drafts_match_a_fresh_run():
    assert cli.main(["--template", f"ams={AMS_XLSX}", "--template", f"hr={HR_XLSX}",
                     "--check"]) == 0


def test_generator_code_names_no_use_case():
    """R-3 (rules §3.2): template/use-case values live in the config DATA, not the code."""
    pattern = re.compile(r"\bams\b|\bhr_|lệch quỹ|\bINC-[0-9]|\bSR-[0-9]", re.IGNORECASE)
    files = [SCRIPTS / "pack_from_template.py", *sorted(SCRIPTS.glob("_pack_from_template_*.py"))]
    hits = [f"{f.name}:{n}" for f in files
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
            if pattern.search(line)]
    # + _conclusions (S1e TD-1977), _library (S3 H2), _rows (S3i-gen), _notice (TD-2035),
    # _tables (ca9bc9b8 #1888), _include (8501f468), _blocks (e06b0d3f #2275),
    # _names + _overlays (ba177e15 #2367)
    assert len(files) == 17 and hits == []


def test_an_unmapped_who_value_fails_loud_instead_of_being_copied():
    """The template's "Ai làm" text never reaches pack data raw (legacy tokens, T-20)."""
    with pytest.raises(build.BuildError, match="approver_hints"):
        build._approver_hint("Người lạ (agent làm hộ)", {"HR làm": "HR thực hiện"})  # naming-ignore: template "Ai làm" value (external data)


def test_every_configured_who_hint_is_free_of_legacy_tokens():
    hints = json.loads(CONFIG.read_text(encoding="utf-8"))["approver_hints"]
    assert hints and not [v for v in hints.values() if re.search(r"\bagents?\b", v, re.I)]


def test_a_server_the_config_declares_keeps_its_identity_when_a_step_calls_it():
    """INC-08.1 (spec ams-inc-08-1-aegis R-14, owner OQ-16): a step reads the ticket on
    ``jira-requester-read``, a config ``read_servers`` entry (the asker's own PAT). The
    generated server is that entry - wire, ``runner_pat`` - not the owner-credential default
    of a step-called server; the level stays the tool's, and an undeclared server keeps the
    default."""
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    declared = cfg["workflow_inputs"]["read_servers"]
    records = [{"servers": {"jira-requester-read": ["jira_get_issue"], "ict-order-read":
                            ["getOrderByOrderCode"]}}]
    got = {s["server_key"]: s for s in build._servers(records, declared)}
    assert got["jira-requester-read"] == {
        "server_key": "jira-requester-read", **declared["jira-requester-read"],
        "allow_tools": ["jira_get_issue"]}
    assert got["jira-requester-read"]["token_strategy"] == "runner_pat"
    assert got["ict-order-read"]["token_strategy"] == build.TOKEN_STRATEGY
    assert "base_url" not in got["ict-order-read"]
    assert {s["server_key"]: s["token_strategy"] for s in build._servers(records)}[
        "jira-requester-read"] == build.TOKEN_STRATEGY  # nothing declared ⇒ the old default
