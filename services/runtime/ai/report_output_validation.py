"""Deterministic validation for report outputs attached to a team draft."""

from __future__ import annotations

from typing import Any

from services.runtime.report_delivery.capabilities import normalize_report_format, supported_formats


def _draft_specs(session: dict[str, Any]) -> list[dict[str, Any]]:
    specs = [item for item in (session.get("skill_specs") or []) if isinstance(item, dict)]
    if specs:
        return specs
    proposal = session.get("team_proposal") or {}
    return [
        card["skill_spec"]
        for card in (proposal.get("skills") or [])
        if isinstance(card, dict) and isinstance(card.get("skill_spec"), dict)
    ]


def unsupported_report_format_issues(session: dict[str, Any]) -> list[dict[str, Any]]:
    """Return one blocking issue per unsupported requested report format.

    The executable ``skill_specs`` are authoritative after editing; embedded proposal
    specs are only the pre-edit fallback. Unknown formats remain visible in the issue
    instead of being silently rewritten to a supported default.
    """
    supported = supported_formats()
    supported_set = frozenset(supported)
    issues: list[dict[str, Any]] = []
    for spec_index, spec in enumerate(_draft_specs(session)):
        skill_id = str(spec.get("skill_id") or "")
        skill_name = str(spec.get("name") or skill_id or "report")
        for op_index, op in enumerate(spec.get("operations") or []):
            if not isinstance(op, dict) or op.get("kind") != "report":
                continue
            params = op.get("params") if isinstance(op.get("params"), dict) else {}
            raw_deliverables = params.get("deliverables")
            if isinstance(raw_deliverables, list):
                requested = [
                    item.get("format")
                    for item in raw_deliverables
                    if isinstance(item, dict) and item.get("format") is not None
                ]
            elif params.get("format") is not None:
                requested = [params.get("format")]
            else:
                requested = []
            for deliverable_index, raw_format in enumerate(requested):
                requested_format = normalize_report_format(raw_format)
                if requested_format in supported_set:
                    continue
                where = f"skill_specs[{spec_index}].operations[{op_index}].params"
                if isinstance(raw_deliverables, list):
                    where += f".deliverables[{deliverable_index}].format"
                else:
                    where += ".format"
                supported_text = ", ".join(supported)
                issues.append({
                    "code": "UNSUPPORTED_REPORT_FORMAT",
                    "severity": "error",
                    "where": where,
                    "message": (
                        f"Định dạng đầu ra ‘{requested_format}’ mà bạn yêu cầu hiện chưa được hỗ trợ. "
                        f"Vui lòng sửa config output tại {skill_name} với các định dạng đang hỗ trợ: "
                        f"{supported_text}."
                    ),
                    "requested_format": requested_format,
                    "supported_formats": list(supported),
                    "skill_id": skill_id,
                    "skill_name": skill_name,
                })
    return issues


__all__ = ["unsupported_report_format_issues"]
