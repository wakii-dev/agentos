"""Presentation of a design spec (spec agentos-process-design-skill R-12): the summary at the
top, the gap tables a reader can act on, Vietnamese labels, and the extra style the
interactive parts need. Pure: data in, HTML out; colours come from the template's CSS
variables, so light and dark both hold.
"""

from __future__ import annotations

from _spec_common import OWNERS, E

STATUS_VI = {"missing": "Thiếu", "unknown": "Chưa xác định", "ok": "Đủ"}
LAYER_VI = {
    "tool": "Công cụ MCP",
    "skill": "Năng lực",
    "table": "Bảng dữ liệu",
    "file": "Tệp mẫu",
    "structure": "Cấu trúc quy trình",
    "env": "Cấu hình môi trường",
    "test": "Kiểm thử E2E",
    "governance": "Quản trị",
}

EXTRA_CSS = """
  .summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 12px; margin: 8px 0 24px; }
  .stat { background: var(--card); border: 1px solid var(--line); border-radius: 14px;
    padding: 14px 16px; }
  .stat .n { font-size: 26px; font-weight: 700; letter-spacing: -0.02em; display: block; }
  .stat .l { color: var(--muted); font-size: 12px; text-transform: uppercase;
    letter-spacing: .04em; }
  .stat.bad .n { color: var(--err); } .stat.act .n { color: var(--accent); }
  .stat.good .n { color: var(--ok); }
  .status { display: inline-block; padding: 6px 16px; border-radius: 999px; font-weight: 700;
    font-size: 15px; }
  .status.ready { background: rgba(29,138,78,.14); color: var(--ok); }
  .status.clarify { background: rgba(0,113,227,.12); color: var(--accent); }
  .status.wait { background: rgba(178,80,0,.14); color: var(--warn); }
  .chip { display: inline-block; margin-left: 6px; padding: 2px 10px; border-radius: 999px;
    font-size: 12px; font-weight: 600; border: 1px solid var(--line); }
  .chip.clarify { color: var(--accent); } .chip.wait { color: var(--warn); }
  .phase { display: inline-block; padding: 4px 12px; border-radius: 999px; font-weight: 600;
    font-size: 13px; background: rgba(0,113,227,.12); color: var(--accent); }
  .phase.ready { background: rgba(29,138,78,.12); color: var(--ok); }
  .badge { display: inline-block; font-size: 11px; font-weight: 600; padding: 1px 8px;
    border-radius: 999px; border: 1px solid var(--line); }
  .badge.missing { color: var(--err); border-color: var(--err); }
  .badge.unknown { color: var(--warn); border-color: var(--warn); }
  details { margin: 12px 0; } summary { cursor: pointer; color: var(--muted); }
  .q { border: 1px solid var(--line); border-radius: 12px; padding: 12px 16px; margin: 12px 0;
    background: var(--code-bg); }
  .q .qt { margin: 6px 0; font-weight: 600; } .q .qw { margin: 0 0 6px; font-size: 13px; }
  .q .opt { display: block; margin: 4px 0; cursor: pointer; }
  .q textarea, .answers textarea { width: 100%; font: inherit; font-size: 13px;
    border: 1px solid var(--line); border-radius: 8px; padding: 8px; background: var(--card);
    color: var(--ink); }
  .answers { border: 2px solid var(--accent); margin-top: 32px; }
  .answers textarea { font-family: "SF Mono", ui-monospace, Menlo, Consolas, monospace; }
  .answers button { margin-top: 8px; padding: 8px 18px; border-radius: 999px; border: 0;
    background: var(--accent); color: #fff; font-weight: 600; cursor: pointer; }
"""


#: the spec's overall status, first one that holds wins (R-13): (code, label, owners whose
#: NEW missing gaps put the design in it). Owners are ``_spec_common.OWNERS`` keys.
STATUSES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("clarify", "Cần làm rõ thêm", ()),
    ("wait_capability", "Đợi thêm skill/tool", ("agentos", "mcp_team")),
    ("wait_data", "Đợi dữ liệu / cấu hình", ("data_owner", "admin", "devops", "user")),
    ("wait_decision", "Đợi nghiệp vụ / B quyết định", ("business", "builder")),
)
READY = ("ready", "Có thể làm ngay")


def verdict(open_questions: int, new_missing: list[dict]) -> list[tuple[str, str, int]]:
    """Every status that holds, in priority order, each with its count (questions, or new
    missing gaps of its owners); ``[READY + 0]`` when none holds. The first is the status."""
    out = []
    for code, label, owners in STATUSES:
        n = (
            open_questions
            if code == "clarify"
            else sum(1 for g in new_missing if g.get("owner") in owners)
        )
        if n:
            out.append((code, label, n))
    if not out and any(
        g.get("owner") not in {o for _, _, os in STATUSES for o in os} for g in new_missing
    ):
        out.append(("wait_decision", "Đợi nghiệp vụ / B quyết định", len(new_missing)))
    return out or [(READY[0], READY[1], 0)]


