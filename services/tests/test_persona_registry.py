"""Unified persona registry (spec persona-inherits-archetype T-1 / R-3).

ONE resolver, so the same job surfaces the same teammate on every build path. These
tests pin the resolution priority (capability → op → archetype → default), the
back-compat ``persona_name`` the intake builder uses, and the convergence guarantee:
a domain agent's specific persona (An Hoa) and the generic role persona (An Đối Soát)
both come from the ONE resolver — no two uncoordinated tables.
"""
from __future__ import annotations

import pytest

from services.runtime.agents.registry import AgentRegistry
from services.runtime.ai import persona_registry as pr
from services.runtime.ai._intake_personas import persona_name


@pytest.fixture
def isolated_registry():
    """Snapshot + restore the module-level persona maps so a test that registers
    personas (or trips the uniqueness guard) cannot leak ownership into sibling
    tests (the registry is process-global)."""
    cap_snapshot = dict(pr._PERSONA_BY_CAPABILITY)
    name_snapshot = dict(pr._CAPABILITY_BY_NAME)
    try:
        yield pr
    finally:
        pr._PERSONA_BY_CAPABILITY.clear()
        pr._PERSONA_BY_CAPABILITY.update(cap_snapshot)
        pr._CAPABILITY_BY_NAME.clear()
        pr._CAPABILITY_BY_NAME.update(name_snapshot)


def test_resolution_priority():
    pr.register_persona("reconcile.demo_cap", "An Demo")
    # capability wins over op + archetype.
    assert pr.resolve_persona("transform", op_kind="reconcile",
                              capability_id="reconcile.demo_cap") == "An Demo"
    # op wins over archetype when no capability.
    assert pr.resolve_persona("fetch", op_kind="reconcile") == "An Đối Soát"
    # archetype when no op.
    assert pr.resolve_persona("fetch") == "An Tải Xuất"
    # default when nothing matches.
    assert pr.resolve_persona("nonsense_archetype") == pr.DEFAULT_PERSONA


def test_context_suffix():
    # a short, non-persona context is appended in parens; a persona-shaped one is not.
    assert pr.resolve_persona(op_kind="reconcile", context="Bảng ĐS") == "An Đối Soát (Bảng ĐS)"
    assert pr.resolve_persona(op_kind="reconcile", context="An Khác") == "An Đối Soát"
    long_ctx = "x" * 40
    assert pr.resolve_persona(op_kind="reconcile", context=long_ctx) == "An Đối Soát"


def test_intake_persona_name_backcompat():
    # The intake builder's entry point resolves by op → archetype exactly as before
    # (it carries no capability_id), so intake naming is unchanged by the unification.
    assert persona_name("fetch") == "An Tải Xuất"
    assert persona_name("transform", op_kind="reconcile") == "An Đối Soát"
    assert persona_name("transform", op_kind="merge", context="Cổng NCC") == "An Gộp Nguồn (Cổng NCC)"


def test_convergence_bootstrap_publishes_specific_persona():
    """After finance bootstrap runs, the ONE resolver returns the SPECIFIC persona for
    a capability AND the GENERIC one for the bare op — proving they converge in a single
    resolver rather than living in two uncoordinated tables (An Hoa vs An Đối Soát)."""
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    register_finance_agents(AgentRegistry())
    # the finance reconcile specialist is now published for its capability...
    assert pr.persona_for_capability("reconcile.bi_cqt") == "An Hoa"
    assert pr.resolve_persona("transform", capability_id="reconcile.bi_cqt") == "An Hoa"
    # ...and a fetch specialist too.
    assert pr.persona_for_capability("fetch.cqt") == "An Quang"
    # while the GENERIC reconcile (no capability) stays the role persona — same resolver.
    assert pr.resolve_persona("transform", op_kind="reconcile") == "An Đối Soát"


# ── R-6: persona display_names are unique (one name ⇒ one identity + archetype) ──


def test_canonical_op_persona_map_has_unique_names():
    """(a) The canonical op→persona map maps each display_name to exactly ONE role
    identity — no name is shared by two UNRELATED roles. (join/merge share "An Gộp
    Nguồn" and derive/derive_column share "An Tính Toán" as ALIASES of one job, which
    is identity reuse, NOT a duplicate; "An Báo Cáo" on op-``report`` + archetype-
    ``report`` is the SAME teammate.)"""
    assert pr.canonical_persona_conflicts() == {}, (
        "canonical persona maps reuse a name across unrelated roles: "
        f"{pr.canonical_persona_conflicts()}"
    )
    # And every op resolves to a non-empty "An …" persona.
    for op_kind, name in pr.PERSONA_BY_OP.items():
        assert name.startswith("An "), f"{op_kind} → {name!r} is not an An-persona"


def test_every_op_bearing_archetype_has_a_persona():
    """(coverage R-3) Every archetype in ``ARCHETYPE_OP_FAMILY`` with ≥1 op has a
    PERSONA_BY_ARCHETYPE entry, so the archetype tier of resolve_persona() never falls
    through to DEFAULT_PERSONA for an op agent that carries no op_kind. (Was a gap:
    transform/detect/narrative/reconcile resolved to "An Xử Lý".)"""
    from services.runtime.agent_types import ARCHETYPE_OP_FAMILY

    gaps = pr.archetype_persona_coverage_gaps()
    assert gaps == [], (
        f"op-bearing archetype(s) lack a PERSONA_BY_ARCHETYPE entry: {gaps}"
    )
    # and each op-bearing archetype now resolves to a real "An …" persona, not the default.
    for archetype, family in ARCHETYPE_OP_FAMILY.items():
        if not family:
            continue
        name = pr.resolve_persona(archetype)
        assert name != pr.DEFAULT_PERSONA, f"{archetype} fell through to default"
        assert name.startswith("An "), f"{archetype} → {name!r} is not an An-persona"


