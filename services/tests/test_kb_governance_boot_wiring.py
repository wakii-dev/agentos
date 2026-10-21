"""kb-v2-port T-12 (R-11 / R-12): the KB governance invariants run at boot.

v2 ran ``faq_unservable.startup_check`` and ``approval_consistency.startup_check`` from
the API bootstrap; the port moves both into ``_app_bootstrap.run_kb_governance_checks``
and calls it from ``seed_registries``. These tests are red when either call, or the
call site, is removed — and pin that a failing check never blocks boot.
"""
from __future__ import annotations

from contextlib import contextmanager

from services.api import _app_bootstrap
from services.runtime.knowledge import approval_consistency, faq_unservable


class _Store:
    def __init__(self) -> None:
        self.opened = 0

    @contextmanager
    def _conn(self):
        self.opened += 1
        yield object()


def test_both_invariant_checks_run_on_the_pooled_connection(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(faq_unservable, "startup_check", lambda conn: seen.append("faq"))
    monkeypatch.setattr(approval_consistency, "startup_check",
                        lambda conn: seen.append("approval"))
    store = _Store()
    _app_bootstrap.run_kb_governance_checks(store)
    assert seen == ["faq", "approval"]
    assert store.opened == 2


def test_a_failing_check_never_blocks_boot(monkeypatch):
    def _boom(conn):
        raise RuntimeError("kb_faq locked")

    monkeypatch.setattr(faq_unservable, "startup_check", _boom)
    _app_bootstrap.run_kb_governance_checks(_Store())   # must not raise


def test_seed_registries_calls_the_governance_checks(monkeypatch):
    calls: list[object] = []
    monkeypatch.setattr(_app_bootstrap, "run_kb_governance_checks", calls.append)
    store = _Store()
    _app_bootstrap.seed_registries(store)
    assert calls == [store]
