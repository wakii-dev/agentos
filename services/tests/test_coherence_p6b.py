"""P6b (teams-wizard-coherence) — TRUE one canonical model: BOTH lanes literally BUILD +
CONSUME the SAME ``CanonicalOpChain`` dataclass.

Before P6b the classic lane (``compose_team_from_analysis``) built its op-chain via an
in-module ``_chain_kinds`` + ``_op_description`` and only CONVERGED with the intake lane at
``op_to_skill`` — ``work_chain.analysis_to_chain`` (the dataclass) was UNUSED in production.
P6b RELOCATES the chain-coherence/fan-in normalization INTO
``work_chain.analysis_to_chain(analysis, n_sources=...)`` so the classic composer BUILDS a
``CanonicalOpChain`` and ITERATES ``chain.ops`` → ``op_to_skill`` — exactly as
``intake_builder`` consumes ``intake_transforms_to_chain``. So both lanes literally build +
consume the one dataclass = the true one model.

The team STRUCTURE is unchanged (this is a RELOCATION, not a redesign): same op
kinds/order/fan-in head, same skills, same wiring, same provenance. These tests pin that
equivalence + the literal build/consume.

Deterministic (no LLM); pure composer unit (no DB).
"""
from __future__ import annotations

from unittest.mock import patch

from services.runtime.ai.job_analyzer_mock import mock_analyze
from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.ai.work_chain import (
    ENTRY_MODE_ANALYSIS,
    ENTRY_MODE_INTAKE,
    CanonicalOpChain,
    analysis_to_chain,
    intake_transforms_to_chain,
)

TENANT = "fptshop"

# One portal source (→ fetch) + one ledger source (→ form_upload); reconciliation intent in
# the text — the SAME analysis test_coherence_p2b / p6a use, so the structural assertions
# here pin the SAME team those (unchanged) goldens cover.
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

# The finance E2E description the classic /propose path analyses — mock_analyze fills
# detailed_operations [merge, transform, detect] with source_br (BR-06/03/05) + descriptions.
_FINANCE_DESC = (
    "Đối soát giao dịch ví điện tử ALEPAY với sổ cái Bravo theo mã giao dịch. "
    "Kế toán trưởng duyệt kết quả. Xuất báo cáo Excel."
)


def _chain_specs(data: dict) -> list[dict]:
    """The op-derived chain skills (``op_<idx>_<kind>``) — NOT source/report/gate."""
    return [s for s in data["skill_specs"] if s["skill_id"].startswith("op_")]


# ── 1. The classic composer BUILDS + CONSUMES a CanonicalOpChain (literal one model) ──


class TestClassicLaneBuildsAndConsumesChain:
    def test_composer_calls_analysis_to_chain_with_n_sources(self):
        import services.runtime.ai.team_compose as tc
        captured: dict = {}
        real = tc.analysis_to_chain

        def spy(analysis, *, n_sources=None, sketched=None):
            chain = real(analysis, n_sources=n_sources, sketched=sketched)
            captured["chain"] = chain
            captured["n_sources"] = n_sources
            return chain

        with patch.object(tc, "analysis_to_chain", side_effect=spy):
            res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        assert res["ok"] is True, res.get("issues")
        # The classic composer ingested via the CanonicalOpChain, with n_sources = the two
        # input sources (NOT None — that is the COHERENT normalized mode).
        assert isinstance(captured.get("chain"), CanonicalOpChain)
        assert captured["chain"].entry_mode == ENTRY_MODE_ANALYSIS
        assert captured["n_sources"] == 2

    def test_built_chain_skills_mirror_canonical_ops(self):
        # The built op-derived skills carry the SAME op kinds, in the SAME order, as the
        # CanonicalOpChain — i.e. the composer literally CONSUMES chain.ops (no parallel
        # chain logic).
        chain = analysis_to_chain(RECON_ANALYSIS, n_sources=2)
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        built_kinds = [s["operations"][0]["kind"] for s in _chain_specs(res["data"])]
        assert built_kinds == [o.kind for o in chain.ops] == ["reconcile", "detect"]
        # skill_id encodes the canonical op's chain-position intake_idx + kind.
        built_ids = [s["skill_id"] for s in _chain_specs(res["data"])]
        assert built_ids == [f"op_{o.provenance['intake_idx']}_{o.kind}" for o in chain.ops]


