"""HTTP side of the KB read-tab department scope (spec kb-doc-faq-lifecycle v2 R-37,
R-38, D-23). The rule itself is :mod:`services.runtime.knowledge.read_scope`; this module
only binds it to the verified principal and turns "a department you may not read" into
the 403 every read route answers — never an empty "0 %" that reads as a real number.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from .auth import Principal, tenant_of


def scope(conn: Any, p: Principal, department: str | None = None) -> frozenset[str] | None:
    """Departments ``p`` reads (``None`` = all). A ``department`` outside them ⇒ 403
    ``FORBIDDEN_DEPARTMENT`` (R-38: Cấp 2 asking for another department)."""
    from services.runtime.knowledge import read_scope
    from services.runtime.knowledge.department_access import CODE_FORBIDDEN_DEPARTMENT

    visible = read_scope.visible(conn, tenant_of(p), actor=p.username, roles=p.kb_claims)
    if department and visible is not None and department not in visible:
        raise HTTPException(403, {
            "error": CODE_FORBIDDEN_DEPARTMENT, "department": department,
            "message_vi": "Anh chị chỉ xem được số liệu của phòng ban mình."})
    return visible


__all__ = ["scope"]
