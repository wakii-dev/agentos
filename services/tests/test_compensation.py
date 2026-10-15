"""Tests for the risky-action compensation (saga) layer — A4.

A ``risky_action`` (An Long resubmitting e-invoices to the tax authority) is an
externally-visible, non-trivially-reversible side effect. The forward path is
already gated (policy + pre-action audit + idempotency + human approval). A4
closes the *reverse* gap: a recorded, approval-gated, idempotent compensating
action so an operator can undo a mistaken live action.

These tests cover three layers:
  1. The domain-agnostic CompensationManager (dry-run/live/approval/idempotency).
  2. The e-invoice cancellation compensator (scope = recorded invoice IDs).
  3. The end-to-end activity flow: ``resubmit_invoices`` records an effect that
     ``cancel_resubmitted_invoices`` can later undo.
"""
from __future__ import annotations

import asyncio
import pickle

import pytest

from services.runtime.workers.compensation import (
    ApprovalRequired,
    CompensationManager,
    CompensationRegistry,
    CompensationResult,
    EffectLedger,
    NoCompensator,
    get_compensation_manager,
    get_compensation_registry,
    reset_compensation_state,
)


@pytest.fixture(autouse=True)
def _clean_ledger():
    """Each test starts with an empty in-memory ledger (registry persists)."""
    reset_compensation_state()
    yield
    reset_compensation_state()


def _stub_compensator():
    """A compensator that records each call and reports what it 'reversed'."""
    calls: list[dict] = []

    def comp(effect: dict, *, dry_run: bool) -> CompensationResult:
        calls.append({"effect": effect, "dry_run": dry_run})
        ids = list(effect.get("invoice_ids", []))
        return CompensationResult(
            status="dry_run" if dry_run else "compensated",
            affected=len(ids),
            dry_run=dry_run,
            message=("would reverse" if dry_run else "reversed"),
            metadata={"invoice_ids": ids},
        )

    return comp, calls


# ── CompensationManager core semantics ──────────────────────────────────────


