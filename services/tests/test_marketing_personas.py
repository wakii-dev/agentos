"""W6 marketing-social personas + spec template (spec: teams-new-ai-native-redesign T-6.2).

Deterministic, no network, no LLM key. Asserts:

  * the 4 personas (An Biên Tập / An Lịch Nội Dung / An Đăng Bài / An Đo Tương Tác)
    register into a WorkerRegistry and resolve by capability (``edit.content`` /
    ``schedule.content`` / ``publish.post`` / ``measure.engagement``), are part of the
    canonical seed roster (so GET /workers surfaces them), and registration is idempotent;
  * the roster count is 33 after the +4 (29 W5 → 33 W6);
  * each persona's default spec validates against the live skill_spec schema;
  * An Đăng Bài is flagged ``risky_action`` (the marker the orch lane gates on — pre_action
    audit + governance BLOCK), references SocialConnector.publish_post by name, and is the
    marketing roster's ONLY risky_action persona; every OTHER persona is ``normal``;
  * the marketing spec template wires edit → schedule → publish → measure and compiles
    with every spec bound to its graph node.
"""
from __future__ import annotations

import pytest

from services.runtime.workers.worker_seed import register_all_rosters
from services.runtime.workers.bootstrap_marketing import (
    CONTENT_CALENDAR_TABLE,
    CONTENT_DRAFTS_TABLE,
    EDIT_CONTENT_CAPABILITY,
    EDIT_CONTENT_SPEC,
    ENGAGEMENT_REPORT_TABLE,
    FETCH_ENGAGEMENT_ACCESS,
    MARKETING_SKILL_SPECS,
    MARKETING_DEFAULT_SPECS,
    MARKETING_GRAPH,
    MEASURE_ENGAGEMENT_CAPABILITY,
    MEASURE_ENGAGEMENT_SPEC,
    PUBLISH_POST_CAPABILITY,
    PUBLISH_POST_RISK_LEVEL,
    PUBLISH_POST_RISKY_ACTION,
    PUBLISH_POST_SPEC,
    PUBLISH_RESULT_TABLE,
    SCHEDULE_CONTENT_CAPABILITY,
    SCHEDULE_CONTENT_SPEC,
    SOCIAL_CONNECTOR_PUBLISH,
    SOCIAL_PUBLISH_LIVE_FLAG,
    register_marketing_workers,
)
from services.runtime.workers.registry import WorkerRegistry
from services.runtime.specs.validator import validate_skill_spec

_PERSONAS = (
    (EDIT_CONTENT_CAPABILITY, "An Biên Tập", EDIT_CONTENT_SPEC),
    (SCHEDULE_CONTENT_CAPABILITY, "An Lịch Nội Dung", SCHEDULE_CONTENT_SPEC),
    (PUBLISH_POST_CAPABILITY, "An Đăng Bài", PUBLISH_POST_SPEC),
    (MEASURE_ENGAGEMENT_CAPABILITY, "An Đo Tương Tác", MEASURE_ENGAGEMENT_SPEC),
)

# The expected post-W6 full roster size (29 after W5 → 33 after +4 marketing personas).
_EXPECTED_ROSTER = 34  # +1 HR-07b automation_portal_api "An Cổng" (a7598d39, #2319)


# ── T-6.2: personas register + resolve by capability ─────────────────────────

def test_personas_register_and_resolve_by_capability():
    reg = WorkerRegistry()
    count = register_marketing_workers(reg)
    assert count == 4
    for capability, display_name, _spec in _PERSONAS:
        found = reg.find_by_capability(capability)
        assert [s.display_name for s in found] == [display_name], (
            f"{capability} should resolve to exactly {display_name!r}"
        )


def test_persona_registration_is_idempotent():
    reg = WorkerRegistry()
    register_marketing_workers(reg)
    register_marketing_workers(reg)  # upsert — must not duplicate
    assert len(reg.list_all()) == 4


def test_personas_are_in_the_canonical_seed_roster():
    """The catalog (registry roster surfaced by GET /workers) lists all 4 personas."""
    reg = WorkerRegistry()
    register_all_rosters(reg)
    display_names = {s.display_name for s in reg.list_all()}
    for _capability, display_name, _spec in _PERSONAS:
        assert display_name in display_names


