"""Intake ``checks`` → the EXCEPTION stage of a built team ("tách + duyệt").

A process that names rules whose violations need a person (an unknown employee mail, an
unreadable time range, hours above a limit, a resigned employee) must neither drop those
rows silently (a filter) nor ship them (a wrong pay line). When the intake carries
``checks`` the builder inserts, after the terminal transform:

    terminal ─▶ Kiểm tra ngoại lệ (detect: valid · exceptions · summary)
                  ├─▶ report "Ngoại lệ cần xác nhận" (every flagged row + check id + reason)
                  │      └─▶ approval (guard: summary.exceptions > 0) ─┐ (control)
                  └─ valid rows ─────────────────────────────────▶ main report(s)

so every deliverable reads the VALID rows behind a human gate that only waits when there
is something to confirm (a clean run skips it — the guard evaluates cleanly false; an
unevaluable guard fails CLOSED and waits). Generic: no use-case names; pure + deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ._intake_build_parts import build_report_skills

DETECT_NODE = "check_exceptions"
GATE_NODE = "gate_exceptions"
VALID_OUT = f"{DETECT_NODE}_valid"
EXCEPTIONS_OUT = f"{DETECT_NODE}_exceptions"
SUMMARY_OUT = f"{DETECT_NODE}_summary"
_DEFAULT_ROLE = "quản lý"


@dataclass
class CheckStage:
    specs: list[dict[str, Any]] = field(default_factory=list)
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, str]] = field(default_factory=list)
    #: What the main deliverables now read (valid rows, a DATA edge from the check skill) and
    #: the human gate each of them must also wait on (a CONTROL edge — ``gate_edges``).
    terminal_output: str = VALID_OUT
    terminal_node: str = DETECT_NODE
    gate_node: str = GATE_NODE

    def gate_edges(self, report_nodes: list[str]) -> list[dict[str, str]]:
        return [{"source": self.gate_node, "target": n} for n in report_nodes]


def normalize_checks(raw: Any) -> list[dict[str, Any]]:
    """Well-formed ``checks`` only (id + structured conditions or a predicate), ids unique."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, c in enumerate(raw if isinstance(raw, list) else []):
        if not isinstance(c, dict) or not (c.get("conditions") or c.get("predicate")):
            continue
        cid = str(c.get("id") or f"C{i + 1}").strip()
        if cid in seen:
            continue
        seen.add(cid)
        check = {"id": cid, "reason": str(c.get("reason") or c.get("description") or cid),
                 "severity": "warn" if c.get("severity") in ("warn", "info") else "error"}
        if c.get("conditions"):
            check.update(conditions=c["conditions"], match=str(c.get("match") or "all"))
        else:
            check["predicate"] = c["predicate"]
        out.append(check)
    return out


def build_checks_stage(
    raw_checks: Any, terminal_output: str, terminal_node: str | None, *,
    approver_role: str | None = None, input_type: str = "table",
) -> CheckStage | None:
    """The exception stage for ``raw_checks`` after ``terminal_node`` — ``None`` when there
    is no usable check (the build is then byte-identical to before)."""
    checks = normalize_checks(raw_checks)
    if not checks or not terminal_output:
        return None
    stage = CheckStage()
    ops = [{"id": out, "kind": "detect", "input_ref": terminal_output,
            "params": {"checks": checks, "emit": emit}}
           for out, emit in ((VALID_OUT, "valid"), (EXCEPTIONS_OUT, "exceptions"),
                             (SUMMARY_OUT, "summary"))]
    stage.specs.append({
        "skill_id": DETECT_NODE, "name": "Kiểm tra ngoại lệ", "skill_type": "detect",
        "mission": "Tách các dòng vi phạm quy tắc thành danh sách cần người xác nhận.",
        "inputs": [{"name": terminal_output, "type": input_type, "source": "skill"}],
        "outputs": [{"name": VALID_OUT, "type": "table"}, {"name": EXCEPTIONS_OUT, "type": "table"},
                    {"name": SUMMARY_OUT, "type": "json"}],
        "operations": ops, "acceptance_criteria": [], "version": 1,
    })
    stage.nodes.append({"id": DETECT_NODE, "type": "detect",
                        "data": {"label": "Kiểm tra ngoại lệ", "desc": "Tách ngoại lệ"}})
    if terminal_node:
        stage.edges.append({"source": terminal_node, "target": DETECT_NODE})

    exceptions_output = {
        "name": "Ngoại lệ cần xác nhận", "format": "xlsx",
        "description": "Các dòng vi phạm quy tắc, kèm mã kiểm tra và lý do — cần người xác nhận.",
    }
    for spec, node, _src in build_report_skills([exceptions_output], EXCEPTIONS_OUT, DETECT_NODE):
        spec["skill_id"] = node["id"] = "report_exceptions"
        spec["operations"][0]["id"] = spec["outputs"][0]["name"] = "report_exceptions_file"
        stage.specs.append(spec)
        stage.nodes.append(node)
        stage.edges.append({"source": DETECT_NODE, "target": node["id"]})
        stage.edges.append({"source": node["id"], "target": GATE_NODE})

    role = (approver_role or "").strip() or _DEFAULT_ROLE
    stage.nodes.append({"id": GATE_NODE, "type": "approval", "data": {
        "label": "Xác nhận ngoại lệ", "desc": role, "approverRole": role,
        "guard": f"{SUMMARY_OUT}.exceptions > 0",
    }})
    return stage


__all__ = ["CheckStage", "build_checks_stage", "normalize_checks"]
