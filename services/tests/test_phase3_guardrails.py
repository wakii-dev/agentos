"""Phase 3 policy, fetch worker, and evidence bundle guardrails."""
from __future__ import annotations

import pytest

from services.runtime.workers.fetch_worker import FetchWorker, FetchRequest
from services.runtime.activities.tax import resubmit_invoices
from services.runtime.browser_worker import BrowserWorker
from services.runtime.session_vault import SessionVault


@pytest.mark.asyncio
async def test_fetch_worker_uses_policy_and_returns_evidence(tmp_path):
    vault = SessionVault(tmp_path / "vault")
    vault.put("cqt", b'{"cookies":[]}', actor="finance.lead")
    worker = FetchWorker(BrowserWorker(vault))
    result = await worker.fetch_invoice(FetchRequest(
        url="https://portal.local/invoices/1",
        auth_key="cqt",
        extract={"selector": "#invoice"},
        actor="finance.lead",
        roles=["finance.tax_lead"],
        task_id="task_1",
    ))
    assert result["ok"] is True
    assert result["evidence"]["correlation_id"] == "task_1"
    assert result["evidence"]["dom_snapshot"]
    assert result["evidence"]["network_log"]


@pytest.mark.asyncio
async def test_fetch_worker_denies_disallowed_role(tmp_path):
    vault = SessionVault(tmp_path / "vault")
    vault.put("cqt", b'{"cookies":[]}', actor="finance.lead")
    worker = FetchWorker(BrowserWorker(vault))
    with pytest.raises(PermissionError):
        await worker.fetch_invoice(FetchRequest(
            url="https://portal.local/invoices/1",
            auth_key="cqt",
            extract={},
            actor="finance.approver",
            roles=["finance.approver"],
            task_id="task_2",
        ))


@pytest.mark.asyncio
async def test_live_resubmit_activity_passes_approval_token(tmp_path, monkeypatch):
    import pickle
    from types import SimpleNamespace

    async def _fake_search_invalid(self, invoice_type, start_date, end_date):
        return [{"id": "1"}, {"id": "2"}]

    monkeypatch.setenv("FRTAI_RESUBMIT_LIVE", "1")
    monkeypatch.setattr(
        "services.domain.tax_reconciliation.einvoice.portal.EinvoicePortal.search_invalid",
        _fake_search_invalid,
    )
    ref = tmp_path / "logic.pkl"
    ref.write_bytes(pickle.dumps(SimpleNamespace(total_flagged=2)))
    result = await resubmit_invoices(
        {"inputs": {"tu_ngay": "01/05/2026", "den_ngay": "07/05/2026"},
         "approval_id": "appr_1"},
        chain="fptshop",
        logic_result={"ref": str(ref)},
    )
    assert result["submitted"] is True
    assert result["affected"] == 2
