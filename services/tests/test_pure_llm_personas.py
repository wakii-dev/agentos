"""W4 pure-LLM personas + composer vocab (spec: teams-new-ai-native-redesign T-4.2/T-4.3).

Deterministic, no network. Asserts:

  * the 3 personas (An Tóm Lược / An Trích Xuất / An Phân Loại) register into an
    WorkerRegistry and resolve by capability, are part of the canonical seed roster
    (so GET /workers surfaces them), and registration is idempotent;
  * each persona's default skill_spec VALIDATES against the live skill_spec schema
    and its single step is an ``llm_generate`` op (the W4 op kind);
  * the classifier's default spec pins its label set with a taxonomy ``invariant`` AC;
  * the composer vocab (operation_synthesizer / spec_generator / spec_edit_proposer)
    lists ``llm_generate`` so the LLM team-composer can emit it;
  * the Vietnamese persona display-names pass the registry display-name validator
    (the W4 widening to accept diacritic multi-word "An …" names) WITHOUT loosening
    it for malformed names.
"""
from __future__ import annotations

import pytest

from services.runtime.workers.registry import (
    WorkerRegistry,
    _validate_display_name,
)
from services.runtime.workers.worker_seed import register_all_rosters
from services.runtime.workers.bootstrap_pure_llm import (
    CLASSIFY_CAPABILITY,
    CLASSIFY_SPEC,
    EXTRACT_CAPABILITY,
    EXTRACT_SPEC,
    PURE_LLM_DEFAULT_SPECS,
    SUMMARIZE_CAPABILITY,
    SUMMARIZE_SPEC,
    register_pure_llm_workers,
)
from services.runtime.specs.validator import validate_skill_spec

_PERSONAS = (
    (SUMMARIZE_CAPABILITY, "An Tóm Lược", SUMMARIZE_SPEC),
    (EXTRACT_CAPABILITY, "An Trích Xuất", EXTRACT_SPEC),
    (CLASSIFY_CAPABILITY, "An Phân Loại", CLASSIFY_SPEC),
)


# ── T-4.3: personas register + resolve by capability ─────────────────────────

def test_personas_register_and_resolve_by_capability():
    reg = WorkerRegistry()
    count = register_pure_llm_workers(reg)
    assert count == 3
    for capability, display_name, _spec in _PERSONAS:
        found = reg.find_by_capability(capability)
        assert [s.display_name for s in found] == [display_name], (
            f"{capability} should resolve to exactly {display_name!r}"
        )


def test_persona_registration_is_idempotent():
    reg = WorkerRegistry()
    register_pure_llm_workers(reg)
    register_pure_llm_workers(reg)  # upsert — must not duplicate
    assert len(reg.list_all()) == 3


def test_personas_are_in_the_canonical_seed_roster():
    """The catalog (registry roster surfaced by GET /workers) lists the 3 personas."""
    reg = WorkerRegistry()
    register_all_rosters(reg)
    display_names = {s.display_name for s in reg.list_all()}
    for _capability, display_name, _spec in _PERSONAS:
        assert display_name in display_names


# ── T-4.3: each default spec validates with an llm_generate step ─────────────

@pytest.mark.parametrize("capability,display_name,spec", _PERSONAS)
def test_default_spec_validates_with_llm_generate_step(capability, display_name, spec):
    result = validate_skill_spec(spec)
    assert result.ok, [str(e) for e in result.errors]
    kinds = [op["kind"] for op in spec["operations"]]
    assert "llm_generate" in kinds, f"{display_name} default spec must use llm_generate"


def test_default_spec_registry_maps_capability_to_spec():
    assert set(PURE_LLM_DEFAULT_SPECS) == {
        SUMMARIZE_CAPABILITY, EXTRACT_CAPABILITY, CLASSIFY_CAPABILITY,
    }
    for capability, spec in PURE_LLM_DEFAULT_SPECS.items():
        assert validate_skill_spec(spec).ok


@pytest.mark.parametrize("capability,display_name,spec", _PERSONAS)
def test_default_spec_executes_through_trial_runner(capability, display_name, spec):
    """The default specs must actually RUN, not just schema-validate: the trial
    runner executes the llm_generate step on its fail-closed mock and reports
    "simulated" (NEVER "error" — a ${ref} that does not resolve against the
    blackboard is exactly the bug this guards against)."""
    import asyncio

    import pandas as pd

    from services.runtime.specs.trial import contract_trial_runner

    frame = pd.DataFrame({"text": ["hàng giao trễ, đóng gói tệ", "sản phẩm tốt"]})
    out = asyncio.run(contract_trial_runner(spec, {"records": frame}))
    assert out["status"] == "simulated", (display_name, out["output_summary"])
    assert "Mô phỏng" in out["output_summary"]


def test_classifier_pins_label_taxonomy_with_invariant_ac():
    acs = CLASSIFY_SPEC["acceptance_criteria"]
    assert acs, "classifier must carry a taxonomy AC"
    inv = [a for a in acs if a["kind"] == "invariant"]
    assert inv, "classifier must pin its label set with an invariant AC"
    # The taxonomy is enforced against an `isin([...])` membership check.
    assert "isin" in inv[0]["expect"]


# ── T-4.2: composer vocab lists llm_generate ─────────────────────────────────

def test_operation_synthesizer_vocab_includes_llm_generate():
    from services.runtime.ai import operation_synthesizer as osyn

    tool_desc = osyn.OPS_TOOL["input_schema"]["properties"]["operations"]["description"]
    assert "llm_generate" in tool_desc
    assert "llm_generate" in osyn._SYS


def test_spec_generator_vocab_includes_llm_generate():
    from services.runtime.ai import spec_generator as sgen

    ops_desc = (
        sgen.SPEC_TOOL_SCHEMA["input_schema"]["properties"]["skill_specs"]["items"]
        ["properties"]["operations"]["description"]
    )
    assert "llm_generate" in ops_desc
    assert "llm_generate" in sgen._SYSTEM_PROMPT


def test_spec_edit_proposer_vocab_includes_llm_generate():
    from services.runtime.ai import spec_edit_proposer as sedit

    assert "llm_generate" in sedit._EDIT_SYSTEM_PROMPT


# ── Display-name validator widening (still strict for malformed names) ───────

def test_persona_display_names_pass_validator():
    for _capability, display_name, _spec in _PERSONAS:
        assert _validate_display_name(display_name) == display_name


def test_display_name_validator_still_rejects_malformed():
    # Lowercase / empty / non-"An" / off-pattern names still rejected (regression).
    # "An ơn" exercises the Unicode trap: [À-Ỹ] spans lowercase codepoints, so the
    # validator's isupper() word check must catch a lowercase-diacritic word start.
    # bfed9a33 (#1710) raised MAX_WORDS 3 → 6: "too many words" is now one past the limit.
    from services.runtime.workers.persona_name import MAX_WORDS
    too_many = "An " + " ".join(["Từ"] * (MAX_WORDS + 1))
    for bad in ("lowercase", "an quang", "An tóm lược", too_many, "An ơn"):
        with pytest.raises(ValueError):
            _validate_display_name(bad)
    with pytest.raises(ValueError, match="cannot be empty"):
        _validate_display_name("")


def test_classify_feature_tier_registered():
    from services.runtime.ai.llm_service import _FEATURE_TIER

    assert _FEATURE_TIER.get("classify") == "light"