def test_full_roster_count_matches_the_registry():
    """Four new personas land on the W5 roster (29 → 33); HR-07b added one more (34)."""
    reg = WorkerRegistry()
    n = register_all_rosters(reg)
    assert n == _EXPECTED_ROSTER, f"roster has {n} workers, expected {_EXPECTED_ROSTER}"


# ── T-6.2: default specs validate ────────────────────────────────────────────

@pytest.mark.parametrize("capability,display_name,spec", _PERSONAS)
def test_default_spec_validates(capability, display_name, spec):
    result = validate_skill_spec(spec)
    assert result.ok, [str(e) for e in result.errors]


def test_default_spec_registry_maps_capability_to_spec():
    assert set(MARKETING_DEFAULT_SPECS) == {
        EDIT_CONTENT_CAPABILITY, SCHEDULE_CONTENT_CAPABILITY,
        PUBLISH_POST_CAPABILITY, MEASURE_ENGAGEMENT_CAPABILITY,
    }
    for _capability, spec in MARKETING_DEFAULT_SPECS.items():
        assert validate_skill_spec(spec).ok


# ── An Biên Tập: narrative / llm_generate copy editor ────────────────────────

def test_edit_persona_uses_llm_generate_narrative():
    assert EDIT_CONTENT_SPEC["skill_type"] == "narrative"
    ops = EDIT_CONTENT_SPEC["operations"]
    assert [o["kind"] for o in ops] == ["llm_generate"], (
        "An Biên Tập's single step is an llm_generate op"
    )
    params = ops[0]["params"]
    assert params["feature"] == "narrative"
    assert params["output_field"] == "content"


# ── An Lịch Nội Dung: deterministic transform calendar (no LLM) ──────────────

def test_schedule_persona_is_deterministic_transform():
    assert SCHEDULE_CONTENT_SPEC["skill_type"] == "transform"
    kinds = [o["kind"] for o in SCHEDULE_CONTENT_SPEC["operations"]]
    assert kinds == ["transform"], "An Lịch Nội Dung composes a single transform op"
    # No LLM step — the calendar planning is deterministic.
    assert "llm_generate" not in kinds
    rule = SCHEDULE_CONTENT_SPEC["operations"][0]["params"]["rules"][0]
    assert rule["type"] == "derive"
    assert rule["field"] == "status"


# ── An Đăng Bài: risky_action publisher gated by pre_action audit ────────────

def test_publish_persona_is_flagged_risky_action():
    """An Đăng Bài MUST carry the risky_action marker the orch lane gates on
    (pre_action audit + governance BLOCK unless approved/pre_action-cleared)."""
    assert PUBLISH_POST_SPEC["skill_type"] == "action"
    assert PUBLISH_POST_RISK_LEVEL == "risky_action"
    assert PUBLISH_POST_RISKY_ACTION is True
    # The roster entry registered for An Đăng Bài carries risk_level == risky_action —
    # this is the actual marker the orchestration lane reads to fire the gate.
    reg = WorkerRegistry()
    register_marketing_workers(reg)
    publisher = reg.find_by_capability(PUBLISH_POST_CAPABILITY)
    assert len(publisher) == 1
    assert publisher[0].worker_id == "an_dang_bai"
    assert publisher[0].risk_level == "risky_action"


def test_publish_persona_is_the_only_risky_action():
    """Exactly ONE marketing persona is risky_action (the publisher); every other is
    normal — a read/compose persona must never silently become side-effecting."""
    reg = WorkerRegistry()
    register_marketing_workers(reg)
    risky = [s.worker_id for s in reg.list_all() if s.risk_level == "risky_action"]
    assert risky == ["an_dang_bai"]
    normals = {s.worker_id for s in reg.list_all() if s.risk_level == "normal"}
    assert normals == {"an_bien_tap", "an_lich_noi_dung", "an_do_tuong_tac"}


def test_publish_persona_references_social_connector_by_name():
    """The publish step renders the page+content payload the orchestrator hands to
    SocialConnector.publish_post (connector lane); the name is referenced, not built."""
    assert SOCIAL_CONNECTOR_PUBLISH == "SocialConnector.publish_post"
    assert SOCIAL_PUBLISH_LIVE_FLAG == "social_publish_live"
    op = PUBLISH_POST_SPEC["operations"][0]
    assert op["kind"] == "report"
    # The rendered payload columns match the connector signature (page + content).
    cols = op["params"]["columns"]
    assert "page" in cols and "content" in cols
    # The op description names the connector so the binding is explicit.
    assert SOCIAL_CONNECTOR_PUBLISH in op["description"]


