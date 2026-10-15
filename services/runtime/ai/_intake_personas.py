"""An-persona naming for intake-built skills — every skill is a named teammate
("An …"), never a bare op slug.

THIN SHIM (spec persona-inherits-skill_type T-1): the persona tables + resolver now
live in the unified :mod:`services.runtime.ai.skill_labels` — the ONE source so
the same job surfaces the same name whether built by a domain bootstrap or the intake
builder (no more "An Hoa" vs "An Đối Soát" from two uncoordinated tables). This module
keeps the ``persona_name`` entry point its existing callers
(``_intake_build_parts`` / ``_intake_build_transforms``) use.

The function context (the source name / output file) is kept as a parenthetical so
identity AND task are both visible — "An Tải Xuất (Cổng NCC)", "An Báo Cáo (Bảng đối
soát)". Pure data — safe to import anywhere.
"""
from __future__ import annotations

from .skill_labels import (
    PERSONA_BY_SKILL_TYPE as _PERSONA_BY_SKILL_TYPE,
    PERSONA_BY_OP as _PERSONA_BY_OP,
    resolve_persona,
)

# Back-compat re-exports (some callers/tests reference the maps directly).
__all__ = ["persona_name", "_PERSONA_BY_OP", "_PERSONA_BY_SKILL_TYPE"]


def persona_name(
    skill_type: str | None, *, op_kind: str | None = None, context: str | None = None
) -> str:
    """An "An …" persona for an intake skill, with optional function context in parens.

    Delegates to the unified resolver. The intake builder doesn't carry a
    ``capability_id``, so this resolves by op-kind → skill_type → default exactly as
    before; the capability tier only fires for domain skills that publish one.
    """
    return resolve_persona(skill_type, op_kind=op_kind, context=context)