def test_archetype_personas_keep_canonical_names_unique():
    """The four new archetype entries do not introduce a duplicate name for a different
    role: reconcile reuses the SAME 'An Đối Soát' as the reconcile op (one identity),
    transform/detect/narrative each get a distinct role persona."""
    assert pr.canonical_persona_conflicts() == {}, pr.canonical_persona_conflicts()
    assert pr.resolve_persona("transform") == "An Chuẩn Hoá"
    assert pr.resolve_persona("detect") == "An Phát Hiện"
    assert pr.resolve_persona("narrative") == "An Tường Thuật"
    # reconcile archetype and reconcile op converge on the one teammate.
    assert pr.resolve_persona("reconcile") == "An Đối Soát"
    assert pr.resolve_persona("transform", op_kind="reconcile") == "An Đối Soát"


def test_register_duplicate_name_different_identity_refused(isolated_registry):
    """(b) Registering a SECOND, different identity (different capability_id) under a
    name already taken is REFUSED fail-closed — two employees can't share a name."""
    pr.register_persona("reconcile.alpha", "An Trùng Tên")
    with pytest.raises(pr.PersonaNameConflict):
        pr.register_persona("reconcile.beta", "An Trùng Tên")
    # the original owner is untouched by the refused attempt.
    assert pr.persona_for_capability("reconcile.alpha") == "An Trùng Tên"
    assert pr.capability_for_persona("An Trùng Tên") == "reconcile.alpha"


def test_register_same_identity_reused_is_idempotent(isolated_registry):
    """A SAME persona (same capability_id) re-registered — e.g. a re-bootstrap, or one
    employee assigned to many teams — is allowed (idempotent), only a name collision
    between DIFFERENT identities is rejected."""
    pr.register_persona("fetch.gamma", "An Tái Sử Dụng")
    pr.register_persona("fetch.gamma", "An Tái Sử Dụng")  # no raise
    assert pr.persona_for_capability("fetch.gamma") == "An Tái Sử Dụng"


def test_renaming_same_identity_frees_old_name(isolated_registry):
    """Renaming a capability's persona (same identity, new name) releases the old name
    so a later identity may take it — the reverse index never leaves a stale lock."""
    pr.register_persona("report.delta", "An Tên Cũ")
    pr.register_persona("report.delta", "An Tên Mới")  # rename same identity
    assert pr.capability_for_persona("An Tên Cũ") is None
    # the freed name is now available to a different identity.
    pr.register_persona("report.epsilon", "An Tên Cũ")  # no raise
    assert pr.persona_for_capability("report.epsilon") == "An Tên Cũ"


def test_all_bootstrap_rosters_register_without_name_conflict(isolated_registry):
    """End-to-end: running every domain bootstrap roster in sequence registers all
    personas with NO name conflict — proving the live rosters already satisfy R-6."""
    from services.runtime.agents.bootstrap_enterprise import register_enterprise_agents
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    from services.runtime.agents.bootstrap_marketing import register_marketing_agents
    from services.runtime.agents.bootstrap_price_intel import register_price_intel_agents
    from services.runtime.agents.bootstrap_pure_llm import register_pure_llm_agents

    # no PersonaNameConflict raised ⇒ the rosters are R-6 clean.
    for register in (
        register_finance_agents,
        register_enterprise_agents,
        register_price_intel_agents,
        register_marketing_agents,
        register_pure_llm_agents,
    ):
        register(AgentRegistry())


def _valid_agent_spec() -> dict:
    """A structurally-valid agent_spec (the An Khoa fixture used by the validator
    tests) so the semantic I-persona layer is actually reached — structural errors
    short-circuit semantics."""
    import json
    from pathlib import Path

    fixture = Path(__file__).parent / "fixtures" / "an_khoa_agent_spec.json"
    return json.loads(fixture.read_text(encoding="utf-8"))


def test_validator_i_persona_passes_on_clean_registry():
    """I-persona at validate_agent_spec: with the canonical registry clean, a
    well-formed spec is NOT rejected for a persona conflict."""
    from services.runtime.specs.validator import validate_agent_spec

    result = validate_agent_spec(_valid_agent_spec())
    assert not any(e.code == "persona_dup" for e in result.errors), result.errors


def test_validator_i_persona_flags_canonical_conflict(monkeypatch):
    """If the canonical maps are corrupted so a name denotes two unrelated roles,
    validate_agent_spec surfaces a fail-closed ``persona_dup`` error (the conflict is
    registry-wide, surfaced on any spec validated against the corrupt registry)."""
    from services.runtime.specs.validator import validate_agent_spec

    # inject a corrupt op map: "An Lọc" (the filter role) now also claims the unrelated
    # 'aggregate' role — two unrelated roles share one name.
    bad_map = dict(pr.PERSONA_BY_OP)
    bad_map["aggregate"] = "An Lọc"
    monkeypatch.setattr(pr, "PERSONA_BY_OP", bad_map)

    result = validate_agent_spec(_valid_agent_spec())
    assert any(e.code == "persona_dup" for e in result.errors), result.errors
