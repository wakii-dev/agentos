"""Department scope of the KB READ tabs (spec kb-doc-faq-lifecycle v2 R-37, R-38, D-23).

Governance component of the harness. ONE reading of "which rows may this person see",
applied IN SQL before ``LIMIT`` by every read tab (Đánh giá, Dashboard AI, Câu chưa trả
lời được, Bảng bị giữ, Nhật ký cổng) — never a Python-side filter after the page is cut,
which would silently lose rows across pages.

* :func:`visible` — the departments the caller sees, from the ONE helper
  ``department_access.visible_departments`` (token claims, ADR-0097). ``None`` = every
  department (platform admin, D-15: reads stay open). The ``eval`` department (golden
  data, D-17) is never in a non-admin set: nobody holds a level there, even with a
  ``kb/eval/*`` group — read here too, so a token cannot open golden rows on a read tab.
* :func:`predicate` — the SQL fragment over an owner-department column. A row whose
  department is unknown (no category, a category without owner, a turn with no
  citation) is seen by every reader of the tab: OQ-15 (B default: "câu chưa phân loại"
  are shown to Cấp 1 / Cấp 2, otherwise nobody can work them) — the same convention the
  quality SQL applies. Approval WORK is different: an in-chain FAQ without a department
  can be acted on by nobody (D-17), so the badge (``department_access.pending_counts``)
  and the queue read (``faq_store.list_faq(pending=True)``) leave it out.
* :data:`DEFAULT_EXCLUDED` — departments left out of a Dashboard AI total that names no
  department (OQ-16): ``eval``. An admin still filters on it explicitly.
"""
from __future__ import annotations

from typing import Any, Collection, Sequence

from services.runtime.migrations._kb_vocab import EVAL_DEPARTMENT

from . import department_access

#: Departments outside a Dashboard AI total that names no department (OQ-16).
DEFAULT_EXCLUDED: frozenset[str] = frozenset({EVAL_DEPARTMENT})
#: Departments nobody but the admin reads on a tab (D-17: no level exists there).
_NEVER_MEMBER: frozenset[str] = frozenset({EVAL_DEPARTMENT})


def visible(conn: Any, tenant_id: str, *, actor: str,
            roles: Sequence[str]) -> frozenset[str] | None:
    """Departments ``actor`` reads on a KB read tab; ``None`` = all (admin)."""
    seen = department_access.visible_departments(conn, tenant_id, actor=actor, roles=roles)
    if seen is None:
        return None
    return frozenset(seen) - _NEVER_MEMBER


def predicate(column: str, param: str = "depts") -> str:
    """``column`` (a trusted SQL expression, never caller input) is visible under the
    ``text[]`` bind ``%(param)s`` (NULL = all). Unknown department ⇒ visible."""
    return (f"(%({param})s::text[] IS NULL OR coalesce({column}, '') = '' "
            f"OR {column} = ANY(%({param})s::text[]))")


def bind(departments: Collection[str] | None) -> list[str] | None:
    """The bind value of :func:`predicate` (sorted, so a query plan key is stable)."""
    return None if departments is None else sorted(departments)


__all__ = ["DEFAULT_EXCLUDED", "bind", "predicate", "visible"]
