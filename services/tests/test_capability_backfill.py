"""T-3 backfill: every published workflow gets its generated intent examples.

Exit gate (spec R-2): SQL "published workflow with 0 ``workflow:<id>`` examples" = 0
after the backfill. Also: dry-run by default (OQ-2 — on CI it runs only when B allows),
idempotent, a failing row is recorded and the exit code says so, and the gauge
``agentos_intent_examples_missing`` follows the count.
"""
from __future__ import annotations

import contextlib

import pytest

from services.runtime.intent import backfill, examples
from services.tests._capability_support import (
    OTHER_TENANT, TENANT, WF_FOREIGN, WF_PRIVATE, WF_SHARED, WF_WORKER, fake_embed,
    seed_registry,
)

GATE_SQL = """
    SELECT COUNT(*) AS n FROM workflows w
    WHERE w.status = 'published' AND NOT w.ephemeral AND w.tenant_id = %s
      AND NOT EXISTS (SELECT 1 FROM intent_example e WHERE e.tenant_id = w.tenant_id
                      AND e.label = 'workflow:' || w.id)
"""


@pytest.fixture
def seeded(pg_conn):
    seed_registry(pg_conn)
    return pg_conn


def _gate(conn, tenant=TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute(GATE_SQL, (tenant,))
        return int(cur.fetchone()["n"])


def _generated(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM intent_example WHERE origin='generated' "
                    "AND source_ref LIKE 'workflow:%%'")
        return int(cur.fetchone()["n"])


def test_published_workflows_with_zero_examples_go_to_zero(seeded):
    assert _gate(seeded) == 3
    report = backfill.backfill_tenant(seeded, tenant_id=TENANT, apply=True, embed=fake_embed)
    assert sorted(report["missing_before"]) == sorted([WF_SHARED, WF_WORKER, WF_PRIVATE])
    assert report["missing_after"] == [] and report["errors"] == {}
    assert _gate(seeded) == 0                       # the exit-gate SQL
    assert _gate(seeded, OTHER_TENANT) == 1         # another tenant untouched
    assert backfill.INTENT_EXAMPLES_MISSING.labels(tenant=TENANT)._value.get() == 0


def test_dry_run_is_the_default_and_writes_nothing(seeded):
    report = backfill.backfill_tenant(seeded, tenant_id=TENANT, apply=False)
    assert report["applied"] is False and report["refreshed"] == []
    assert _gate(seeded) == 3 and _generated(seeded) == 0
    assert backfill.INTENT_EXAMPLES_MISSING.labels(tenant=TENANT)._value.get() == 3


def test_it_is_idempotent(seeded):
    backfill.backfill_tenant(seeded, tenant_id=TENANT, apply=True, embed=fake_embed)
    rows = _generated(seeded)
    again = backfill.backfill_tenant(seeded, tenant_id=TENANT, apply=True, embed=fake_embed)
    assert again["missing_before"] == [] and _generated(seeded) == rows


def test_only_missing_skips_covered_workflows(seeded):
    examples.refresh_workflow_examples(seeded, tenant_id=TENANT, workflow_id=WF_SHARED,
                                       embed=fake_embed)
    report = backfill.backfill_tenant(seeded, tenant_id=TENANT, apply=True,
                                      only_missing=True, embed=fake_embed)
    assert sorted(report["refreshed"]) == sorted([WF_WORKER, WF_PRIVATE])


def test_a_failing_row_is_recorded_and_the_rest_still_run(seeded, monkeypatch):
    real = examples.write_workflow_examples

    def flaky(conn, *, tenant_id, workflow_id, embed=None):
        if workflow_id == WF_WORKER:
            raise RuntimeError("boom")
        return real(conn, tenant_id=tenant_id, workflow_id=workflow_id, embed=embed)

    monkeypatch.setattr(examples, "write_workflow_examples", flaky)
    report = backfill.backfill_tenant(seeded, tenant_id=TENANT, apply=True, embed=fake_embed)
    assert set(report["errors"]) == {WF_WORKER}
    assert report["missing_after"] == [WF_WORKER]


def test_the_tenant_sync_runs_once_per_tenant_not_once_per_workflow(seeded, monkeypatch):
    """TD-1962 — RED when the backfill goes back to the per-workflow refresh (which
    re-synced the ≤ 2 000-row KB mirror for each of the N workflows)."""
    syncs: list[str] = []
    real = examples.sync_kb_examples
    monkeypatch.setattr(examples, "sync_kb_examples",
                        lambda conn, *, tenant_id: syncs.append(tenant_id)
                        or real(conn, tenant_id=tenant_id))
    report = backfill.backfill_tenant(seeded, tenant_id=TENANT, apply=True, embed=fake_embed)
    assert len(report["refreshed"]) == 3 and syncs == [TENANT]
    assert _gate(seeded) == 0


def test_one_publish_still_writes_its_rows_and_the_tenant_half(seeded):
    counts = examples.refresh_workflow_examples(seeded, tenant_id=TENANT,
                                                workflow_id=WF_SHARED, embed=fake_embed)
    assert counts["workflow"] > 0 and counts["status"] > 0
    assert {"pack", "kb", "removed"} <= set(counts)


def test_the_command_exit_code_is_the_gate(seeded, monkeypatch, capsys):
    monkeypatch.setattr(backfill, "_connect", lambda: contextlib.nullcontext(seeded))
    monkeypatch.setattr("services.runtime.intent.router.embed", fake_embed)
    assert backfill.main(["--tenant", TENANT]) == 1          # dry-run: still missing
    assert backfill.main(["--all-tenants", "--apply"]) == 0
    assert _gate(seeded) == 0 and _gate(seeded, OTHER_TENANT) == 0
    assert WF_FOREIGN in capsys.readouterr().out
    assert backfill.published_tenants(seeded) == sorted([TENANT, OTHER_TENANT])


def test_a_tenant_is_required():
    with pytest.raises(SystemExit):
        backfill.main([])
