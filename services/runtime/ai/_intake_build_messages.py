"""Friendly Vietnamese lines for a refused intake build (Issue-1) — no op params, ``${refs}``,
``<op>.output`` or skill ids ever reach an accountant. Split out of ``intake_builder``
(size budget); ``intake_builder`` re-exports both helpers for existing callers.
"""

from __future__ import annotations

from typing import Any

from .contract_validator import (
    CODE_FILTER_COMPLEMENT_OVERLAP,
    CODE_MISSING_OP_PARAM,
    CODE_ORPHAN_NODE,
    CODE_UNDECLARED_SESSION,
    CODE_UNRESOLVED_REF,
    humanize_issue,
)


# ── Issue-1 friendly humanizers (no op-params / ${refs} / <op>.output / skill ids) ──

# The structural params named in a build-hard ValueError. The build gate
# (spec_workflow._validate_contract) embeds each hard issue as ``CODE at where: <message>``
# where <message> is already the FRIENDLY VI line (it reads issue['message']). So we detect
# the missing param BY ITS FRIENDLY LINE (the SoT constant from contract_validator), not by
# a raw op-param token — robust to the gate emitting friendly vs technical text. Ordered
# longest-first only for deterministic output. Excludes 'right_ref' (its friendly line is
# identical to 'left_ref' — one reconcile line covers both).
_MISSING_PARAM_KEYS = ("join_key", "group_by", "aggregations", "left_ref")


def _humanize_build_failure(raw: str) -> list[str]:
    """Map a build-hard GRAPH_INVALID ValueError text to FRIENDLY VI lines (Issue-1).

    The raw text embeds ``CODE at where: <message>`` for each hard issue. We detect the
    contract CODES present and, for MISSING_OP_PARAM, the specific missing structural param
    (matched by its friendly SoT line, since the gate already embeds the friendly message),
    then emit the friendly line per :func:`humanize_issue` — deduped, deterministic. A text
    with NO recognizable code degrades to a single generic friendly line (never the raw
    exception, which would leak op params / ${refs} / skill ids)."""
    lines: list[str] = []
    seen: set[str] = set()

    def _add(msg: str) -> None:
        if msg not in seen:
            seen.add(msg)
            lines.append(msg)

    if CODE_MISSING_OP_PARAM in raw:
        matched = [
            p for p in _MISSING_PARAM_KEYS
            if humanize_issue(CODE_MISSING_OP_PARAM, p) in raw
        ]
        if matched:
            for param in matched:
                _add(humanize_issue(CODE_MISSING_OP_PARAM, param))
        else:
            _add(humanize_issue(CODE_MISSING_OP_PARAM))
    for code in (CODE_UNRESOLVED_REF, CODE_ORPHAN_NODE, CODE_UNDECLARED_SESSION,
                 CODE_FILTER_COMPLEMENT_OVERLAP):
        if code in raw:
            _add(humanize_issue(code))

    if not lines:
        # No recognizable contract code → a safe generic line (NEVER the raw exception).
        _add(humanize_issue("GRAPH_INVALID"))
    return lines


def _friendly_spec_issue(spec: dict[str, Any]) -> str:
    """A friendly VI line for a schema-invalid built skill_spec — names the STEP by its
    human label (never the skill_id / the SpecError path) so an accountant can locate it."""
    label = str(spec.get("name") or "").strip()
    where = f' "{label}"' if label else ""
    return (
        f"Một bước xử lý{where} chưa được cấu hình đầy đủ — "
        "hãy mở bước đó và điền đủ các lựa chọn còn thiếu."
    )


__all__ = ["_friendly_spec_issue", "_humanize_build_failure"]
