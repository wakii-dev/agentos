"""P6a (teams-wizard-coherence) — the LLM-style PERSONAL display-name layer.

After P2b every skill was named by its ROLE (``resolve_persona`` → "An Đối Soát", "An
Chuẩn Hoá"). That COLLIDED when a team had two same-role skills (R-6 uniqueness) and lost
the personal-teammate feel. P6a restores the personal display name (An Hải, An Linh, …) but
makes it CONSISTENT: deterministic, stable, unique per team — NO LLM (a curated given-name
pool + a stable hash IS the consistency). The role/Tổ survives as the skill's ``skill_type``
(the FE maps skill_type → Tổ badge + lineage), so the role bridge is unchanged.

Proves:
  1. The naming SoT ``assign_team_display_names`` gives a list of specs unique personal
     "An <given>" names, keyed on the STABLE skill_id (deterministic), skipping collisions
     so TWO same-skill_type skills get TWO DISTINCT names (the old R-6 collision is gone),
     and never touches ``skill_type``.
  2. BOTH composers (intake ``build_from_mapped`` + classic ``compose_team_from_analysis``)
     emit every skill with a UNIQUE personal name; the reconcile is no longer "An Đối Soát"
     (role) but a personal name whose ROLE lives on ``skill_type == 'reconcile'``.
  3. SAME skill_id → SAME name across a re-build (stable across re-render/re-propose).
  4. The graph node label + the Đặc tả spec name agree (boundary shape: node.data.label ==
     spec.name == step.title) so the 3 wizard steps show ONE name.

All deterministic; the intake/classic builds are pure (no DB).
"""
from __future__ import annotations

import re

from services.runtime.ai.skill_labels import (
    GIVEN_NAMES,
    assign_team_display_names,
    resolve_persona,
)
from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake
from services.runtime.ai.intake_schema import example
from services.runtime.ai.team_compose import compose_team_from_analysis

TENANT = "fptshop"

#: The personal display names the pool can produce ("An " + a curated given name).
_PERSONAL_NAMES = {f"An {g}" for g in GIVEN_NAMES}
#: The governance role labels the classic composer keeps for NON-op gate cards (these are
#: NOT in skill_specs, so the personal-name post-pass leaves them role-named on purpose).
_GOVERNANCE_BASES = {"An Phê Duyệt", "An Thông Báo"}
#: An "An <Capitalised word>" personal name (1 given word; diacritics allowed).
_PERSONAL_RE = re.compile(r"^An [A-ZÀ-Ỹ][\wÀ-ỹ]*$")


def _base(name: str) -> str:
    """Drop a "(context)" suffix — governance gates carry "An Phê Duyệt (role)"."""
    return name.split(" (", 1)[0].strip()


# The same reconciliation analysis test_coherence_p2b uses (one portal + one ledger source).
RECON_ANALYSIS = {
    "domain_detected": "finance",
    "confidence": 0.9,
    "data_sources": [
        {"name": "Cổng ngân hàng", "type": "api", "access_method": "portal",
         "description": "Cổng ngân hàng — đăng nhập tải sao kê"},
        {"name": "Sổ cái kế toán", "type": "database", "access_method": "ledger",
         "description": "Bút toán sổ cái"},
    ],
    "business_rules": [
        {"id": "BR-1", "condition": "đối soát giao dịch theo mã giao dịch", "action": "reconcile", "priority": 1},
        {"id": "BR-2", "condition": "chênh lệch số tiền > 0", "action": "flag", "priority": 2},
    ],
    "human_gates": [
        {"role": "Kế toán trưởng", "trigger": "reconciliation_complete", "required_action": "phê duyệt"},
    ],
    "summary": "Đối soát sao kê ngân hàng với sổ cái kế toán theo mã giao dịch.",
}


def _build_intake():
    intake = example()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Đối soát P6a")
    assert res["ok"] is True, res.get("issues")
    return res["definition"]


def _intake_specs(definition: dict) -> list[dict]:
    return [
        (s.get("config") or {}).get("skill_spec")
        for s in definition["steps"]
        if (s.get("config") or {}).get("skill_spec")
    ]


# ── 1. The naming SoT (assign_team_display_names) ───────────────────────────────────


class TestAssignTeamDisplayNames:
    def test_pool_is_distinct_and_wellformed(self):
        # A curated pool of DISTINCT given names; each yields a valid "An <Word>" name.
        assert len(GIVEN_NAMES) == len(set(GIVEN_NAMES)) >= 40
        for g in GIVEN_NAMES:
            assert _PERSONAL_RE.match(f"An {g}"), g

    def test_unique_personal_names_keyed_on_skill_id(self):
        specs = [{"skill_id": f"ag_{i}", "skill_type": "transform", "name": "PLACEHOLDER"}
                 for i in range(8)]
        assign_team_display_names(specs)
        names = [s["name"] for s in specs]
        assert len(set(names)) == len(names), f"names not unique: {names}"
        for s in specs:
            assert s["name"] in _PERSONAL_NAMES, s["name"]
            assert s["skill_type"] == "transform"  # role/Tổ untouched

    def test_two_same_skill_type_skills_get_distinct_names(self):
        # The exact R-6 case: two same-role skills collided on ONE resolve_persona title
        # before P6a ("An Chuẩn Hoá" twice). The personal layer gives DISTINCT names.
        old_collision = resolve_persona("transform")  # "An Chuẩn Hoá"
        specs = [
            {"skill_id": "filter_a", "skill_type": "transform", "name": old_collision},
            {"skill_id": "filter_b", "skill_type": "transform", "name": old_collision},
        ]
        assign_team_display_names(specs)
        assert specs[0]["name"] != specs[1]["name"], specs
        assert all(s["name"] in _PERSONAL_NAMES for s in specs)
        assert all(s["skill_type"] == "transform" for s in specs)

    def test_same_skill_id_same_name_deterministic(self):
        a = [{"skill_id": "x", "skill_type": "fetch", "name": "?"},
             {"skill_id": "y", "skill_type": "report", "name": "?"}]
        b = [{"skill_id": "x", "skill_type": "fetch", "name": "?"},
             {"skill_id": "y", "skill_type": "report", "name": "?"}]
        assign_team_display_names(a)
        assign_team_display_names(b)
        assert [s["name"] for s in a] == [s["name"] for s in b]

    def test_team_larger_than_pool_still_unique(self):
        specs = [{"skill_id": f"ag_{i}", "skill_type": "transform", "name": "?"}
                 for i in range(len(GIVEN_NAMES) + 5)]
        assign_team_display_names(specs)
        names = [s["name"] for s in specs]
        assert len(set(names)) == len(names), "uniqueness must hold past the pool size"


