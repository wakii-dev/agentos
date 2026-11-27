"""W5 price-intelligence personas + spec template (spec: teams-new-ai-native-redesign T-5.2).

Deterministic, no network, no LLM key. Asserts:

  * the 2 personas (An Dò Giá / An So Giá) register into a WorkerRegistry and resolve
    by capability (``fetch.competitor_prices`` / ``compare.prices``), are part of the
    canonical seed roster (so GET /workers surfaces them), and registration is
    idempotent;
  * the roster count is 29 after the +2 (27 W4 → 29 W5);
  * An Dò Giá's default spec validates, uses skill_type ``fetch``, and its step binds
    to the SHARED ``fetch_competitor_prices`` activity + the contract columns;
  * An So Giá's default spec validates and COMPOSES reconcile → detect → report (plus
    a W4 ``llm_generate`` narrative); its compose pipeline actually RUNS — undercut
    detection fires on a fixture and the trial reports "simulated" (the llm step
    never calls the real model on sample data);
  * the price-intel spec template wires An Dò Giá → An So Giá and compiles with every
    spec bound to its graph node.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.workers.worker_seed import register_all_rosters
from services.runtime.workers.registry import WorkerRegistry
from services.runtime.workers.bootstrap_price_intel import (
    COMPARE_PRICES_CAPABILITY,
    COMPARE_PRICES_SPEC,
    COMPETITOR_PRICE_COLUMNS,
    COMPETITOR_PRICES_TABLE,
    FETCH_COMPETITOR_PRICES_ACTIVITY,
    FETCH_COMPETITOR_PRICES_CAPABILITY,
    FETCH_PRICES_SPEC,
    OUR_PRICES_TABLE,
    PRICE_INTEL_SKILL_SPECS,
    PRICE_INTEL_DEFAULT_SPECS,
    PRICE_INTEL_GRAPH,
    UNDERCUT_RATIO,
    register_price_intel_workers,
)
from services.runtime.specs.validator import validate_skill_spec

_PERSONAS = (
    (FETCH_COMPETITOR_PRICES_CAPABILITY, "An Dò Giá", FETCH_PRICES_SPEC),
    (COMPARE_PRICES_CAPABILITY, "An So Giá", COMPARE_PRICES_SPEC),
)

# The canonical full roster size: 27 (W4) → 29 (+2 price-intel, W5) → 33 (+4
# marketing personas, W6) → 34 (+1 ``automation_portal_api`` "An Cổng", HR-07b a7598d39,
# #2319). ``register_all_rosters`` returns the whole roster, so this
# tracks the latest total (the +2 W5 increment is asserted in
# ``test_personas_register_and_resolve_by_capability`` against ``register_price_intel_workers``).
_EXPECTED_ROSTER = 34


# ── T-5.2: personas register + resolve by capability ─────────────────────────

def test_personas_register_and_resolve_by_capability():
    reg = WorkerRegistry()
    count = register_price_intel_workers(reg)
    assert count == 2
    for capability, display_name, _spec in _PERSONAS:
        found = reg.find_by_capability(capability)
        assert [s.display_name for s in found] == [display_name], (
            f"{capability} should resolve to exactly {display_name!r}"
        )


def test_persona_registration_is_idempotent():
    reg = WorkerRegistry()
    register_price_intel_workers(reg)
    register_price_intel_workers(reg)  # upsert — must not duplicate
    assert len(reg.list_all()) == 2


def test_personas_are_in_the_canonical_seed_roster():
    """The catalog (registry roster surfaced by GET /workers) lists both personas."""
    reg = WorkerRegistry()
    register_all_rosters(reg)
    display_names = {s.display_name for s in reg.list_all()}
    for _capability, display_name, _spec in _PERSONAS:
        assert display_name in display_names


def test_full_roster_count():
    """The price-intel personas are part of the canonical full roster (now 34: W6 +4
    marketing, HR-07b +1 portal-API reader; the W5 +2 increment is asserted separately)."""
    reg = WorkerRegistry()
    n = register_all_rosters(reg)
    assert n == _EXPECTED_ROSTER, f"roster has {n} workers, expected {_EXPECTED_ROSTER}"


# ── T-5.2: default specs validate ────────────────────────────────────────────

@pytest.mark.parametrize("capability,display_name,spec", _PERSONAS)
def test_default_spec_validates(capability, display_name, spec):
    result = validate_skill_spec(spec)
    assert result.ok, [str(e) for e in result.errors]


def test_default_spec_registry_maps_capability_to_spec():
    assert set(PRICE_INTEL_DEFAULT_SPECS) == {
        FETCH_COMPETITOR_PRICES_CAPABILITY, COMPARE_PRICES_CAPABILITY,
    }
    for _capability, spec in PRICE_INTEL_DEFAULT_SPECS.items():
        assert validate_skill_spec(spec).ok


# ── An Dò Giá: fetch skill_type + the shared activity/columns contract ────────

def test_fetch_persona_uses_fetch_skill_type_and_activity():
    assert FETCH_PRICES_SPEC["skill_type"] == "fetch"
    ops = FETCH_PRICES_SPEC["operations"]
    assert [o["kind"] for o in ops] == ["fetch"], "An Dò Giá's single step is a fetch op"
    fetch_op = ops[0]
    # source=live → the executor threads the fetch_competitor_prices activity output
    # in; the binding is documented on the op so the crawler lane + executor agree.
    assert fetch_op["params"]["source"] == "live"
    assert fetch_op["params"]["access_method"] == FETCH_COMPETITOR_PRICES_ACTIVITY
    assert FETCH_COMPETITOR_PRICES_ACTIVITY == "fetch_competitor_prices"


def test_contract_columns_are_the_shared_price_record_shape():
    # The crawler lane OWNS these columns; this lane references them verbatim.
    assert COMPETITOR_PRICE_COLUMNS == (
        "sku", "competitor", "price", "currency", "url", "fetched_at",
    )


# ── An So Giá: reconcile → detect → report compose (the quick win) ───────────

def test_compare_persona_composes_reconcile_detect_report():
    assert COMPARE_PRICES_SPEC["skill_type"] == "reconcile"
    kinds = [o["kind"] for o in COMPARE_PRICES_SPEC["operations"]]
    # Reuses the existing op kinds: reconcile (our vs competitor) → detect (undercut)
    # → llm_generate (W4 narrative) → report. No new op kind.
    assert kinds == ["reconcile", "detect", "llm_generate", "report"]


def test_compare_persona_reconciles_our_price_vs_competitor_by_sku():
    recon = COMPARE_PRICES_SPEC["operations"][0]
    assert recon["kind"] == "reconcile"
    p = recon["params"]
    assert p["left_ref"] == OUR_PRICES_TABLE
    assert p["right_ref"] == COMPETITOR_PRICES_TABLE
    assert p["key"] == ["sku"]
    assert p["compare_fields"] == ["price"]


def test_compare_persona_detect_flags_undercut():
    """The detect op's predicate flags a competitor at/below 95 % of our price."""
    detect_op = COMPARE_PRICES_SPEC["operations"][1]
    assert detect_op["kind"] == "detect"
    pred = detect_op["params"]["checks"][0]["predicate"]
    assert "price_right" in pred and "price_left" in pred
    assert str(UNDERCUT_RATIO) in pred


