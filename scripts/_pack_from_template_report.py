"""Mapping report of ``scripts/pack_from_template.py`` (markdown, deterministic).

Lists, per R-21: rows mapped to an existing library definition, rows mapped partly,
rows that need a NEW definition ("cần skill mới", grouped by definition key — the
library backlog), human/approval steps, and per-pack totals.
"""
from __future__ import annotations

import collections

from _pack_from_template_build import APPROVAL, HUMAN, MAPPED, NEW, PARTIAL, LibDef

_LABEL = {MAPPED: "đã ánh xạ", PARTIAL: "ánh xạ một phần", NEW: "cần skill mới",
          APPROVAL: "bước duyệt (approval)", HUMAN: "bước người làm (approval + degrade)"}


def render(packs: dict, records: list[dict], library: list[LibDef], sources: dict) -> str:
    """``sources``: team -> template file name."""
    by_status = collections.Counter(r["status"] for r in records)
    by_team = collections.Counter(p["pack_id"].split("-", 1)[0] for p in packs.values()
                                  for w in p["workflows"] for _ in w["definition"]["steps"])
    per_team = ", ".join(f"{t} {n}" for t, n in sorted(by_team.items()))
    out = ["# digital-worker-factory — Stage 0B gen: báo cáo ánh xạ template → pack v2",
           "",
           "> Sinh tự động bởi `scripts/pack_from_template.py` — không sửa tay; chạy lại để cập nhật.",
           "",
           "## Nguồn",
           "",
           f"- Template: {', '.join(f'`{k}` = {v}' for k, v in sorted(sources.items()))}",
           f"- Thư viện: {len({(d.skill_id, d.version) for d in library})} định nghĩa published có khoá "
           f"({', '.join(sorted({d.pack_id for d in library})) or 'chưa có pack library-*.json'})",
           "",
           "## Tổng",
           "",
           f"- Pack: **{len(packs)}** · workflow: **{sum(len(p['workflows']) for p in packs.values())}**"
           f" · step = dòng skill: **{len(records)}** ({per_team})",
           ""]
    out.append("| Trạng thái | Số dòng |")
    out.append("|---|---|")
    for k in (MAPPED, PARTIAL, NEW, APPROVAL, HUMAN):
        out.append(f"| {_LABEL[k]} | {by_status[k]} |")
    out.append("")
    out.append("## Theo pack")
    out.append("")
    out.append("| Pack | Triển khai | WF | Step | đã ánh xạ | một phần | cần skill mới | duyệt | người làm | MCP server |")
    out.append("|---|---|---|---|---|---|---|---|---|---|")
    per = collections.defaultdict(collections.Counter)
    for r in records:
        per[r["pack"]][r["status"]] += 1
    for stem in sorted(packs):
        p, c = packs[stem], per[stem]
        dep = p["deployment"]
        where = ", ".join(dep["tenants"]) if dep["kind"] == "ho_shared" else p["tenant_id"]
        servers = ", ".join(s["server_key"] for s in p["mcp_servers"]) or "—"
        out.append(f"| `{stem}` | {dep['kind']}: {where} | {len(p['workflows'])} | "
                   f"{sum(c.values())} | {c[MAPPED]} | {c[PARTIAL]} | {c[NEW]} | {c[APPROVAL]} | "
                   f"{c[HUMAN]} | {servers} |")
    out.append("")
    out.append("## Cần skill mới — theo khoá định nghĩa (backlog thư viện)")
    out.append("")
    need: dict[str, list] = collections.defaultdict(list)
    for r in records:
        for k in (r["keys"] if r["status"] == NEW else r["uncovered"] if r["status"] == PARTIAL else []):
            need[k].append(f"{r['wf']}#{r['tt']}")
    out.append("| # | Khoá định nghĩa | Lượt | Dòng template |")
    out.append("|---|---|---|---|")
    for i, (k, rows) in enumerate(sorted(need.items(), key=lambda x: (-len(x[1]), x[0])), 1):
        out.append(f"| {i} | `{k}` | {len(rows)} | {', '.join(rows)} |")
    out.append("")
    out.append("## Đã ánh xạ — định nghĩa thư viện được dùng")
    out.append("")
    used: dict[str, list] = collections.defaultdict(list)
    for r in records:
        if r["ref"]:
            used[r["ref"]].append(f"{r['wf']}#{r['tt']}" + (" (một phần)" if r["status"] == PARTIAL else ""))
    if used:
        out.append("| skill_ref | Lượt | Dòng template |")
        out.append("|---|---|---|")
        for ref, rows in sorted(used.items()):
            out.append(f"| `{ref}` | {len(rows)} | {', '.join(rows)} |")
    else:
        out.append("_Chưa có định nghĩa thư viện nào khớp (chưa có pack `library-*.json` có khoá)._")
    out.append("")
    return "\n".join(out)


__all__ = ["render"]