# ── 2. Structural equivalence to the pre-P6b classic team (relocation, not redesign) ──


class TestStructuralEquivalence:
    def test_recon_team_kinds_order_fan_in_head_and_count(self):
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        chain = _chain_specs(res["data"])
        # Same op kinds + order + the ONE fan-in head (reconcile leads) as before P6b.
        assert [s["operations"][0]["kind"] for s in chain] == ["reconcile", "detect"]
        assert chain[0]["operations"][0]["kind"] == "reconcile"
        # Same skill count: 2 sources + 2 chain + 1 report = 5 spec skills (gates are NON-op
        # cards, not in skill_specs).
        assert len(res["data"]["skill_specs"]) == 5
        skill_types = sorted(s["skill_type"] for s in res["data"]["skill_specs"])
        assert skill_types == ["detect", "fetch", "form_upload", "reconcile", "report"]

    def test_recon_chain_ops_carry_analysis_provenance_in_order(self):
        res = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        for pos, s in enumerate(_chain_specs(res["data"])):
            prov = s["operations"][0].get("provenance")
            assert prov and prov.get("entry_mode") == ENTRY_MODE_ANALYSIS
            assert prov.get("intake_idx") == pos  # chain position flows from the canonical op
        # source/report ops carry NO provenance (additive chain-only scope, mirrors intake).
        for s in res["data"]["skill_specs"]:
            if not s["skill_id"].startswith("op_"):
                assert "provenance" not in s["operations"][0]

    def test_finance_e2e_chain_preserves_kinds_descriptions_and_br_trace(self):
        # The classic /propose analysis (4 input sources + detailed_operations carrying
        # descriptions + source_br) → chain [merge, transform, detect] with the merge as the
        # fan-in head, each op's description (mission) + BR trace carried from the analyst's
        # wording (the lineage). This is byte-equivalent to the pre-P6b _op_description path.
        analysis = mock_analyze(_FINANCE_DESC)
        res = compose_team_from_analysis(analysis, tenant_id=TENANT, name="y")
        assert res["ok"] is True, res.get("issues")
        chain = _chain_specs(res["data"])
        assert [s["operations"][0]["kind"] for s in chain] == ["merge", "transform", "detect"]
        by_kind = {s["operations"][0]["kind"]: s for s in chain}
        assert by_kind["merge"]["operations"][0].get("source_br") == ["BR-06"]
        assert by_kind["transform"]["operations"][0].get("source_br") == ["BR-03"]
        assert by_kind["detect"]["operations"][0].get("source_br") == ["BR-05"]
        # The analyst's wording is carried onto the skill mission (the description lineage).
        assert by_kind["merge"]["mission"].startswith("Gộp")
        assert by_kind["transform"]["mission"].startswith("Làm sạch")

    def test_deterministic_recompose_unchanged(self):
        import json
        a = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        b = compose_team_from_analysis(RECON_ANALYSIS, tenant_id=TENANT, name="x")
        assert json.dumps(a, sort_keys=True, ensure_ascii=False) == \
            json.dumps(b, sort_keys=True, ensure_ascii=False)


# ── 3. BOTH lanes yield a CanonicalOpChain (the headline P6b claim) ──


class TestBothLanesYieldCanonicalOpChain:
    def test_intake_and_classic_both_build_the_dataclass(self):
        intake_chain = intake_transforms_to_chain(
            [{"op": "join", "params": {}, "description": "gộp"},
             {"op": "filter", "params": {}, "description": "lọc"}]
        )
        classic_chain = analysis_to_chain(RECON_ANALYSIS, n_sources=2)
        assert isinstance(intake_chain, CanonicalOpChain)
        assert isinstance(classic_chain, CanonicalOpChain)
        assert intake_chain.entry_mode == ENTRY_MODE_INTAKE
        assert classic_chain.entry_mode == ENTRY_MODE_ANALYSIS
        # Same dataclass, same op-shape — convergent canonical kinds (intake join→merge).
        assert intake_chain.ops[0].kind == "merge"
        assert classic_chain.ops[0].kind == "reconcile"