def test_compare_pipeline_runs_and_detects_undercut():
    """The reconcile + detect ops actually RUN: a competitor undercutting one SKU is
    flagged; a competitor at/above our price is not. Proves the compose is wired, not
    just schema-valid."""
    from services.runtime.operations.detect import execute as detect_exec
    from services.runtime.operations.reconcile import execute as reconcile_exec
    from services.runtime.specs.expr_engine import ExprEngine
    from services.runtime.operations.base import OpContext

    our = pd.DataFrame({"sku": ["P001", "P002", "P003"], "price": [100.0, 200.0, 300.0]})
    comp = pd.DataFrame({
        "sku": ["P001", "P002", "P003"],
        "competitor": ["X", "X", "X"],
        "price": [80.0, 210.0, 300.0],  # P001 undercut (-20%), P002/P003 not
        "currency": ["VND"] * 3, "url": ["u"] * 3, "fetched_at": ["t"] * 3,
    })
    ctx = OpContext(expr=ExprEngine())
    recon_params = COMPARE_PRICES_SPEC["operations"][0]["params"]
    joined = asyncio.run(reconcile_exec(recon_params, {"left": our, "right": comp}, ctx))
    assert {"price_left", "price_right", "_match"} <= set(joined.columns)

    detect_params = COMPARE_PRICES_SPEC["operations"][1]["params"]
    findings = asyncio.run(detect_exec(detect_params, joined, ctx))
    # Exactly one undercut finding (P001); the predicate id is preserved.
    assert len(findings) == 1, findings.to_dict("records")
    assert findings.iloc[0]["check_id"] == "competitor_undercut"