def status_html(states: list[tuple[str, str, int]], slug: str) -> str:
    code, label, _ = states[0]
    cls = "ready" if code == "ready" else ("clarify" if code == "clarify" else "wait")
    tail = f" — duyệt bằng <code>approve spec {E(slug)}</code> rồi dựng" if code == "ready" else ""
    chips = "".join(
        f'<span class="chip {"clarify" if c == "clarify" else "wait"}">{E(lab)} · {n}</span>'
        for c, lab, n in states[1:]
    )
    return (
        f'<p><span class="status {cls}" data-status="{E(code)}">Trạng thái: {E(label)}'
        f"</span>{tail} {chips}</p>"
    )


def summary(
    *,
    phase_open: int,
    slug: str,
    states: list[tuple[str, str, int]],
    steps: int,
    new_steps: int,
    needs: int,
    orders: int,
    lint_new: int,
    version: str | None,
    ci_version: str | None,
    resolved: int,
) -> str:
    """The row of figures at the top of §Context."""
    phase = status_html(states, slug)
    cards = [
        ("", steps, "bước trong bản nháp"),
        ("good", new_steps, "bước mới / sửa"),
        ("bad" if needs else "good", needs, "bước còn thiếu"),
        ("bad" if orders else "good", orders, "việc cần đặt hàng"),
        ("act" if phase_open else "good", phase_open, "câu hỏi mở"),
        ("bad" if lint_new else "good", lint_new, "lỗi kiểm pack mới"),
    ]
    if resolved:
        cards.append(("good", resolved, "điểm catalog CI xác nhận đủ"))
    html = "".join(
        f'<div class="stat {c}"><span class="n">{n}</span><span class="l">{E(label)}</span></div>'
        for c, n, label in cards
    )
    ver = ""
    if version:
        ver = (
            f'<p class="muted">Phiên bản nháp <code>{E(version)}</code>'
            + (f" · đang chạy trên CI <code>{E(ci_version)}</code>" if ci_version else "")
            + "</p>"
        )
    return f'<p>{phase}</p><div class="summary">{html}</div>{ver}'


def _hint(g: dict) -> str:
    """A declared gap (a ``need`` step) is an order to its owner, said plainly."""
    if str(g.get("subject", "")).startswith("declared_gaps["):
        return f"Đặt hàng {OWNERS.get(g['owner'], g['owner'])}"
    return str(g.get("fix_hint") or "")


def _what(g: dict) -> str:
    if str(g.get("subject", "")).startswith("declared_gaps["):
        return E(g.get("evidence") or "")
    return f"<code>{E(g['subject'])}</code>"


def _rows(gaps: list[dict]) -> str:
    return "".join(
        f'<tr><td><span class="badge {E(g["status"])}">{E(STATUS_VI.get(g["status"], g["status"]))}'
        f"</span></td><td>{E(LAYER_VI.get(g['layer'], g['layer']))}</td>"
        f"<td>{E(OWNERS.get(g['owner'], g['owner']))}</td><td>{E(g.get('step') or '—')}</td>"
        f"<td>{_what(g)}</td><td>{E(_hint(g))}</td></tr>"
        for g in gaps
    )


_HEAD = (
    "<tr><th>Trạng thái</th><th>Lớp</th><th>Ai làm</th><th>Bước</th><th>Thiếu gì</th>"
    "<th>Việc cần làm</th></tr>"
)


def gap_tables(new: list[dict], old: list[dict], resolved: list[dict], note: str | None) -> str:
    """New gaps first (what this design asks for), then — folded — what the shipped
    workflow already lacked, then what the live catalog closed."""
    out = ["<h3>Cần đặt hàng (khoảng thiếu mới của thiết kế này)</h3>"]
    out.append(
        f"<table>{_HEAD}{_rows(new)}</table>"
        if new
        else '<p class="ok">Không có khoảng thiếu mới.</p>'
    )
    if old:
        out.append(
            f"<details><summary>Đã thiếu từ trước ở bản đang chạy ({len(old)}) — không "
            f"đặt hàng lại</summary><table>{_HEAD}{_rows(old)}</table></details>"
        )
    if resolved:
        items = "".join(
            f"<li><code>{E(r['subject'])}</code> — {E(r['why'])}</li>" for r in resolved
        )
        out.append(
            f"<details><summary>Catalog CI xác nhận đã đủ ({len(resolved)}) — không còn "
            f"là khoảng thiếu</summary><ul>{items}</ul></details>"
        )
    if note:
        out.append(f'<p class="muted">{E(note)}</p>')
    return "\n".join(out)


__all__ = [
    "EXTRA_CSS",
    "LAYER_VI",
    "READY",
    "STATUSES",
    "STATUS_VI",
    "gap_tables",
    "status_html",
    "summary",
    "verdict",
]
