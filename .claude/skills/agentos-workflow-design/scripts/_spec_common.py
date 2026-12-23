"""Helpers shared by the two spec generators (readiness-only and brief). Stdlib only."""

from __future__ import annotations

import html
import re
import sys

SECTIONS = [
    "Changelog",
    "Context",
    "Requirements",
    "Design",
    "Tasks",
    "Verification",
    "Open Questions",
    "References",
    "Reviewer Log",
]
LAYERS = ["tool", "skill", "table", "file", "structure", "env", "test", "governance"]
OWNERS = {
    "agentos": "AgentOS (code)",
    "mcp_team": "Team MCP",
    "data_owner": "Chủ dữ liệu",
    "business": "Nghiệp vụ",
    "devops": "DevOps",
    "builder": "B (Builder)",
    # from the live catalog (GET /skill-catalog blockers); readiness never uses them
    "admin": "Admin tenant",
    "user": "Người chạy (PAT)",
}
CLS = {"missing": "bad", "unknown": "act", "ok": "good"}
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def E(s: object) -> str:
    """HTML-escape JSON text; `$` too, so data like `${table.*}` never reads as a template slot."""
    return html.escape(str(s)).replace("$", "&#36;")


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
#: a Vietnamese phone number (0… / +84… / 84…) or a 12-digit citizen id, standing alone
_NUMBER = re.compile(r"(?<![\w.-])(?:(?:\+?84|0)\d{9,10}|\d{12})(?![\w-])")


def redact(text: object) -> str:
    """Text that leaves the machine (the plan page, the message to a platform team) with
    e-mail addresses, phone numbers and citizen ids masked (review #3320 P2-12). Ticket and
    process codes (VADS-6827, SR-17.1) are kept."""
    out = _EMAIL.sub("[email]", str(text))
    return _NUMBER.sub("[số đã che]", out)


def die(msg: str) -> None:
    print(f"gen_spec: {msg}", file=sys.stderr)
    sys.exit(4)


def open_gaps(rep: dict) -> list[dict]:
    """Non-ok gaps, deduped by (layer, subject), in layer order then owner."""
    seen, out = set(), []
    for g in rep["gaps"]:
        key = (g["layer"], g["subject"])
        if g["status"] != "ok" and key not in seen:
            seen.add(key)
            out.append(g)
    order = {k: i for i, k in enumerate(LAYERS)}
    return sorted(
        out,
        key=lambda g: (
            order.get(g["layer"], 99),
            list(OWNERS).index(g["owner"]) if g["owner"] in OWNERS else 99,
        ),
    )


def layer_status(rep: dict, layer: str) -> str:
    c = rep["summary"]["by_layer"].get(layer, {})
    return "missing" if c.get("missing") else "unknown" if c.get("unknown") else "ok"


def md(s: object) -> str:
    return str(s if s is not None else "—").replace("|", "\\|").replace("\n", " ")


def gate_cmd(wf: str) -> str:
    return f"python scripts/wf_readiness.py --workflow {wf} --json"


def gate_cell(wf: str, g: dict) -> str:
    return (
        f"<code>{E(gate_cmd(wf))}</code> — không còn gap "
        f"<code>{E(g['layer'])}/{E(g['subject'])}</code>"
    )


def task_text(g: dict, owner_tag: bool = False) -> str:
    who = f"<strong>[{E(OWNERS.get(g['owner'], g['owner']))}]</strong> " if owner_tag else ""
    return f'{who}{E(g["fix_hint"])} <span class="muted">({E(g["evidence"])})</span>'


def owner_rows(rep: dict) -> str:
    rows = []
    for o, c in rep["summary"]["by_owner"].items():
        rows.append(
            f"<tr><td>{E(OWNERS.get(o, o))}</td><td>{c.get('missing', 0)}</td>"
            f"<td>{c.get('unknown', 0)}</td><td>{c.get('ok', 0)}</td></tr>"
        )
    s = rep["summary"]["by_status"]
    rows.append(
        f"<tr><td><strong>Tổng</strong></td><td>{s.get('missing', 0)}</td>"
        f"<td>{s.get('unknown', 0)}</td><td>{s.get('ok', 0)}</td></tr>"
    )
    return (
        "<table><tr><th>Owner</th><th>Missing</th><th>Unknown</th><th>OK</th></tr>"
        + "".join(rows)
        + "</table>"
    )


def sec(body: str) -> str:
    return f'<section class="card">\n{body}\n  </section>'