def test_compare_persona_trial_is_simulated_not_error():
    """The default spec must RUN through the trial runner (reconcile/detect/report on
    real frames) and report "simulated" because the llm_generate narrative step mocks
    on sample data — never "error" (a broken ${ref} or column mismatch would surface
    here)."""
    from services.runtime.specs.trial import contract_trial_runner

    our = pd.DataFrame({"sku": ["P001", "P002"], "price": [100.0, 200.0]})
    comp = pd.DataFrame({
        "sku": ["P001", "P002"], "competitor": ["X", "X"],
        "price": [80.0, 200.0], "currency": ["VND"] * 2,
        "url": ["u"] * 2, "fetched_at": ["t"] * 2,
    })
    out = asyncio.run(contract_trial_runner(
        COMPARE_PRICES_SPEC, {OUR_PRICES_TABLE: our, COMPETITOR_PRICES_TABLE: comp},
    ))
    assert out["status"] == "simulated", out["output_summary"]
    assert "Mô phỏng" in out["output_summary"]


# ── Spec template: An Dò Giá → An So Giá (fetch → compare) ───────────────────

def test_template_wires_fetch_into_compare():
    node_ids = [n["id"] for n in PRICE_INTEL_GRAPH["nodes"]]
    assert node_ids == ["an_do_gia", "an_so_gia"]
    assert PRICE_INTEL_GRAPH["edges"] == [
        {"source": "an_do_gia", "target": "an_so_gia"}
    ]
    # The downstream input name matches the upstream output name (the cross-worker
    # wiring convention), so the comparator consumes the crawled competitor prices.
    fetch_out = {o["name"] for o in FETCH_PRICES_SPEC["outputs"]}
    compare_in = {i["name"] for i in COMPARE_PRICES_SPEC["inputs"]}
    assert COMPETITOR_PRICES_TABLE in fetch_out
    assert COMPETITOR_PRICES_TABLE in compare_in


def test_template_compiles_with_every_spec_bound():
    """The team template builds a WorkflowDefinition with EACH spec bound to its node
    (an unbound spec would silently no-op)."""
    from services.tests.fixtures.usecases._harness import build_team

    definition = build_team(
        PRICE_INTEL_GRAPH["nodes"], PRICE_INTEL_GRAPH["edges"], PRICE_INTEL_SKILL_SPECS,
        workflow_id="price_intel_team", name="price intel", domain="finance",
    )
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(PRICE_INTEL_SKILL_SPECS)


def test_every_template_spec_is_valid():
    for spec in PRICE_INTEL_SKILL_SPECS:
        result = validate_skill_spec(spec)
        assert result.ok, (
            f"{spec['worker_id']} invalid: {[str(e) for e in result.errors]}"
        )
