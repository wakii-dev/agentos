"""Give a workflow the digital-employee OWNER that publishing now requires.

Why this exists
---------------
``docs/specs/v3-teach-byot.html`` O-7 says every *published* process must have an
owning digital employee (proof: ``workflows.worker_id IS NULL = 0`` for published
rows), and handoff ``docs/_handoff/v3-teach-byot-byot-done.md`` IR-3 turned that
into a fail-loud gate in ``POST /workflows/{id}/publish``
(``migrations/workflow_owner_backfill.missing_owner_reason`` → 422
``VALIDATION_ERROR``). The E2E proved it through real ingress (handoff
``v3-e2e-api-done.md`` §3, check ``o7b``).

The product writes that owner at activation time: ``POST /teach/{sid}/activate``
takes a **required** ``worker_id`` and binds it
(``services/api/routes_teach.py::_bind_workflow_owner``). The ``/workflows``
lifecycle surface (T-28) has **no** owner verb, so a test that creates a workflow
through ``POST /workflows`` has no API with which to make it publishable.

This helper is therefore a stand-in for THAT writer — the same role
``test_workflow_lifecycle_api.set_definition`` already plays for the wizard's
definition writer — and not a way around the gate: the gate itself is pinned by
``test_publish_refuses_a_workflow_with_no_digital_employee_owner``
(``test_workflow_lifecycle_api.py``) and by
``test_tb_owner_backfill.py::test_missing_owner_reason_is_the_publish_gate``.

One module because three suites need it (``test_workflow_lifecycle_api``,
``test_phase3_crud``, ``runtime_proof/test_proof_orphan_schedule``) and a copy in
each is how two of them would later disagree about what "owned" means.
"""
from __future__ import annotations

import hashlib
from typing import Any

#: Digital employees are personas named "An X" (``digital-workforce-glossary``),
#: and ``uq_workers_display_name_ci`` is GLOBAL, so the name carries a per-worker
#: suffix — a bare "An Chủ" would collide on the second workflow in a suite.
_NAME_PREFIX = "An Chủ"


def owner_worker_id(workflow_id: str) -> str:
    """Deterministic worker id for ``workflow_id`` (so re-calling is idempotent)."""
    return "wk_" + hashlib.sha1(workflow_id.encode("utf-8")).hexdigest()[:12]


def give_workflow_an_owner(store: Any, workflow_id: str,
                           worker_id: str | None = None) -> str:
    """Create a digital employee and make it the owner of ``workflow_id``.

    ``workflows.worker_id`` is ``REFERENCES workers(worker_id)``
    (``migrations/_core_ddl_lifecycle.py``), so the row has to exist first. The
    worker is left ``visibility='personal'`` (the DDL default) on purpose: this
    helper is about ownership, and a wider visibility would also change who may
    RUN the process (``workers/membership.py``), which is a different test's
    subject.

    Idempotent: safe to call twice for the same workflow.
    """
    wid = worker_id or owner_worker_id(workflow_id)
    with store._conn() as c:  # noqa: SLF001 — test-side seeding, as elsewhere here
        row = store._fetchone(  # noqa: SLF001
            c, "SELECT tenant_id FROM workflows WHERE id=%s", (workflow_id,))
        tenant = (dict(row).get("tenant_id") if row else "") or ""
        store._exec(  # noqa: SLF001
            c,
            "INSERT INTO workers (worker_id, tenant_id, display_name, status) "
            "VALUES (%s,%s,%s,'active') ON CONFLICT (worker_id) DO NOTHING",
            (wid, tenant, f"{_NAME_PREFIX} {wid[-8:]}"))
        store._exec(  # noqa: SLF001
            c, "UPDATE workflows SET worker_id=%s WHERE id=%s", (wid, workflow_id))
    return wid


__all__ = ["give_workflow_an_owner", "owner_worker_id"]