class TestCompensationManager:
    def _manager(self):
        registry = CompensationRegistry()
        ledger = EffectLedger()
        comp, calls = _stub_compensator()
        registry.register("cap.x", comp)
        return CompensationManager(registry, ledger), ledger, calls

    def test_no_effect_returns_no_effect_status(self):
        mgr, _ledger, _calls = self._manager()
        result = mgr.compensate("run-empty", capability="cap.x")
        assert result.status == "no_effect"
        assert result.dry_run is True

    def test_dry_run_does_not_require_approval_and_leaves_effect_open(self):
        mgr, ledger, calls = self._manager()
        mgr.record_effect("run-1", "cap.x", "inv-1", {"invoice_ids": ["a", "b"]}, live=True)

        result = mgr.compensate("run-1", capability="cap.x")  # dry_run default

        assert result.status == "dry_run"
        assert result.affected == 2
        assert calls[0]["dry_run"] is True
        # Effect stays uncompensated so the operator can still do the real undo.
        assert ledger.latest_uncompensated("run-1", "cap.x") is not None

    def test_live_undo_requires_approval(self):
        mgr, _ledger, _calls = self._manager()
        mgr.record_effect("run-2", "cap.x", "inv-1", {"invoice_ids": ["a"]}, live=True)

        with pytest.raises(ApprovalRequired):
            mgr.compensate("run-2", capability="cap.x", dry_run=False, approval_granted=False)

    def test_live_undo_with_approval_consumes_effect(self):
        mgr, ledger, calls = self._manager()
        mgr.record_effect("run-3", "cap.x", "inv-1", {"invoice_ids": ["a", "b", "c"]}, live=True)

        result = mgr.compensate(
            "run-3", capability="cap.x", dry_run=False, approval_granted=True
        )

        assert result.status == "compensated"
        assert result.affected == 3
        assert calls[0]["dry_run"] is False
        # A real undo consumes the effect.
        assert ledger.latest_uncompensated("run-3", "cap.x") is None

    def test_idempotent_repeat_live_undo_is_no_op(self):
        mgr, _ledger, calls = self._manager()
        mgr.record_effect("run-4", "cap.x", "inv-1", {"invoice_ids": ["a"]}, live=True)

        first = mgr.compensate("run-4", capability="cap.x", dry_run=False, approval_granted=True)
        second = mgr.compensate("run-4", capability="cap.x", dry_run=False, approval_granted=True)

        assert first.status == "compensated"
        assert second.status == "already_compensated"
        # Compensator only invoked once — the second call short-circuits.
        assert len(calls) == 1

    def test_concurrent_live_undo_fires_compensator_once(self):
        """TOCTOU guard: two threads undoing the SAME run concurrently must not
        both file the real cancellation notice. The slow compensator blocks long
        enough that, without the atomic claim, both callers would pass the
        read-then-act check; with it, exactly one claims the effect."""
        import threading
        import time

        registry = CompensationRegistry()
        ledger = EffectLedger()
        calls: list[bool] = []
        entered = threading.Event()

        def slow_comp(effect: dict, *, dry_run: bool) -> CompensationResult:
            entered.set()
            time.sleep(0.05)  # widen the TOCTOU window
            calls.append(dry_run)
            return CompensationResult(status="compensated", affected=1, dry_run=dry_run)

        registry.register("cap.x", slow_comp)
        mgr = CompensationManager(registry, ledger)
        mgr.record_effect("run-race", "cap.x", "inv-1", {"invoice_ids": ["a"]}, live=True)

        results: list[CompensationResult] = []

        def undo():
            results.append(
                mgr.compensate("run-race", capability="cap.x", dry_run=False, approval_granted=True)
            )

        t1 = threading.Thread(target=undo)
        t2 = threading.Thread(target=undo)
        t1.start()
        entered.wait(timeout=1)  # ensure t1 has claimed + entered the compensator
        t2.start()
        t1.join()
        t2.join()

        # The real cancellation ran exactly once.
        assert calls == [False], calls
        statuses = sorted(r.status for r in results)
        assert statuses == ["already_compensated", "compensated"], statuses

    def test_blocked_live_undo_leaves_effect_undoable(self):
        """A live compensator that returns 'blocked' (e.g. portal error) must NOT
        consume the effect — otherwise a failed undo would be permanently
        un-retryable. The claim is released so a later undo can succeed."""
        registry = CompensationRegistry()
        ledger = EffectLedger()
        outcomes = iter(["blocked", "compensated"])

        def flaky(effect: dict, *, dry_run: bool) -> CompensationResult:
            return CompensationResult(status=next(outcomes), affected=1, dry_run=dry_run)

        registry.register("cap.x", flaky)
        mgr = CompensationManager(registry, ledger)
        mgr.record_effect("run-blocked", "cap.x", "inv-1", {"invoice_ids": ["a"]}, live=True)

        first = mgr.compensate("run-blocked", capability="cap.x", dry_run=False, approval_granted=True)
        assert first.status == "blocked"
        # Effect must remain undoable after a blocked attempt.
        assert ledger.latest_uncompensated("run-blocked", "cap.x") is not None

        second = mgr.compensate("run-blocked", capability="cap.x", dry_run=False, approval_granted=True)
        assert second.status == "compensated"
        assert ledger.latest_uncompensated("run-blocked", "cap.x") is None

    def test_dry_run_then_live_undo_runs_compensator_twice(self):
        mgr, _ledger, calls = self._manager()
        mgr.record_effect("run-5", "cap.x", "inv-1", {"invoice_ids": ["a"]}, live=True)

        dry = mgr.compensate("run-5", capability="cap.x")
        live = mgr.compensate("run-5", capability="cap.x", dry_run=False, approval_granted=True)

        assert dry.status == "dry_run"
        assert live.status == "compensated"
        assert [c["dry_run"] for c in calls] == [True, False]

    def test_missing_compensator_raises(self):
        registry = CompensationRegistry()
        ledger = EffectLedger()
        mgr = CompensationManager(registry, ledger)
        mgr.record_effect("run-6", "cap.unknown", "inv-1", {"invoice_ids": ["a"]}, live=True)

        with pytest.raises(NoCompensator):
            mgr.compensate("run-6", capability="cap.unknown")

    def test_latest_uncompensated_filters_by_capability(self):
        registry = CompensationRegistry()
        ledger = EffectLedger()
        comp, _calls = _stub_compensator()
        registry.register("cap.a", comp)
        registry.register("cap.b", comp)
        mgr = CompensationManager(registry, ledger)

        mgr.record_effect("run-7", "cap.a", "i1", {"invoice_ids": ["a"]}, live=True)
        mgr.record_effect("run-7", "cap.b", "i2", {"invoice_ids": ["b"]}, live=True)

        entry = ledger.latest_uncompensated("run-7", "cap.a")
        assert entry is not None and entry.capability == "cap.a"


