"""The approval chain's SHAPE is fixed for lifecycle categories (spec kb-doc-faq-lifecycle
v2 R-27 / D-16).

Governance component of the harness. Every department runs the same 2-level chain
(``kb_doc_faq_lifecycle_data.TWO_LEVEL_CHAIN``: Cấp 1 ``author-review`` → Cấp 2
``lead-review``). Where that chain governs a category, the stage-configuration doors
(``POST`` / ``PATCH /kb/approval/stages``) may still re-word a step, but may not:

* add a step (a ``stage_key`` outside the chain) or re-activate a retired one;
* remove a step (``status='archived'``);
* change a step's ``role``, ``sod_mode``, ``ord`` (Cấp 2 before Cấp 1), ``granularity`` or
  ``can_edit``. Only what the request EXPLICITLY sends is compared
  (:func:`shape_changes`), so a re-post that only re-words a step passes.

Each is a **409 ``CHAIN_FIXED``** (:class:`approval_chain.ChainStateError`). What a
department may change is the role LABEL (``role_label_author`` / ``role_label_lead`` in
``kb_lifecycle_setting``, ``/kb/admin/lifecycle-settings/{key}``, ``kb.config``).

A category is "lifecycle" when its resolved chain (:func:`approval_chain.resolve_chain`)
is exactly the 2-level chain. A tenant without a chain (or with another shape) keeps
the configurable behaviour — the table and its code stay for it (D-16).
"""
from __future__ import annotations

from typing import Any, Sequence

from services.runtime.migrations.kb_doc_faq_lifecycle_data import TWO_LEVEL_CHAIN

from .approval_chain import ChainStateError, Stage, resolve_chain, stage_by_key

CODE_CHAIN_FIXED = "CHAIN_FIXED"
#: ``stage_key`` → role of the fixed chain.
FIXED_ROLES: dict[str, str] = {key: role for key, _label, role, _ord in TWO_LEVEL_CHAIN}
_ACTIVE = "active"
#: Request fields that define the chain's shape (compared against the resolved step).
SHAPE_FIELDS: tuple[str, ...] = ("role", "sod_mode", "status", "ord", "granularity",
                                 "can_edit")


def is_fixed(chain: Sequence[Stage]) -> bool:
    """Is this resolved chain the lifecycle 2-level chain (same keys, same roles)?"""
    return ({s.stage_key: s.role for s in chain} == FIXED_ROLES)


def _refuse(what: str) -> ChainStateError:
    return ChainStateError(
        f"Chuỗi duyệt của danh mục vòng đời cố định 2 cấp (Cấp 1 → Cấp 2): không {what}. "
        "Chỉ đổi được nhãn vai theo phòng ban ở Cấu hình → Chuỗi duyệt.",
        code=CODE_CHAIN_FIXED)


def shape_changes(body: Any) -> dict[str, Any]:
    """The shape fields a pydantic request body EXPLICITLY set (defaults are not a
    change request) — what :func:`guard_create` / :func:`guard_patch` compare."""
    sent = getattr(body, "model_fields_set", set())
    return {name: getattr(body, name) for name in SHAPE_FIELDS if name in sent}


def _check(target: Stage | None, *, role: str | None = None, sod_mode: str | None = None,
           status: str | None = None, ord: int | None = None,  # noqa: A002 — column name
           granularity: str | None = None, can_edit: bool | None = None) -> None:
    if target is None:
        if status in (None, _ACTIVE):
            raise _refuse("thêm bước")
        return
    if status is not None and status != _ACTIVE:
        raise _refuse("xoá bước")
    if role is not None and role.strip() != target.role:
        raise _refuse("đổi vai của bước")
    if sod_mode is not None and sod_mode.strip() != target.sod_mode:
        raise _refuse("đổi chế độ tách người duyệt (sod_mode)")
    if ord is not None and int(ord) != target.ord:
        raise _refuse("đổi thứ tự bước")
    if granularity is not None and granularity.strip() != target.granularity:
        raise _refuse("đổi cách duyệt của bước (granularity)")
    if can_edit is not None and bool(can_edit) != target.can_edit:
        raise _refuse("đổi quyền sửa của bước (can_edit)")


def guard_create(conn: Any, tenant_id: str, *, category_id: int | None, stage_key: str,
                 **shape: Any) -> None:
    """``POST /kb/approval/stages``: raise 409 ``CHAIN_FIXED`` when the write would change
    the shape of a fixed chain (a re-post of the same step with a new label passes)."""
    chain = resolve_chain(conn, tenant_id, category_id=category_id).stages
    if is_fixed(chain):
        _check(stage_by_key(chain, stage_key.strip()), **shape)


def guard_patch(conn: Any, tenant_id: str, existing: dict[str, Any] | None,
                **shape: Any) -> None:
    """``PATCH /kb/approval/stages/{id}``: same rule for the row ``existing`` (``None`` =
    not visible; the route answers 404 itself)."""
    if existing is None:
        return
    chain = resolve_chain(conn, tenant_id, category_id=existing.get("category_id")).stages
    if not is_fixed(chain):
        return
    target = stage_by_key(chain, str(existing.get("stage_key") or ""))
    if target is None and shape.get("status") is None:
        return   # re-wording a retired step changes nothing in the chain
    _check(target, **shape)


__all__ = ["CODE_CHAIN_FIXED", "FIXED_ROLES", "SHAPE_FIELDS", "guard_create", "guard_patch",
           "is_fixed", "shape_changes"]
