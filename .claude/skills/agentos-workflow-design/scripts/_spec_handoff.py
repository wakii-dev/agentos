"""The orchestrator handoff and the "already exists" note of a generated spec (split out of
``gen_spec.py`` to keep it inside its size budget; behaviour unchanged)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _spec_common import (  # noqa: E402
    OWNERS,
    E,
    gate_cell,
    gate_cmd,
    md,
    open_gaps,
    task_text,
)


def handoff_md(rep: dict, slug: str, repo: Path) -> str:
    wf, gaps = rep["workflow"], open_gaps(rep)
    groups = {o: [g for g in gaps if g["owner"] == o] for o in OWNERS}
    groups = {o: gs for o, gs in groups.items() if gs}
    idx = {id(g): i for i, g in enumerate(gaps, 1)}
    L = [
        f"# {slug} — Execution Prompt",
        (
            f"> Plan: docs/specs/{slug}.html (CHỜ `approve spec {slug}`) · Stages: "
            f"{len(groups) + 1}"
            f" · Deliverables: {len(gaps) + 1}"
        ),
        "",
        f"## TASK            Đưa `{wf}` tới E2E thật trên CI: đóng mọi gap của `wf_readiness`.",
        f"## WORKING DIR     {repo}, nhánh feat/<n>-{slug} (cắt từ ci)",
        (
            f"## CONTEXT         wf_readiness exit {rep['summary']['exit']} lúc "
            f"{rep.get('generated_at', '')};"
            f" {len(gaps)} gap mở; pack `{rep.get('pack', '')}`."
        ),
        "## OWNER DECISIONS các OQ của spec (gap unknown) — B trả lời trước stage tương ứng",
        (
            "## CONSTRAINTS     G0, G4 (đọc module + caller trước), G13 (chỉ EKS), P1.2 (không "
            "per-case),"
            " P3, P5; không commit trong stage"
        ),
        "",
        "## STAGES (DAG)",
    ]
    for k, (o, gs) in enumerate(groups.items(), 1):
        kind = "AgentOS code" if o == "agentos" else f"chờ ngoài — {OWNERS[o]}"
        L += [
            "",
            f"### Stage {k}: {kind}   — Reads: {slug}-stage-{k - 1}-done.md"
            if k > 1
            else f"### Stage {k}: {kind}",
            "| Agent | Deliverables (T-x) | FILES TO WRITE | Template / canonical path |",
            "|---|---|---|---|",
        ]
        for g in gs:
            who = "M" if o == "agentos" else OWNERS[o]
            L.append(
                f"| {who} | T-{idx[id(g)]} {g['layer']}/{md(g['subject'])}: {md(g['evidence'])} → "
                f"{md(g['fix_hint'])} | điền trước khi chạy (G4.1) | theo fix_hint |"
            )
        L += [
            f"- Exit gate: `{gate_cmd(wf)}` không còn gap của stage này",
            f"- Handoff: docs/_handoff/{slug}-stage-{k}-done.md",
        ]
    L += [
        "",
        (
            f"### Final stage: T-{len(gaps) + 1} `{gate_cmd(wf)}` ⇒ exit 0 → real E2E "
            "(`bash scripts/e2e-local.sh --target eks --quick`) → senior review (G8) → scan (G9) "
            "→ commit"
        ),
        "",
        (
            "## ORCHESTRATOR    re-read spec each stage · chạy stage qua sub-agent · verify exit "
            "gate "
            'bằng lệnh · stage "chờ ngoài" = theo dõi issue, không mock · viết handoff · launch '
            "next"
        ),
        (
            "## ERROR RECOVERY  agent thiếu ⇒ chạy lại phần thiếu · infra down ⇒ restart, không "
            "mock · "
            "job dài ⇒ background · freshness tool không có ⇒ ghi `unverified`"
        ),
        "## FINAL EXIT      R/T 100% ✅ · wf_readiness exit 0 · E2E xanh · review 0 P0–P1 · scan "
        "CLEAN · commit",
        "",
    ]
    return "\n".join(L)


def existing_md(rep: dict, spec_path: Path, spec_rel: str, day: str) -> str:
    wf, gaps = rep["workflow"], open_gaps(rep)
    text = spec_path.read_text(encoding="utf-8")
    t_next = max([int(x) for x in re.findall(r">T-(\d+)<", text)] or [0]) + 1
    oq_next = max([int(x) for x in re.findall(r">OQ-(\d+)<", text)] or [0]) + 1
    m = re.search(r"<h2>Tasks</h2>(.*?)(?:<h2>|$)", text, re.DOTALL)
    hdr = (
        re.findall(
            r"<th>(.*?)</th>", re.search(r"<tr><th>.*?</tr>", m.group(1), re.DOTALL).group(0)
        )
        if m and "<th>" in m.group(1)
        else ["ID", "Task", "Owner", "Depends", "Status", "Exit gate"]
    )
    tag = not any("owner" in h.lower() for h in hdr)

    def cell(h: str, i: int, g: dict) -> str:
        h = h.lower()
        return (
            f"T-{i}"
            if h == "id"
            else gate_cell(wf, g)
            if "exit" in h
            else "⬜"
            if "status" in h
            else E(OWNERS.get(g["owner"], g["owner"]))
            if "owner" in h
            else task_text(g, tag)
            if h.startswith("task")
            else "—"
        )

    s = rep["summary"]
    L = [
        f"# {wf} — readiness gap ({day})",
        "",
        (
            "Sinh bởi `.claude/skills/agentos-workflow-design/scripts/gen_spec.py` từ "
            f"`{gate_cmd(wf)}` "
            f"(exit {s['exit']}, lúc {rep.get('generated_at', '')}). Spec đã có: `{spec_rel}` — "
            "KHÔNG sửa tự "
            "động (OQ-1 của spec wf-readiness); chèn tay các dòng ở cuối file nếu B đồng ý."
        ),
        "",
        (
            f"Tổng: missing {s['by_status'].get('missing', 0)} · unknown "
            f"{s['by_status'].get('unknown', 0)} · "
            f"ok {s['by_status'].get('ok', 0)} · nguồn registry "
            f"`{rep.get('sources', {}).get('endpoints')}`"
        ),
        "",
        "## Theo owner",
        "",
        "| Owner | Missing | Unknown | OK |",
        "|---|---|---|---|",
    ]
    L += [
        f"| {OWNERS.get(o, o)} | {c.get('missing', 0)} | {c.get('unknown', 0)} | {c.get('ok', 0)} |"
        for o, c in s["by_owner"].items()
    ]
    L += [
        "",
        "## Gap mở (gộp theo layer + subject)",
        "",
        "| Status | Layer | Owner | Step | Subject | Evidence | Fix hint |",
        "|---|---|---|---|---|---|---|",
    ]
    L += [
        f"| {g['status']} | {g['layer']} | {OWNERS.get(g['owner'], g['owner'])} | "
        f"{md(g['step'])} | "
        f"`{md(g['subject'])}` | {md(g['evidence'])} | {md(g['fix_hint'])} |"
        for g in gaps
    ]
    L += ["", f"## Dòng `<tr>` cho §Tasks của `{spec_rel}` (cột: {' · '.join(hdr)})", "", "```html"]
    L += [
        "<tr>" + "".join(f"<td>{cell(h, i, g)}</td>" for h in hdr) + "</tr>"
        for i, g in enumerate(gaps, t_next)
    ]
    L += ["```", "", "## Dòng `<tr>` cho §Open Questions (gap unknown)", "", "```html"]
    L += [
        f"<tr><td>OQ-{i}</td><td>Nguồn nào xác nhận <code>{E(g['layer'])}/{E(g['subject'])}"
        "</code>? "
        f"({E(g['evidence'])})</td><td>—</td><td>—</td></tr>"
        for i, g in enumerate([g for g in gaps if g["status"] == "unknown"], oq_next)
    ]
    return "\n".join(L + ["```", ""])
