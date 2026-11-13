"""Report shapes of ``scripts/wf_readiness.py`` (spec wf-readiness R-1, R-2, R-8).

One ``Gap`` per thing checked — ``ok`` entries included, so the JSON shows WHAT was
judged, not only what failed. The vocabularies are closed (AD-3): a layer, an owner or a
status outside them raises at construction (a typo must never become a new category).

* ``layer`` — the 8 gap layers of spec §Design (order = report order);
* ``owner`` — who closes the gap (``agentos | mcp_team | data_owner | business | devops |
  builder``);
* ``status`` — ``missing`` (evidence says it is not there) · ``unknown`` (the source that
  would say is absent — never guessed, R-3) · ``ok``.

Exit code (R-1): ``1`` when any gap is ``missing``, else ``2`` when any is ``unknown``,
else ``0``. ``3`` (workflow not found) is the CLI's, not the report's. JSON and Markdown
(Vietnamese, grouped by owner then layer) are deterministic for the same gaps: sorted by
layer order, step, subject. No use-case name lives here (P1.2).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

LAYERS: tuple[str, ...] = ("tool", "skill", "table", "file", "structure", "env", "test",
                           "governance")
OWNERS: tuple[str, ...] = ("agentos", "mcp_team", "data_owner", "business", "devops",
                           "builder")
STATUSES: tuple[str, ...] = ("missing", "unknown", "ok")

#: Default owner of a layer (spec §Design table "8 lớp gap"); a declared gap may name
#: another owner from the closed set.
LAYER_OWNER: dict[str, str] = {
    "tool": "mcp_team", "skill": "agentos", "table": "data_owner", "file": "business",
    "structure": "builder", "env": "devops", "test": "agentos", "governance": "builder",
}

EXIT_READY, EXIT_GAPS, EXIT_UNKNOWN, EXIT_NOT_FOUND = 0, 1, 2, 3

_OWNER_LABEL = {
    "agentos": "AgentOS (mã nguồn nền tảng)",
    "mcp_team": "Đội MCP / aegis",
    "data_owner": "Chủ dữ liệu",
    "business": "Nghiệp vụ (chủ quy trình)",
    "devops": "DevOps (cấu hình CI)",
    "builder": "B (Builder)",
}
_LAYER_LABEL = {
    "tool": "Công cụ MCP", "skill": "Kỹ năng", "table": "Bảng dữ liệu", "file": "File mẫu",
    "structure": "Cấu trúc pack", "env": "Cấu hình môi trường", "test": "Kiểm thử",
    "governance": "Quản trị",
}
_STATUS_LABEL = {"missing": "THIẾU", "unknown": "CHƯA RÕ", "ok": "OK"}


@dataclass(frozen=True)
class Gap:
    layer: str
    owner: str
    status: str
    step: str | None
    subject: str
    evidence: str
    fix_hint: str

    def __post_init__(self) -> None:
        if self.layer not in LAYERS:
            raise ValueError(f"gap layer {self.layer!r} not in {LAYERS}")
        if self.owner not in OWNERS:
            raise ValueError(f"gap owner {self.owner!r} not in {OWNERS}")
        if self.status not in STATUSES:
            raise ValueError(f"gap status {self.status!r} not in {STATUSES}")
        if not self.subject:
            raise ValueError("gap subject must not be empty")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def gap(layer: str, status: str, subject: str, evidence: str, fix_hint: str, *,
        step: str | None = None, owner: str | None = None) -> Gap:
    """A ``Gap`` with the layer's default owner unless ``owner`` is given."""
    return Gap(layer=layer, owner=owner or LAYER_OWNER[layer], status=status, step=step,
               subject=subject, evidence=evidence, fix_hint=fix_hint)


def sort_gaps(gaps: list[Gap]) -> list[Gap]:
    """Deterministic order: layer (report order) · step · subject · status."""
    return sorted(dict.fromkeys(gaps),
                  key=lambda g: (LAYERS.index(g.layer), g.step or "", g.subject, g.status))


def exit_code(gaps: list[Gap]) -> int:
    statuses = {g.status for g in gaps}
    if "missing" in statuses:
        return EXIT_GAPS
    if "unknown" in statuses:
        return EXIT_UNKNOWN
    return EXIT_READY


def _counts(gaps: list[Gap], key: str, values: tuple[str, ...]) -> dict[str, dict[str, int]]:
    out = {v: {s: 0 for s in STATUSES} for v in values}
    for g in gaps:
        out[getattr(g, key)][g.status] += 1
    return out


def summary(gaps: list[Gap]) -> dict[str, Any]:
    by_status = {s: sum(1 for g in gaps if g.status == s) for s in STATUSES}
    return {"by_layer": _counts(gaps, "layer", LAYERS),
            "by_owner": _counts(gaps, "owner", OWNERS),
            "by_status": by_status, "exit": exit_code(gaps)}


def report_json(*, workflow: str, pack: str, pack_version: str | None, generated_at: str,
                sources: dict[str, Any], gaps: list[Gap]) -> dict[str, Any]:
    """The fixed output shape (spec §Design "Output JSON")."""
    ordered = sort_gaps(gaps)
    return {"workflow": workflow, "pack": pack, "pack_version": pack_version,
            "generated_at": generated_at, "sources": sources,
            "gaps": [g.as_dict() for g in ordered], "summary": summary(ordered)}


def _md_cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def report_markdown(doc: dict[str, Any]) -> str:
    """Vietnamese Markdown grouped by owner, then layer; one row per gap
    (status · step · subject · evidence · fix_hint). ``doc`` is :func:`report_json`."""
    gaps = [Gap(**g) for g in doc["gaps"]]
    s = doc["summary"]
    lines = [f"# Sẵn sàng E2E thật trên CI — `{doc['workflow']}` (pack `{doc['pack']}`)", "",
             f"Sinh lúc: {doc['generated_at']} · nguồn registry: "
             f"{doc['sources'].get('endpoints')} · exit: {s['exit']}", "",
             f"Tổng: {s['by_status']['missing']} thiếu · {s['by_status']['unknown']} chưa rõ · "
             f"{s['by_status']['ok']} ok.", ""]
    for owner in OWNERS:
        mine = [g for g in gaps if g.owner == owner]
        if not mine:
            continue
        open_count = sum(1 for g in mine if g.status != "ok")
        lines += [f"## {_OWNER_LABEL[owner]} — {open_count} việc còn mở / {len(mine)} mục", ""]
        for layer in LAYERS:
            rows = [g for g in mine if g.layer == layer]
            if not rows:
                continue
            lines += [f"### {_LAYER_LABEL[layer]} (`{layer}`)", "",
                      "| Trạng thái | Bước | Đối tượng | Bằng chứng | Cách đóng |",
                      "|---|---|---|---|---|"]
            lines += [f"| {_STATUS_LABEL[g.status]} | {_md_cell(g.step or '—')} | "
                      f"`{_md_cell(g.subject)}` | {_md_cell(g.evidence)} | "
                      f"{_md_cell(g.fix_hint)} |" for g in rows]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


__all__ = [
    "EXIT_GAPS", "EXIT_NOT_FOUND", "EXIT_READY", "EXIT_UNKNOWN", "Gap", "LAYERS",
    "LAYER_OWNER", "OWNERS", "STATUSES", "exit_code", "gap", "report_json", "report_markdown",
    "sort_gaps", "summary",
]