def test_publish_persona_one_run_one_post_single_output():
    """1 run = 1 post: a single output table (the publish result), one terminal op."""
    assert len(PUBLISH_POST_SPEC["outputs"]) == 1
    assert PUBLISH_POST_SPEC["outputs"][0]["name"] == PUBLISH_RESULT_TABLE
    assert len(PUBLISH_POST_SPEC["operations"]) == 1


# ── An Đo Tương Tác: hand-written reconcile/report template (fetch stub) ──────

def test_measure_persona_is_handwritten_reconcile_template():
    assert MEASURE_ENGAGEMENT_SPEC["skill_type"] == "reconcile"
    kinds = [o["kind"] for o in MEASURE_ENGAGEMENT_SPEC["operations"]]
    # fetch (engagement stub) → aggregate (per post) → report. No LLM, no risky_action.
    assert kinds == ["fetch", "aggregate", "report"]
    assert "llm_generate" not in kinds
    fetch_op = MEASURE_ENGAGEMENT_SPEC["operations"][0]
    assert fetch_op["params"]["source"] == "api"
    assert fetch_op["params"]["access_method"] == FETCH_ENGAGEMENT_ACCESS


# ── Spec template: edit → schedule → publish → measure ───────────────────────

def test_template_wires_edit_schedule_publish_measure():
    node_ids = [n["id"] for n in MARKETING_GRAPH["nodes"]]
    assert node_ids == [
        "an_bien_tap", "an_lich_noi_dung", "an_dang_bai", "an_do_tuong_tac",
    ]
    assert MARKETING_GRAPH["edges"] == [
        {"source": "an_bien_tap", "target": "an_lich_noi_dung"},
        {"source": "an_lich_noi_dung", "target": "an_dang_bai"},
        {"source": "an_dang_bai", "target": "an_do_tuong_tac"},
    ]
    # The cross-worker wiring convention: a downstream input name == the upstream
    # output name (edit → schedule on content_drafts; schedule → publish on calendar).
    edit_out = {o["name"] for o in EDIT_CONTENT_SPEC["outputs"]}
    schedule_in = {i["name"] for i in SCHEDULE_CONTENT_SPEC["inputs"]}
    assert CONTENT_DRAFTS_TABLE in edit_out and CONTENT_DRAFTS_TABLE in schedule_in
    schedule_out = {o["name"] for o in SCHEDULE_CONTENT_SPEC["outputs"]}
    publish_in = {i["name"] for i in PUBLISH_POST_SPEC["inputs"]}
    assert CONTENT_CALENDAR_TABLE in schedule_out and CONTENT_CALENDAR_TABLE in publish_in


def test_template_compiles_with_every_spec_bound():
    """The team template builds a WorkflowDefinition with EACH spec bound to its node
    (an unbound spec would silently no-op)."""
    from services.tests.fixtures.usecases._harness import build_team

    definition = build_team(
        MARKETING_GRAPH["nodes"], MARKETING_GRAPH["edges"], MARKETING_SKILL_SPECS,
        workflow_id="marketing_social_team", name="marketing social",
        domain="marketing",
    )
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(MARKETING_SKILL_SPECS)


def test_every_template_spec_is_valid():
    for spec in MARKETING_SKILL_SPECS:
        result = validate_skill_spec(spec)
        assert result.ok, (
            f"{spec['skill_id']} invalid: {[str(e) for e in result.errors]}"
        )


# ── domain-pack code half: marketing roles present in VALID_ROLES ────────────

def test_marketing_roles_in_valid_roles():
    """Code half present — the domain-pack loader would silently DROP grants otherwise
    (and a role gate for the marketing role would crash the API at import without it)."""
    from services.api.auth import VALID_ROLES

    for role in (
        "marketing.lead", "marketing.editor", "marketing.planner",
        "marketing.publisher", "marketing.analyst",
    ):
        assert role in VALID_ROLES, f"{role} missing from auth.VALID_ROLES"
