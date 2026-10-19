"""SessionVaultPolicy action-role checks — now matrix-backed (config-sot).

Regression history:
  - test_run was once missing from the hardcoded ACTION_ROLES → "unknown action".
  - Then test_run was finance-only → a team-builder (builder.finance) who recorded
    a session got 403 "role not allowed for test_run" when validating it (the
    silent "Đã dừng" / test-run 403 on CI).

Fix: the role sets moved into the RBAC matrix (permission keys session_vault.*).
read + test_run are OPEN to any authenticated role — recording capture and its
test-run/review are ONE self-service workflow, and SessionVault.get still enforces
tenant + ownership (a human only reads their OWN session). Run-time actions
(fetch_invoice, resubmit) stay finance/approver-scoped.
"""
from services.runtime.policy import SessionVaultPolicy


def _allowed(action: str, roles: list[str]) -> bool:
    return SessionVaultPolicy().can_access(
        actor="u", roles=roles, task_id="t", action=action, key="k"
    ).allowed


def test_test_run_open_to_any_authenticated_role():
    # A team-builder who recorded the session must be able to validate it
    # (regression: builder.finance/workflow.publish got 403 "role not allowed").
    assert _allowed("test_run", ["builder.finance"])
    assert _allowed("test_run", ["workflow.publish"])
    assert _allowed("test_run", ["finance.tax_lead"])
    assert _allowed("test_run", ["finance.operator"])
    assert _allowed("test_run", ["finance.approver"])
    assert _allowed("test_run", ["platform.admin"])


def test_read_open_to_any_authenticated_role():
    assert _allowed("read", ["builder.finance"])
    assert _allowed("read", ["finance.auditor"])
    assert _allowed("read", ["platform.admin"])


def test_fetch_invoice_stays_finance_scoped():
    # Run-time fetch is NOT widened. The worker runtime performs real fetches via the
    # SERVICE path (which skips this human gate); a human builder must not trigger a
    # real fetch through the vault gate.
    assert _allowed("fetch_invoice", ["finance.tax_lead"])
    assert _allowed("fetch_invoice", ["finance.operator"])
    assert _allowed("fetch_invoice", ["platform.admin"])
    assert not _allowed("fetch_invoice", ["builder.finance"])
    assert not _allowed("fetch_invoice", ["finance.approver"])


def test_resubmit_stays_approver_scoped():
    assert _allowed("resubmit", ["finance.approver"])
    assert _allowed("resubmit", ["platform.admin"])
    assert not _allowed("resubmit", ["builder.finance"])
    assert not _allowed("resubmit", ["finance.operator"])


def test_unknown_action_still_denied():
    assert not _allowed("definitely_not_an_action", ["platform.admin"])


def test_missing_actor_or_task_denied():
    assert not SessionVaultPolicy().can_access(
        actor=None, roles=["platform.admin"], task_id="t", action="read", key="k"
    ).allowed
    assert not SessionVaultPolicy().can_access(
        actor="u", roles=["platform.admin"], task_id=None, action="read", key="k"
    ).allowed
