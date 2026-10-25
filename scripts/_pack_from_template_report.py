"""Mapping report of ``scripts/pack_from_template.py`` (markdown, deterministic).

Lists, per R-21: steps mapped to an existing library definition, steps that need a NEW
definition ("cần skill mới", grouped by definition key — the library backlog), platform
notify steps, human/approval steps, the platform's own activity steps and the rows that
get NO step (with the reason — Wave L ``platform_rows``), and per-pack totals. A row split
into parts is cited as ``<WF>#<TT>.<n>``.
"""
from __future__ import annotations

import collections

from _pack_from_template_build import APPROVAL, HUMAN, MAPPED, NEW, PARTIAL, LibDef
from _pack_from_template_rows import DEVICE
from _pack_from_template_steps import DROPPED, NOTIFY, PLATFORM

_LABEL = {MAPPED: "đã ánh xạ", PARTIAL: "ánh xạ một phần", NEW: "cần skill mới",
          NOTIFY: "bước thông báo (notify_send)",
          APPROVAL: "bước duyệt (approval)", HUMAN: "bước người làm (approval + degrade)",
          PLATFORM: "bước nền tảng (activity dataset)",
          DROPPED: "không sinh bước (không có việc cho hệ thống)",
          DEVICE: "bước trên máy (chờ bản ghi thao tác)"}
_ORDER = (MAPPED, PARTIAL, NEW, NOTIFY, APPROVAL, HUMAN, PLATFORM, DROPPED, DEVICE)


def _cite(r: dict) -> str:
    return f"{r['wf']}#{r['part'] or r['tt']}"


def render(packs: dict, records: list[dict], library: list[LibDef], sources: dict) -> str:
    """``sources``: team -> template file name."""
    by_status = collections.Counter(r["status"] for r in records)
    by_team = collections.Counter(p["pack_id"].split("-", 1)[0] for p in packs.values()
                                  for w in p["workflows"] for _ in w["definition"]["steps"])
    per_team = ", ".join(f"{t} {n}" for t, n in sorted(by_team.items()))
    n_rows = len({(r["pack"], r["wf"], r["tt"]) for r in records})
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
           f" · step: **{sum(r['status'] != DROPPED for r in records)}** ({per_team}) từ "
           f"**{n_rows}** dòng skill",
           ""]
    out.append("| Trạng thái | Số step |")
    out.append("|---|---|")
    for k in _ORDER:
        out.append(f"| {_LABEL[k]} | {by_status[k]} |")
    out.append("")
    out.append("## Theo pack")
    out.append("")
    out.append("| Pack | Triển khai | WF | Step | đã ánh xạ | một phần | cần skill mới | thông báo | "
               "duyệt | người làm | nền tảng | không sinh bước | MCP server |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    per = collections.defaultdict(collections.Counter)
    for r in records:
        per[r["pack"]][r["status"]] += 1
    for stem in sorted(packs):
        p, c = packs[stem], per[stem]
        dep = p["deployment"]
        where = ", ".join(dep["tenants"]) if dep["kind"] == "ho_shared" else p["tenant_id"]
        servers = ", ".join(s["server_key"] for s in p["mcp_servers"]) or "—"
        out.append(f"| `{stem}` | {dep['kind']}: {where} | {len(p['workflows'])} | "
                   f"{sum(c.values()) - c[DROPPED]} | {c[MAPPED]} | {c[PARTIAL]} | {c[NEW]} | "
                   f"{c[NOTIFY]} | {c[APPROVAL]} | {c[HUMAN]} | {c[PLATFORM]} | {c[DROPPED]} | "
                   f"{servers} |")
    out.append("")
    out.append("## Cần skill mới — theo khoá định nghĩa (backlog thư viện)")
    out.append("")
    need: dict[str, list] = collections.defaultdict(list)
    why: dict[str, set] = collections.defaultdict(set)
    for r in records:
        for k in (r["keys"] if r["status"] == NEW else r["uncovered"] if r["status"] == PARTIAL else []):
            need[k].append(_cite(r))
            if r.get("pending"):
                why[k].add(r["pending"])
    out.append("| # | Khoá định nghĩa | Lượt | Dòng template | Lý do chờ |")
    out.append("|---|---|---|---|---|")
    for i, (k, rows) in enumerate(sorted(need.items(), key=lambda x: (-len(x[1]), x[0])), 1):
        out.append(f"| {i} | `{k}` | {len(rows)} | {', '.join(rows)} | "
                   f"{'; '.join(sorted(why[k])) or '—'} |")
    out.append("")
    out.append("## Không sinh bước — dòng template không có việc cho workflow")
    out.append("")
    out.append("| Dòng template | Pack | Lý do |")
    out.append("|---|---|---|")
    for r in (r for r in records if r["status"] == DROPPED):
        out.append(f"| {_cite(r)} | `{r['pack']}` | {r['reason']} |")
    out.append("")
    out.append("## Chờ điều kiện thật — bước người làm thay / bước trên máy (S3i-gen)")
    out.append("")
    out.append("| Dòng template | Pack | Bước | Lý do |")
    out.append("|---|---|---|---|")
    for r in records:
        if r.get("placeholder"):
            out.append(f"| {_cite(r)} | `{r['pack']}` | người làm | {r['placeholder']} |")
        elif r["status"] == DEVICE:
            out.append(f"| {_cite(r)} | `{r['pack']}` | trên máy | {r['reason']} |")
    out.append("")
    out.append("## Bước nền tảng — activity của platform (tác giả điền cấu hình)")
    out.append("")
    out.append("| Dòng template | Pack | Loại |")
    out.append("|---|---|---|")
    for r in (r for r in records if r["status"] == PLATFORM):
        out.append(f"| {_cite(r)} | `{r['pack']}` | `{r['skill_type']}` |")
    out.append("")
    out.append("## Đã ánh xạ — định nghĩa thư viện được dùng")
    out.append("")
    used: dict[str, list] = collections.defaultdict(list)
    for r in records:
        if r["ref"]:
            used[r["ref"]].append(_cite(r) + (" (một phần)" if r["status"] == PARTIAL else ""))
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
