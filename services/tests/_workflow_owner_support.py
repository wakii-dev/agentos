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
takes a **required** ``worker_id`` and binds it, and since T-4
(``docs/specs/v3-stage3-unblock.html`` O-3) ``PUT /workflows/{id}`` takes an
**optional** ``worker_id`` that binds through the same shared verb
(``services/api/_workflow_owner.py`` — the one writer of ``workflows.worker_id``).
That real route is covered end-to-end by ``test_workflow_owner_assign.py``
(create → assign → publish, cross-tenant ⇒ 422).

This helper deliberately stays a **direct seeder** rather than a client of that
verb, for two reasons that outlive T-4: the API requires the ``workers`` row to
exist first (``workflows.worker_id`` is a FK), which is the half this helper
actually provides; and two of its four callers
(``runtime_proof/test_proof_orphan_schedule``, ``runtime_proof/test_proof_lifecycle_e2e``)
drive a store with no HTTP client at all. It is the same role
``test_workflow_lifecycle_api.set_definition`` plays for the wizard's definition
writer — and not a way around the gate: the gate itself is pinned by
``test_publish_refuses_a_workflow_with_no_digital_employee_owner``
(``test_workflow_lifecycle_api.py``) and by
``test_tb_owner_backfill.py::test_missing_owner_reason_is_the_publish_gate``.

One module because three suites need it (``test_workflow_lifecycle_api``,
``test_phase3_crud``, ``runtime_proof/test_proof_orphan_schedule``) and a copy in
each is how two of them would later disagree about what "owned" means.
"""
from __future__ import annotations

import hashlib
import uuid
from typing import Any

#: Digital employees are personas named "An X" (``digital-workforce-glossary``),
#: and ``uq_workers_display_name_ci`` is GLOBAL, so the name carries a per-worker
#: suffix — a bare "An Chủ" would collide on the second workflow in a suite. The
#: suffix starts with "W" so it is a capitalised word (persona naming rule).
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
            (wid, tenant, f"{_NAME_PREFIX} W{wid[-8:]}"))
        store._exec(  # noqa: SLF001
            c, "UPDATE workflows SET worker_id=%s WHERE id=%s", (wid, workflow_id))
    return wid


def activate_owner(tenant_id: str = "fptshop",
                   owner_sub: str = "finance.lead") -> str:
    """An ACTIVE digital employee that ``POST /teach/{sid}/activate`` can bind.

    The sibling above binds an owner to a workflow that already exists. This one
    covers the other order, which the teach door forces: O-7 left exactly ONE
    activate door and it validates ``worker_id`` **before** publishing anything
    (``routes_teach.activate_taught_workflow`` → ``assert_worker_assignable``), so
    a caller needs the worker to exist up front — there is no workflow id yet to
    hang it off.

    Goes through the real roster writer (``roster_store.create_worker``) rather
    than an INSERT, because that is the same gate ``assert_worker_assignable``
    reads back through; a hand-rolled row could satisfy the test while failing the
    product. ``visibility='tenant'`` so the assertion does not depend on
    ``owner_sub`` matching the logged-in caller.

    Defaults are the pair most route tests log in as (``finance.lead`` in chain
    ``fptshop``); a cross-tenant test passes its own pair explicitly.

    ``uq_workers_display_name_ci`` is GLOBAL, so the display name carries a random
    suffix — a fixed name would collide on the second call in a suite.
    """
    from services.api.app import get_store
    from services.runtime.workers import roster_store

    return roster_store.create_worker(
        get_store(), tenant_id=tenant_id, owner_sub=owner_sub,
        display_name=f"{_NAME_PREFIX} W{uuid.uuid4().hex[:10]}",
        visibility="tenant",
    )


__all__ = ["activate_owner", "give_workflow_an_owner", "owner_worker_id"]