# ── EffectLedger persistence hook + listing ─────────────────────────────────


class TestEffectLedger:
    def test_list_effects_reports_compensated_flag(self):
        registry = CompensationRegistry()
        ledger = EffectLedger()
        comp, _calls = _stub_compensator()
        registry.register("cap.x", comp)
        mgr = CompensationManager(registry, ledger)

        mgr.record_effect("run-8", "cap.x", "i1", {"invoice_ids": ["a"]}, live=True)
        mgr.compensate("run-8", capability="cap.x", dry_run=False, approval_granted=True)

        effects = ledger.list_effects("run-8")
        assert len(effects) == 1
        assert effects[0]["compensated"] is True
        assert effects[0]["capability"] == "cap.x"

    def test_persistence_hook_invoked_on_record_and_compensate(self):
        events: list[tuple[str, str]] = []
        registry = CompensationRegistry()
        ledger = EffectLedger()
        ledger._persistence_callback = lambda rid, action, data: events.append((rid, action))
        comp, _calls = _stub_compensator()
        registry.register("cap.x", comp)
        mgr = CompensationManager(registry, ledger)

        mgr.record_effect("run-9", "cap.x", "i1", {"invoice_ids": ["a"]}, live=True)
        mgr.compensate("run-9", capability="cap.x", dry_run=False, approval_granted=True)

        actions = [a for _r, a in events]
        assert "record_effect" in actions
        assert "compensated" in actions

    def test_record_deep_copies_effect(self):
        ledger = EffectLedger()
        effect = {"invoice_ids": ["a"]}
        ledger.record("run-10", "cap.x", "i1", effect, live=True)
        effect["invoice_ids"].append("mutated")
        stored = ledger.list_effects("run-10")[0]["effect"]
        assert stored["invoice_ids"] == ["a"]


# ── E-invoice compensator (registered by activities/tax.py at import) ────────


class TestEinvoiceCompensator:
    def test_compensator_registered_for_capability(self):
        # Importing the activities module registers the compensator.
        import services.runtime.activities.tax  # noqa: F401

        registry = get_compensation_registry()
        assert registry.has("resubmit.einvoice")

    def test_dry_run_records_intent_without_calling_portal(self):
        import services.runtime.activities.tax  # noqa: F401

        compensator = get_compensation_registry().get("resubmit.einvoice")
        assert compensator is not None
        effect = {
            "invoice_ids": ["INV-1", "INV-2"],
            "invoice_type": "MTT",
            "start_date": "01/05/2026",
            "end_date": "31/05/2026",
        }
        result = compensator(effect, dry_run=True)
        assert result.status == "dry_run"
        assert result.affected == 2
        assert result.metadata["invoice_ids"] == ["INV-1", "INV-2"]


# ── End-to-end activity flow: resubmit → cancel ─────────────────────────────


class _Logic:
    total_flagged = 3


