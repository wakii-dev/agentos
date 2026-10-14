"""End-to-end test for auto-onboarding wizard.

Full flow: upload sample CSV → analyze → suggest pack → generate skeleton →
generate workflow → suggest redaction → generate eval → submit for review →
admin approves → pack written + workflow registered.
"""
import pytest

from services.runtime.onboarding.data_analyzer import analyze_csv
from services.runtime.onboarding.pack_suggester import suggest_pack
from services.runtime.onboarding.skeleton_generator import generate_skeleton
from services.runtime.onboarding.workflow_draft_generator import generate_workflow_draft
from services.runtime.onboarding.redaction_suggester import suggest_redaction
from services.runtime.onboarding.eval_set_generator import generate_eval_set
from services.runtime.onboarding.review_gate import ReviewGate, SessionState


SAMPLE_CSV = """employee_id,ho_ten,email,phone,salary,department,join_date
1,Nguyen Van A,nva@company.com,0912345678,15000000,Engineering,2023-01-15
2,Tran Thi B,ttb@company.com,0987654321,12000000,Marketing,2023-03-20
3,Le Van C,lvc@company.com,0911223344,18000000,Engineering,2022-06-01
4,Pham Thi D,ptd@company.com,0933445566,14000000,HR,2023-07-10
5,Hoang Van E,hve@company.com,0955667788,16000000,Finance,2021-11-05
"""


class TestOnboardingE2E:
    def test_full_flow_hr_domain(self):
        """Complete onboarding flow for HR/payroll domain."""
        # Step 1: Create session
        gate = ReviewGate()
        session = gate.create_session("e2e_test_1", "tenant_fpt")
        assert session.state == SessionState.CREATED

        # Step 2: Analyze sample data
        gate.transition("e2e_test_1", SessionState.ANALYZING, actor="user")
        profile = analyze_csv(SAMPLE_CSV)
        assert profile.row_count == 5
        assert len(profile.columns) == 7
        assert len(profile.pii_candidates) >= 2  # email, phone, name
        assert "employee" in profile.entity_hints
        profile_dict = profile.to_dict()

        # Step 3: Suggest pack
        gate.transition("e2e_test_1", SessionState.SUGGESTED, actor="system")
        suggestion = suggest_pack(profile_dict, intent="process monthly payroll for employees")
        assert suggestion.vertical == "hr"
        assert suggestion.confidence > 0.3

        # Step 4: Generate skeleton
        result = generate_skeleton(
            profile_dict, vertical=suggestion.vertical,
            intent="HR payroll processing", pack_name="fpt_hr_payroll",
        )
        assert result.success is True
        assert result.pack is not None
        assert result.pack.name == "fpt_hr_payroll"
        assert result.pack.vertical == "hr"
        assert len(result.pack.templates) >= 1
        assert len(result.pack.rbac_roles) >= 3
        skeleton_dict = result.pack.to_dict()

        # Step 5: Generate workflow draft
        draft = generate_workflow_draft(skeleton_dict, profile_dict)
        assert draft.valid is True
        assert draft.workflow_dsl.get("version") == 2
        assert len(draft.workflow_dsl.get("nodes", [])) >= 2

        # Step 6: Suggest redaction policies
        redaction = suggest_redaction(profile_dict, vertical="hr")
        assert len(redaction.policies) >= 2  # email + phone at minimum
        assert len(redaction.vertical_policies) > 0  # HR-specific

        # Step 7: Generate eval set
        eval_set = generate_eval_set(profile_dict, skeleton_dict)
        assert len(eval_set.pairs) >= 1

        # Step 8: Submit for review
        gate.transition("e2e_test_1", SessionState.DRAFT, actor="system")
        gate.transition("e2e_test_1", SessionState.REVIEW_PENDING, actor="user")
        assert session.state == SessionState.REVIEW_PENDING

        # Step 9: Admin reviews queue
        queue = gate.list_review_queue(tenant_id="tenant_fpt")
        assert len(queue) == 1
        assert queue[0].session_id == "e2e_test_1"

        # Step 10: Admin approves
        assert gate.approve("e2e_test_1", actor="admin", reason="Looks good") is True
        assert session.state == SessionState.APPROVED

        # Verify audit trail
        assert len(session.audit_log) >= 5

    def test_full_flow_finance_domain(self):
        """Complete onboarding flow for finance domain."""
        finance_csv = """invoice_id,tax_amount,payment_date,vendor_name,vendor_mst
INV001,5000000,2024-01-15,Cong ty ABC,0123456789
INV002,3000000,2024-02-20,Cong ty XYZ,9876543210
INV003,7500000,2024-03-10,Cong ty DEF,1122334455
"""
        gate = ReviewGate()
        session = gate.create_session("e2e_finance", "tenant_fpt")
        gate.transition("e2e_finance", SessionState.ANALYZING)

        profile = analyze_csv(finance_csv)
        assert profile.row_count == 3
        assert "invoice" in profile.entity_hints
        profile_dict = profile.to_dict()

        gate.transition("e2e_finance", SessionState.SUGGESTED)
        suggestion = suggest_pack(profile_dict, intent="reconcile tax invoices")
        assert suggestion.vertical == "finance"

        result = generate_skeleton(profile_dict, vertical="finance", intent="tax reconciliation")
        assert result.success is True
        assert result.pack.vertical == "finance"

        draft = generate_workflow_draft(result.pack.to_dict(), profile_dict)
        assert draft.valid is True

        redaction = suggest_redaction(profile_dict, vertical="finance")
        assert len(redaction.policies) >= 1  # tax_id at minimum

        gate.transition("e2e_finance", SessionState.DRAFT)
        gate.transition("e2e_finance", SessionState.REVIEW_PENDING)
        gate.approve("e2e_finance", actor="admin")
        assert session.state == SessionState.APPROVED

    def test_rejection_and_retry(self):
        """Test rejection flow with retry."""
        gate = ReviewGate()
        session = gate.create_session("e2e_reject", "tenant_fpt")
        gate.transition("e2e_reject", SessionState.ANALYZING)
        gate.transition("e2e_reject", SessionState.SUGGESTED)
        gate.transition("e2e_reject", SessionState.DRAFT)
        gate.transition("e2e_reject", SessionState.REVIEW_PENDING)

        # Reject
        gate.reject("e2e_reject", actor="admin", reason="Needs more data")
        assert session.state == SessionState.REJECTED

        # Retry
        gate.transition("e2e_reject", SessionState.ANALYZING, actor="user")
        assert session.state == SessionState.ANALYZING

    def test_json_input(self):
        """Test with JSON input format."""
        json_data = '[{"product_id": "P001", "name": "Widget", "price": 50000, "stock": 100}]'
        profile = analyze_csv.__module__  # Just verify import works
        from services.runtime.onboarding.data_analyzer import analyze_json
        profile = analyze_json(json_data)
        assert profile.row_count == 1
        assert "product" in profile.entity_hints
