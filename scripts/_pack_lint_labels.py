"""pack_lint ``display_label``: an MCP server's ``display_name`` is an END-USER label.

"Kết nối của tôi" lists ``mcp_servers.display_name`` verbatim (the seed writes the pack's
value). A catalog note left in it — provenance ("code port/copy từ …"), a plan ("đang lên
kế hoạch"), an open question ("tên chưa nêu") — reached the person registering a
connection (GitLab #1661). Notes live in ``docs/specs/_tools/dwf_server_notes.py``; this check keeps
every pack's labels short and free of those markers. Offline, deterministic, no use case.
"""
from __future__ import annotations

from _pack_lint_checks import Finding

#: Longest label the connection picker shows without cutting it.
MAX_LABEL_CHARS = 48
#: Wording that only makes sense to the people maintaining the catalog (case-insensitive).
INTERNAL_MARKERS: tuple[str, ...] = (
    "đang lên kế hoạch", "planned", "chưa nêu", "port/copy", "alias:", "aegis", "todo", "tbd",
)


def label_problem(label: str) -> str | None:
    """Why ``label`` is not an end-user label, or ``None`` when it is."""
    text = (label or "").strip()
    if not text:
        return None  # absent ⇒ the seed keeps the row's name (writers._seed_mcp_servers)
    low = text.casefold()
    hits = [m for m in INTERNAL_MARKERS if m in low]
    if hits:
        return f"internal note {hits} in an end-user label — move it to dwf_server_notes.SERVER_NOTES"
    if len(text) > MAX_LABEL_CHARS:
        return f"{len(text)} chars > {MAX_LABEL_CHARS} — keep the product name only"
    return None


def check_display_labels(pack: dict, ctx) -> list[Finding]:
    """Every ``mcp_servers[].display_name`` is a short product name."""
    out = []
    for i, server in enumerate(pack.get("mcp_servers") or []):
        problem = label_problem(str((server or {}).get("display_name") or ""))
        if problem:
            out.append(Finding("display_label", f"$.mcp_servers[{i}].display_name", problem))
    return out
