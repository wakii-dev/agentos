"""Who an AUTOMATIC firing acts as — roles + home tenant from THE user directory
(spec cross-tenant-staff R-10, T-5; split from ``membership`` for its 500-LOC budget).

Harness component (rules.md G0): **Governance**. A schedule, a ticket poll, a handoff or a
trigger arming has no HTTP principal, so ``membership.may_run_as_subject`` used to build a
stand-in with ``roles=()`` and ``tenant_id`` = the WORKFLOW's tenant. Two decisions came out
wrong (T-2, ``test_cross_tenant_staff_regressions``):

* a ``platform.admin`` owner lost the admin bypass every HTTP door honours;
* a subject whose HOME tenant is another one was authorised on assignment alone — no
  cross-tenant grant was ever checked (ADR-0106 R-7).

:func:`auto_subject` is the ONE place the automatic doors read the subject: current roles +
home tenant through ``cross_tenant_staff.home_identity`` (= ``dataset_read_access.
_current_identity``, the directory every other gate uses). A directory that cannot answer
raises ``DirectoryUnavailableError`` (fail-loud: a deployment fault, never "no roles").
A subject the directory does not know (a legacy author such as ``seed``, a service id) keeps
the old stand-in — roles given by the caller, home = workflow tenant (AD-12): stopping those
firings silently would be worse, and the assignment rule still applies to them.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator, Sequence


@dataclass(frozen=True)
class _Subject:
    """A principal stand-in for a non-HTTP caller (a schedule firing)."""

    username: str
    roles: tuple[str, ...] = ()
    departments: tuple[str, ...] = ()
    tenant_id: str = ""
    is_admin: bool = False


@contextmanager
def _conn_of(target: Any) -> Iterator[Any]:
    if hasattr(target, "_conn") and callable(target._conn):  # noqa: SLF001 - a Store
        with target._conn() as conn:  # noqa: SLF001
            yield conn
        return
    yield target


def auto_subject(target: Any, *, sub: str, workflow_tenant: str,
                 roles: Sequence[str] = ()) -> tuple[_Subject | None, str]:
    """``(subject, "")`` to authorise by assignment, or ``(None, reason)`` — the R-4 / R-7
    sentence — when the subject's home tenant differs and holds no live grant there."""
    from . import cross_tenant_staff as xts

    given = tuple(r for r in roles if str(r or "").strip())
    identity = xts.home_identity(sub)  # DirectoryUnavailableError propagates
    if identity is None:
        return _Subject(username=sub, roles=given, tenant_id=workflow_tenant), ""
    current, home = identity
    if home and workflow_tenant and home != workflow_tenant:
        with _conn_of(target) as conn:
            found = xts.access(conn, person_sub=sub, target_tenant=workflow_tenant)
        if not found.active:
            xts.count("subject", "revoked" if found.state == "revoked" else "refused")
            return None, xts.denied_message(found, person=sub, run_tenant=workflow_tenant,
                                            home_tenant=home)
    return _Subject(username=sub, roles=tuple(sorted(set(current))),
                    tenant_id=workflow_tenant), ""


__all__ = ["auto_subject"]
