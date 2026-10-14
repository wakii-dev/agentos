"""Item C / R-C1 + R-C2 (architecture-honest-gaps-closeout §4.4): onboarding
data_analyzer + skeleton_generator are LLM-backed via LLMService with a heuristic
fallback.

Covered:
  - mock/keyless/fallback ⇒ heuristic output byte-identical (the *_mock modules).
  - LLMUnavailableError ⇒ profile/skeleton == heuristic output (fail-soft).
  - PII: raw sample values are REDACTED before reaching the (stubbed) LLM client.
  - inferred_vertical is set on the real (stubbed-LLM) path (heuristics never set it).
  - real-path enrichment AUGMENTS, never overrides a high-confidence regex pii_type.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.llm_service import LLMResponse, LLMUnavailableError
from services.runtime.onboarding import data_analyzer, data_analyzer_mock
from services.runtime.onboarding import skeleton_generator, skeleton_generator_mock
from services.runtime.onboarding.data_analyzer import analyze_csv, enrich_profile
from services.runtime.onboarding.skeleton_generator import generate_skeleton


SAMPLE_CSV = """employee_id,ho_ten,email,phone,salary,department,join_date
1,Nguyen Van A,nva@company.com,0912345678,15000000,Engineering,2023-01-15
2,Tran Thi B,ttb@company.com,0987654321,12000000,Marketing,2023-03-20
3,Le Van C,lvc@company.com,0911223344,18000000,Engineering,2022-06-01
"""


class _StubLLM:
    """Captures the prompt the gateway built + returns a scripted tool_input."""

    def __init__(self, tool_input):
        self._tool_input = tool_input
        self.seen: dict = {}

    def complete_with_tool(self, **kw):
        self.seen = kw
        ti = self._tool_input(kw) if callable(self._tool_input) else self._tool_input
        return LLMResponse(text="", model="stub", usage={}, latency_ms=1, tool_input=ti)


class _RaiseLLM:
    """A model that is always unavailable — exercises the fail-soft fallback."""

    def complete_with_tool(self, **kw):
        raise LLMUnavailableError("stub outage")


# ── *_mock heuristics pin the deterministic output ───────────────────────────


class TestDataAnalyzerMockHeuristics:
    def test_infer_dtype(self):
        assert data_analyzer_mock.infer_dtype(["1", "2", "3"]) == "integer"
        assert data_analyzer_mock.infer_dtype(["2024-01-01", "2024-02-02"]) == "date"

    def test_detect_pii_by_name_and_value(self):
        assert data_analyzer_mock.detect_pii("email_address", []) == "email"
        assert data_analyzer_mock.detect_pii("ho_ten", []) == "name"
        assert data_analyzer_mock.detect_pii(
            "contact", ["a@x.com", "b@x.com", "c@x.com"]
        ) == "email"
        assert data_analyzer_mock.detect_pii("amount", ["1", "2"]) is None

    def test_detect_fk(self):
        assert data_analyzer_mock.detect_fk("customer_id", "integer", 0.9) is True
        assert data_analyzer_mock.detect_fk("amount", "float", 0.9) is False

    def test_infer_entity_hints(self):
        assert "employee" in data_analyzer_mock.infer_entity_hints(["employee_id", "salary"])
        assert "invoice" in data_analyzer_mock.infer_entity_hints(["invoice_id", "hoa_don"])


class TestSkeletonMockHeuristics:
    def _profile(self):
        return {
            "columns": [
                {"name": "amount", "dtype": "float", "pii_type": None},
                {"name": "date", "dtype": "date", "pii_type": None},
                {"name": "email", "dtype": "string", "pii_type": "email"},
            ],
            "row_count": 10,
            "entity_hints": ["invoice"],
        }

    def test_heuristic_proposal_shape(self):
        prop = skeleton_generator_mock.heuristic_proposal(self._profile(), "finance")
        assert prop["templates"] and prop["rbac_roles"]
        assert any("invoice" in t["id"] for t in prop["templates"])
        assert "finance.admin" in prop["rbac_roles"]


# ── mock/keyless path is byte-identical (no model touched) ───────────────────


class TestMockPathDeterministic:
    def test_analyze_csv_keyless_equals_heuristic(self, monkeypatch):
        # Force the no-key auto-mock branch and prove no LLM is constructed.
        monkeypatch.setattr(data_analyzer, "_anthropic_key_configured", lambda: False)
        prof = analyze_csv(SAMPLE_CSV)
        assert prof.row_count == 3
        # heuristics set these; inferred_vertical stays "" (LLM-only field).
        assert prof.columns[1].pii_type == "name"   # ho_ten
        assert prof.columns[2].pii_type == "email"
        assert prof.inferred_vertical == ""
        assert "employee" in prof.entity_hints

    def test_explicit_mock_true_is_noop_enrich(self):
        prof = analyze_csv(SAMPLE_CSV, mock=True)
        assert prof.inferred_vertical == ""


# ── real path: redaction + augment + inferred_vertical ───────────────────────


class TestEnrichRealPath:
    def test_raw_sample_values_redacted_before_llm(self):
        """P0: the person's name 'Nguyen Van A' must NOT reach the LLM client raw."""
        prof = analyze_csv(SAMPLE_CSV, mock=True)  # build deterministically first
        # sanity: the raw name is in the profile sample values
        ho_ten_col = next(c for c in prof.columns if c.name == "ho_ten")
        assert any("Nguyen Van A" in v for v in ho_ten_col.sample_values)

        captured = {}

        def echo(kw):
            captured["user_prompt"] = kw["user_prompt"]
            return {"columns": [], "entity_hints": [], "inferred_vertical": "hr"}

        llm = _StubLLM(echo)
        enrich_profile(prof, tenant_id="t1", mock=False, llm=llm)

        prompt = captured["user_prompt"]
        # The masked identity is gone; a “«NAME_n»” sentinel is present instead.
        assert "Nguyen Van A" not in prompt
        assert "Tran Thi B" not in prompt
        assert "«" in prompt  # redaction sentinel reached the model, not the raw name

    def test_inferred_vertical_set_on_real_path(self):
        prof = analyze_csv(SAMPLE_CSV, mock=True)
        llm = _StubLLM({"columns": [], "entity_hints": ["employee"], "inferred_vertical": "hr"})
        enrich_profile(prof, tenant_id="t1", mock=False, llm=llm)
        assert prof.inferred_vertical == "hr"
        assert "employee" in prof.entity_hints

    def test_augment_not_override_high_confidence_pii(self):
        """LLM may NOT downgrade/override a regex-detected pii_type."""
        prof = analyze_csv(SAMPLE_CSV, mock=True)
        # The model wrongly claims the email column is 'none' and ho_ten is 'phone'.
        llm = _StubLLM({
            "columns": [
                {"name": "email", "pii_type": "none", "is_fk_candidate": False},
                {"name": "ho_ten", "pii_type": "phone", "is_fk_candidate": False},
                {"name": "department", "pii_type": "none", "is_fk_candidate": False},
            ],
            "entity_hints": [],
            "inferred_vertical": "hr",
        })
        enrich_profile(prof, tenant_id="t1", mock=False, llm=llm)
        email_col = next(c for c in prof.columns if c.name == "email")
        ho_ten_col = next(c for c in prof.columns if c.name == "ho_ten")
        assert email_col.pii_type == "email"   # kept (not nulled)
        assert ho_ten_col.pii_type == "name"   # kept (not overridden to phone)

    def test_augment_fills_gap_left_by_heuristic(self):
        prof = analyze_csv(SAMPLE_CSV, mock=True)
        dept_col = next(c for c in prof.columns if c.name == "department")
        assert dept_col.pii_type is None  # heuristic left it empty
        llm = _StubLLM({
            "columns": [{"name": "department", "pii_type": "none", "is_fk_candidate": True}],
            "entity_hints": [], "inferred_vertical": "hr",
        })
        enrich_profile(prof, tenant_id="t1", mock=False, llm=llm)
        dept_col = next(c for c in prof.columns if c.name == "department")
        assert dept_col.is_fk_candidate is True  # promoted by LLM
        assert any(f["column"] == "department" for f in prof.fk_candidates)

    def test_llm_unavailable_falls_back_to_heuristic(self):
        prof = analyze_csv(SAMPLE_CSV, mock=True)  # heuristic baseline
        baseline = prof.to_dict()
        # Re-enrich with an unavailable model — must equal the heuristic baseline.
        enrich_profile(prof, tenant_id="t1", mock=False, llm=_RaiseLLM())
        assert prof.to_dict() == baseline

    def test_leaked_sentinel_in_enrichment_is_not_persisted(self):
        """P0: a paraphrased redaction sentinel («NAME_n») in the model's output must
        be dropped, never persisted into a pii_type / entity_hint / inferred_vertical."""
        prof = analyze_csv(SAMPLE_CSV, mock=True)  # heuristic baseline
        baseline = prof.to_dict()
        # The model leaks an unrestorable sentinel into the entity hints + vertical.
        llm = _StubLLM({
            "columns": [{"name": "department", "pii_type": "name", "is_fk_candidate": True}],
            "entity_hints": ["«NAME_9» records"],
            "inferred_vertical": "hr",
        })
        enrich_profile(prof, tenant_id="t1", mock=False, llm=llm)
        # Fail-closed: the whole enrichment is dropped → profile == heuristic baseline.
        assert prof.to_dict() == baseline
        assert prof.inferred_vertical == ""
        assert not any("«" in h for h in prof.entity_hints)


