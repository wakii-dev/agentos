"""Typed domain errors converted to HTTP only at the API boundary."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TypeVar

from .error_models import ErrorContext, ErrorLocation, ErrorResolution, ValidationIssue
from .error_registry import get_error_definition


F = TypeVar("F", bound=Callable[..., object])

_ISSUE_CODE_NON_WORD = re.compile(r"[^A-Z0-9_]")


def safe_issue_code(raw: object, fallback: str = "INVALID_FIELD") -> str:
    """Coerce an arbitrary validator code into the ``ValidationIssue.code`` regex.

    The schema enforces ``^[A-Z][A-Z0-9_]+$``. Upstream validators may emit
    lowercase, dotted, numeric or free-form codes (e.g. ``"col.missing"``,
    ``"404"``, ``"  "``); feeding those straight into ``ValidationIssue`` raises a
    Pydantic ``ValidationError`` that escapes to the unexpected handler → a 500
    where the caller intended a 422. This normalizer guarantees a valid code so an
    expected error stays an expected error.
    """
    text = _ISSUE_CODE_NON_WORD.sub("_", str(raw or "").upper())
    # First char must be a letter; drop any leading digits/underscores.
    text = text.lstrip("_0123456789")
    return text if len(text) >= 2 else fallback


def canonical_errors(*codes: str) -> Callable[[F], F]:
    """Declare the canonical codes emitted by a route and validate them at import time."""
    for code in codes:
        get_error_definition(code)

    def decorate(function: F) -> F:
        function.__canonical_error_codes__ = frozenset(codes)  # type: ignore[attr-defined]
        return function

    return decorate


class AppException(Exception):
    def __init__(
        self,
        code: str,
        *,
        detail: str,
        detail_en: str | None = None,
        resolution: str | None = None,
        resolution_en: str | None = None,
        location: ErrorLocation,
        context: ErrorContext | None = None,
        context_en: ErrorContext | None = None,
        errors: list[ValidationIssue] | None = None,
        headers: dict[str, str] | None = None,
        extensions: dict | None = None,
    ) -> None:
        self.definition = get_error_definition(code)
        self.safe_detail = detail
        self.safe_detail_en = detail_en or detail
        self.location = location
        self.context = context or ErrorContext()
        self.context_en = context_en or self.context
        self.resolution = ErrorResolution(detail=resolution) if resolution else None
        _resolution_en = resolution_en or resolution
        self.resolution_en = (
            ErrorResolution(detail=_resolution_en) if _resolution_en else None
        )
        self.errors = errors
        self.headers = headers or {}
        # RFC 9457 §3.1: additional members beyond the standard problem detail
        # fields. Serialized as top-level keys in the response JSON.
        self.extensions: dict = extensions or {}
        super().__init__(code)


def workflow_problem(
    code: str,
    *,
    detail: str,
    scope: str,
    detail_en: str | None = None,
    resolution: str | None = None,
    resolution_en: str | None = None,
    phase: str | None = None,
    phase_label: str | None = None,
    phase_label_en: str | None = None,
    step_name: str | None = None,
    step_name_en: str | None = None,
    step_task: str | None = None,
    step_task_en: str | None = None,
    resource_id: str | None = None,
    skill_id: str | None = None,
    skill_name: str | None = None,
    operation_id: str | None = None,
    field: str | None = None,
    json_pointer: str | None = None,
    errors: list[ValidationIssue] | None = None,
    extensions: dict | None = None,
) -> AppException:
    """Build a canonical domain problem without coupling a domain to HTTP output.

    Callers supply user-safe text and machine-readable ownership. The factory keeps
    every migrated route on the same location/context/resolution shape.

    ``extensions`` (optional): RFC 9457 §3.1 additional members merged into the
    serialized response body (e.g. ``dead_sessions`` for SESSION_EXPIRED).
    """
    location = ErrorLocation(
        scope=scope,
        phase=phase,
        resource_id=resource_id,
        skill_id=skill_id,
        operation_id=operation_id,
        field=field,
        json_pointer=json_pointer,
    )
    context = ErrorContext(
        phase_label=phase_label,
        skill_name=skill_name,
        step_name=step_name,
        step_task=step_task,
    )
    context_en = ErrorContext(
        phase_label=phase_label_en,
        skill_name=skill_name,
        step_name=step_name_en,
        step_task=step_task_en,
    )
    return AppException(
        code,
        detail=detail,
        detail_en=detail_en,
        resolution=resolution,
        resolution_en=resolution_en,
        location=location,
        context=context,
        context_en=context_en,
        errors=errors,
        extensions=extensions,
    )


def spec_validation_problem(
    outcome: dict,
    *,
    session_id: str,
    skill_id: str,
) -> AppException:
    """Convert a ``prepare_spec_edit`` outcome into a canonical AppException.

    Shared adapter so every spec route (PATCH spec, PATCH fetch-source, POST
    fetch-secret) produces the same canonical shape without per-route duplication.
    Call only when ``outcome["status"] in ("not_found", "invalid")``.
    """
    if outcome["status"] == "not_found":
        return workflow_problem(
            "SPEC_NOT_FOUND",
            detail="Tác nhân này chưa có đặc tả để chỉnh sửa.",
            detail_en="This skill does not have a specification to edit.",
            resolution="Quay lại bước Đề xuất đội và tạo lại đặc tả cho tác nhân này.",
            resolution_en="Return to Propose team and regenerate this skill specification.",
            scope="skill_spec", phase="spec",
            phase_label="Đặc tả tác nhân", phase_label_en="Worker specification",
            step_name="Bước 3", step_name_en="Step 3",
            step_task="Hoàn thiện đặc tả và các bước xử lý của tác nhân.",
            step_task_en="Complete the skill specification and operations.",
            resource_id=session_id, skill_id=skill_id,
        )
    # status == "invalid"
    issues = [
        ValidationIssue(
            # Normalize validator code to the schema regex — the spec validator may
            # return lowercase/dotted/freeform codes that would otherwise 500.
            code=safe_issue_code(item.get("code")),
            detail=str(item.get("message") or "Giá trị chưa hợp lệ."),
            pointer=str(item.get("path") or "") or None,
            location={
                "scope": "skill_spec", "phase": "spec",
                "resource_id": session_id, "skill_id": skill_id,
                "json_pointer": str(item.get("path") or "") or None,
            },
        )
        for item in (outcome.get("errors") or [])
    ]
    return workflow_problem(
        "VALIDATION_ERROR",
        detail="Đặc tả tác nhân chưa hợp lệ.",
        detail_en="The skill specification is invalid.",
        resolution="Sửa tất cả trường được liệt kê trong đặc tả tác nhân rồi lưu lại.",
        resolution_en="Correct every listed field in the skill specification, then save again.",
        scope="skill_spec", phase="spec",
        phase_label="Đặc tả tác nhân", phase_label_en="Worker specification",
        step_name="Bước 3", step_name_en="Step 3",
        step_task="Hoàn thiện đặc tả và các bước xử lý của tác nhân.",
        step_task_en="Complete the skill specification and operations.",
        resource_id=session_id, skill_id=skill_id, errors=issues,
    )


def permission_denied(permission: str) -> AppException:
    """The ONE problem a named-permission gate raises when the RBAC matrix says no.

    Spec v3-identity-access-layer R-5 / D-6 (T-5b). Emitted by
    ``auth.require_permission`` and the SSE gates in ``routes_streams`` — every place
    whose decision comes from ``authz_evaluator.authorize`` for a ``PERMISSIONS`` key.
    The body is the canonical problem (``code="PERMISSION_DENIED"``) plus ONE
    extension member, ``permission`` (the key that was missing), so a client branches
    on structure, never on the sentence.

    Deliberately NOT in the body: the allowed-role list. It is the matrix's internal
    mapping (DB override → code default), changes with an admin remap, and tells a
    caller which roles to go and obtain. ``permission`` is enough to say what is
    missing. The presence of ``permission`` is also what separates this gate from
    the domain ``PERMISSION_DENIED`` problems (worker not assigned, not the owner…),
    which carry their own ``detail`` / ``reason`` and keep them.
    """
    return AppException(
        "PERMISSION_DENIED",
        detail=(f"Tài khoản chưa có vai trò nào mang quyền '{permission}' để dùng chức "
                "năng này."),
        detail_en=f"requires permission {permission!r}",
        # #2070: it is a PERMISSION granted through roles — admins searched Keycloak for a
        # role of that name. Point to where the mapping lives (ui-v2 /admin/rbac), still
        # without naming the roles (T-5b).
        resolution=("Quyền này đi theo vai trò. Quản trị xem vai trò nào mang quyền ở "
                    "Quản trị hệ thống › Quyền theo vai trò, rồi gán vai trò đó cho tài khoản."),
        resolution_en=("This permission comes with roles. An administrator can see which roles "
                       "carry it under System administration › Role permissions, then "
                       "assign one of them."),
        location=ErrorLocation(scope="request"),
        extensions={"permission": permission},
    )
