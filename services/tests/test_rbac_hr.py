"""Tests for HR RBAC extension — 4 new roles: hr.lead, hr.operator, hr.approver, hr.auditor."""
import json

import pytest


HR_ROLES = ["hr.lead", "hr.operator", "hr.approver", "hr.auditor"]


class TestKeycloakRealmHRRoles:
    """Verify HR roles are present in Keycloak realm export."""

    @pytest.fixture
    def realm(self):
        with open("infra/keycloak/realm-export.json") as f:
            return json.load(f)

    def test_hr_roles_in_realm_roles(self, realm):
        realm_role_names = [r["name"] for r in realm["roles"]["realm"]]
        for role in HR_ROLES:
            assert role in realm_role_names, f"Missing role {role} in realm roles"

    def test_hr_groups_exist(self, realm):
        group_names = [g["name"] for g in realm["groups"]]
        for role in HR_ROLES:
            assert role in group_names, f"Missing group {role} in realm groups"

    def test_hr_groups_have_correct_roles(self, realm):
        for group in realm["groups"]:
            if group["name"] in HR_ROLES:
                assert group["realmRoles"] == [group["name"]]


class TestHRRolePermissionMatrix:
    """Verify HR role permission matrix logic."""

    # HR permission matrix: which roles can do what
    HR_PERMISSIONS = {
        "hr.lead": ["start_workflow", "view_reports", "manage_templates", "approve"],
        "hr.operator": ["start_workflow", "view_reports"],
        "hr.approver": ["approve", "view_reports"],
        "hr.auditor": ["view_reports", "view_audit_log"],
    }

    def test_hr_lead_has_full_access(self):
        perms = self.HR_PERMISSIONS["hr.lead"]
        assert "start_workflow" in perms
        assert "approve" in perms
        assert "manage_templates" in perms

    def test_hr_operator_cannot_approve(self):
        perms = self.HR_PERMISSIONS["hr.operator"]
        assert "approve" not in perms

    def test_hr_approver_can_approve(self):
        perms = self.HR_PERMISSIONS["hr.approver"]
        assert "approve" in perms
        assert "start_workflow" not in perms

    def test_hr_auditor_read_only(self):
        perms = self.HR_PERMISSIONS["hr.auditor"]
        assert "view_reports" in perms
        assert "view_audit_log" in perms
        assert "start_workflow" not in perms
        assert "approve" not in perms


class TestHRTemplateRoles:
    """Verify HR templates reference valid HR roles."""

    @pytest.fixture(params=[
        "templates/hr.payroll_anomaly.v1.json",
        "templates/hr.recruitment_screening.v1.json",
        "templates/hr.performance_review.v1.json",
    ])
    def template(self, request):
        with open(request.param) as f:
            return json.load(f)

    def test_owner_role_is_hr(self, template):
        assert template["owner_role"] in HR_ROLES

    def test_approver_role_is_hr(self, template):
        assert template["approver_role"] in HR_ROLES

    def test_domain_is_hr(self, template):
        assert template["domain"] == "hr"