# ── 2. Intake composer (build_from_mapped) ──────────────────────────────────────────


class TestIntakePersonalNames:
    def test_every_skill_unique_personal_name(self):
        specs = _intake_specs(_build_intake())
        names = [s["name"] for s in specs]
        assert len(set(names)) == len(names), f"duplicate personal names: {names}"
        for s in specs:
            assert s["name"] in _PERSONAL_NAMES, s["name"]

    def test_same_skill_type_skills_get_distinct_names(self):
        # The example chain is FOUR transform-skill_type skills (join/group/derive/filter) —
        # a real composed team with multiple same-skill_type skills → all DISTINCT names.
        specs = _intake_specs(_build_intake())
        transforms = [s for s in specs if s["skill_type"] == "transform"]
        assert len(transforms) >= 2
        names = [s["name"] for s in transforms]
        assert len(set(names)) == len(names), f"same-skill_type collision: {names}"

    def test_skill_type_to_unchanged(self):
        # Role/Tổ (skill_type) is the bridge — the personal-name layer must NOT touch it.
        specs = _intake_specs(_build_intake())
        by_id = {s["skill_id"]: s["skill_type"] for s in specs}
        assert by_id["cong_bi"] == "fetch"
        assert by_id["file_cqt"] == "form_upload"
        assert by_id["transform_0_join"] == "transform"
        assert by_id["report_output"] == "report"

    def test_node_label_equals_spec_name_equals_step_title(self):
        # Boundary shape (the 3-step consistency): the graph node label == the spec name ==
        # the built step.title, so Đề xuất/Đặc tả/graph all surface ONE personal name.
        definition = _build_intake()
        for step in definition["steps"]:
            spec = (step.get("config") or {}).get("skill_spec")
            if spec:
                assert step.get("title") == spec["name"], (step.get("id"), step.get("title"), spec["name"])

    def test_deterministic_rebuild(self):
        a = {s["skill_id"]: s["name"] for s in _intake_specs(_build_intake())}
        b = {s["skill_id"]: s["name"] for s in _intake_specs(_build_intake())}
        assert a == b


# ── 3. Classic composer (compose_team_from_analysis) ────────────────────────────────


class TestClassicPersonalNames:
    def test_data_skills_unique_personal_names(self):
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="ĐS NH")
        assert res["ok"] is True, res.get("issues")
        skills = res["data"]["skills"]
        data = [a for a in skills if a["skill_type"] not in ("approval", "notify")]
        names = [a["name"] for a in data]
        assert len(set(names)) == len(names), f"duplicate data names: {names}"
        for a in data:
            assert a["name"] in _PERSONAL_NAMES, a["name"]

    def test_reconcile_is_personal_named_role_via_skill_type(self):
        # The reconcile skill's NAME is personal (NOT the old role title "An Đối Soát");
        # its ROLE survives on skill_type == 'reconcile' (the FE Tổ bridge).
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="ĐS NH")
        recon = [a for a in res["data"]["skills"] if a["skill_type"] == "reconcile"]
        assert recon, [a["skill_type"] for a in res["data"]["skills"]]
        assert recon[0]["name"] != "An Đối Soát"
        assert recon[0]["name"] in _PERSONAL_NAMES, recon[0]["name"]
        # The role label still resolves (the SoT keeps it) — just no longer the display name.
        assert resolve_persona("reconcile") == "An Đối Soát"

    def test_governance_gates_keep_role_label(self):
        # Approval/notify cards are NON-op governance (NOT in skill_specs) → the personal
        # post-pass leaves them role-named on purpose (a gate is a role, not a teammate).
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="ĐS NH")
        gates = [a for a in res["data"]["skills"] if a["skill_type"] in ("approval", "notify")]
        assert gates, "expected approval+notify governance cards"
        for g in gates:
            assert _base(g["name"]) in _GOVERNANCE_BASES, g["name"]

    def test_skill_type_to_unchanged(self):
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="ĐS NH")
        kinds = {a["skill_type"] for a in res["data"]["skills"]}
        assert {"fetch", "reconcile", "report"} <= kinds

    def test_graph_node_label_matches_card_name(self):
        # The current_graph node label == the skill card name (one personal name on canvas).
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="ĐS NH")
        name_by_id = {a["id"]: a["name"] for a in res["data"]["skills"]}
        for n in res["data"]["current_graph"]["nodes"]:
            expected = name_by_id.get(n["id"])
            if expected:
                assert (n.get("data") or {}).get("label") == expected, n

    def test_deterministic_recompose(self):
        a = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        b = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        an = {x["id"]: x["name"] for x in a["data"]["skills"]}
        bn = {x["id"]: x["name"] for x in b["data"]["skills"]}
        assert an == bn