class TestResubmitCancelFlow:
    def _ctx(self, tmp_path, run_id="run-e2e"):
        return {
            "run_id": run_id,
            "invocation_id": "inv-e2e",
            "workspace": str(tmp_path),
            "inputs": {"tu_ngay": "01/05/2026", "den_ngay": "31/05/2026"},
        }

    def _logic_ref(self, tmp_path):
        """Stash a logic-result object the way the runtime does (pickle ref)."""
        p = tmp_path / "_stash_logic.pkl"
        with open(p, "wb") as f:
            pickle.dump(_Logic(), f)
        return {"ref": str(p), "total_flagged": 3}

    def test_resubmit_records_undoable_effect(self, monkeypatch, tmp_path):
        from services.runtime.activities import tax as tax_acts

        # Force dry-run resubmit (no live portal). The accessor takes a
        # keyword-only ``tenant_id`` (config-sot P3) so the stub must accept it.
        monkeypatch.setattr("services.api.config.frtai_resubmit_live", lambda **_: False)

        out = asyncio.run(
            tax_acts.resubmit_invoices(
                self._ctx(tmp_path), chain="fptshop",
                logic_result=self._logic_ref(tmp_path),
            )
        )
        assert out["submitted"] is True
        assert out["undoable"] is True
        assert out["run_id"] == "run-e2e"

        # An uncompensated effect now exists for this run.
        mgr = get_compensation_manager()
        entry = mgr.ledger.latest_uncompensated("run-e2e", "resubmit.einvoice")
        assert entry is not None

    def test_cancel_dry_run_without_approval(self, monkeypatch, tmp_path):
        from services.runtime.activities import tax as tax_acts

        monkeypatch.setattr("services.api.config.frtai_resubmit_live", lambda **_: False)
        ctx = self._ctx(tmp_path, "run-cancel-1")
        asyncio.run(
            tax_acts.resubmit_invoices(ctx, chain="fptshop",
                                       logic_result=self._logic_ref(tmp_path))
        )

        out = asyncio.run(
            tax_acts.cancel_resubmitted_invoices(ctx, chain="fptshop")
        )
        assert out["reverted"] is True
        assert out["status"] == "dry_run"
        assert out["dry_run"] is True

    def test_cancel_live_requires_approval(self, monkeypatch, tmp_path):
        from services.runtime.activities import tax as tax_acts

        monkeypatch.setattr("services.api.config.frtai_resubmit_live", lambda **_: False)
        monkeypatch.setattr("services.api.config.frtai_cancel_live", lambda **_: True)
        ctx = self._ctx(tmp_path, "run-cancel-2")
        asyncio.run(
            tax_acts.resubmit_invoices(ctx, chain="fptshop",
                                       logic_result=self._logic_ref(tmp_path))
        )

        # Live cancel requested (FRTAI_CANCEL_LIVE) but approval NOT granted →
        # the activity surfaces approval_required rather than raising.
        out = asyncio.run(
            tax_acts.cancel_resubmitted_invoices(
                ctx, chain="fptshop", approval_granted=False
            )
        )
        assert out["reverted"] is False
        assert out["error"] == "approval_required"

    def test_cancel_missing_run_id(self):
        from services.runtime.activities import tax as tax_acts

        out = asyncio.run(
            tax_acts.cancel_resubmitted_invoices({"inputs": {}}, chain="fptshop")
        )
        assert out["reverted"] is False
        assert out["error"] == "missing run_id"

    def test_idempotent_cancel_after_live_undo(self, monkeypatch, tmp_path):
        from services.runtime.activities import tax as tax_acts

        monkeypatch.setattr("services.api.config.frtai_resubmit_live", lambda **_: False)
        asyncio.run(
            tax_acts.resubmit_invoices(self._ctx(tmp_path, "run-cancel-3"), chain="fptshop",
                                       logic_result=self._logic_ref(tmp_path))
        )

        # Perform a live undo directly via the manager (approval granted).
        mgr = get_compensation_manager()
        first = mgr.compensate(
            "run-cancel-3", capability="resubmit.einvoice",
            dry_run=False, approval_granted=True,
        )
        assert first.status == "compensated"

        # A subsequent cancel for the same run is a no-op.
        second = mgr.compensate(
            "run-cancel-3", capability="resubmit.einvoice",
            dry_run=False, approval_granted=True,
        )
        assert second.status == "already_compensated"