# ── skeleton: real planner / repair / fallback ───────────────────────────────


class TestSkeletonRealPath:
    def _profile(self):
        return {
            "columns": [
                {"name": "amount", "dtype": "float", "pii_type": None},
                {"name": "date", "dtype": "date", "pii_type": None},
            ],
            "row_count": 100,
            "entity_hints": ["invoice"],
        }

    def test_keyless_equals_heuristic(self, monkeypatch):
        monkeypatch.setattr(skeleton_generator, "_anthropic_key_configured", lambda: False)
        result = generate_skeleton(self._profile(), vertical="finance")
        assert result.success is True
        assert result.cycles_used == 1
        # built from the heuristic proposal
        assert any("invoice" in t["id"] for t in result.pack.templates)
        assert "finance.admin" in result.pack.rbac_roles

    def test_real_planner_valid_first_cycle(self):
        proposal = {
            "templates": [{"id": "finance.x", "name": "X", "steps": ["a", "b"]}],
            "detectors": [],
            "transformers": [],
            "rbac_roles": ["finance.admin"],
        }
        llm = _StubLLM(proposal)
        result = generate_skeleton(self._profile(), vertical="finance", mock=False, llm=llm)
        assert result.success is True
        assert result.cycles_used == 1
        assert result.pack.templates[0]["id"] == "finance.x"

    def test_repair_cycle_then_success(self):
        # cycle 1: invalid (template with no steps) → repair → cycle 2 valid.
        calls = {"n": 0}

        def script(kw):
            calls["n"] += 1
            if calls["n"] == 1:
                return {"templates": [{"id": "finance.x", "steps": []}],
                        "rbac_roles": ["finance.admin"]}
            # repair payload must carry the validation errors
            assert "validation_errors" in kw["user_prompt"]
            return {"templates": [{"id": "finance.x", "steps": ["a"]}],
                    "rbac_roles": ["finance.admin"]}

        llm = _StubLLM(script)
        result = generate_skeleton(self._profile(), vertical="finance", mock=False, llm=llm)
        assert result.success is True
        assert result.cycles_used == 2

    def test_still_invalid_after_repair_falls_back_to_heuristic(self):
        # Always returns an invalid proposal → after the one repair cycle, fall back.
        llm = _StubLLM({"templates": [], "rbac_roles": []})
        result = generate_skeleton(self._profile(), vertical="finance", mock=False, llm=llm)
        assert result.success is True  # heuristic fallback is valid
        assert result.cycles_used == 1  # heuristic path reports 1
        assert any("invoice" in t["id"] for t in result.pack.templates)

    def test_llm_unavailable_falls_back_to_heuristic(self):
        result = generate_skeleton(
            self._profile(), vertical="finance", mock=False, llm=_RaiseLLM()
        )
        assert result.success is True
        assert result.cycles_used == 1
        assert "finance.admin" in result.pack.rbac_roles

    def test_planner_payload_redacts_profile(self):
        """Profile sample values reaching the planner are redacted by the gateway."""
        profile = self._profile()
        profile["columns"].append(
            {"name": "vendor", "dtype": "string", "pii_type": None,
             "sample_values": ["Nguyen Van A"]}
        )
        captured = {}

        def echo(kw):
            captured["user_prompt"] = kw["user_prompt"]
            return {"templates": [{"id": "finance.x", "steps": ["a"]}],
                    "rbac_roles": ["finance.admin"]}

        # Note: skeleton payload sends the whole profile_dict; sample_values inside it
        # must be masked before reaching the model.
        llm = _StubLLM(echo)
        generate_skeleton(profile, vertical="finance", mock=False, llm=llm)
        assert "Nguyen Van A" not in captured["user_prompt"]
