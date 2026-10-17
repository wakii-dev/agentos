#!/usr/bin/env python3
"""Render docs/project/tracker.md → docs/project/tracker.html.

tracker.md stays the ONE source (edited by hand, diff-friendly in MRs); the HTML is
generated from it, never edited. Run after changing the .md (same commit):

    python3 docs/project/_tools/gen-tracker-html.py

Handles exactly the markdown subset tracker.md uses — headings, tables, bullet
lists, blockquotes, **bold**, `code`, [links](…) — with no third-party dependency.
"""
from __future__ import annotations

import html
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[3]
SRC = ROOT / "docs/project/tracker.md"
OUT = ROOT / "docs/project/tracker.html"

# Status emoji → row/cell tone, so a table reads at a glance.
TONE = [("⛔", "blocked"), ("🔄", "doing"), ("🟡", "partial"), ("✅", "done"), ("⬜", "todo")]


def inline(text: str) -> str:
    out, parts = [], re.split(r"(`[^`]+`)", text)
    for part in parts:
        if part.startswith("`") and part.endswith("`") and len(part) > 1:
            out.append(f"<code>{html.escape(part[1:-1])}</code>")
            continue
        p = html.escape(part)
        p = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", p)
        p = re.sub(r"\[([^\]]+)\]\(([^)]+)\)",
                   lambda m: f'<a href="{m.group(2).replace(".md", ".html") if m.group(2) == "tracker.md" else m.group(2)}">{m.group(1)}</a>', p)
        out.append(p)
    return "".join(out)


def tone(cells: list[str]) -> str:
    for mark, name in TONE:
        if any(c.strip().startswith(mark) or c.strip() == mark for c in cells):
            return name
    return ""


def render(md: str) -> str:
    lines, out, i = md.splitlines(), [], 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("|"):
            block = []
            while i < len(lines) and lines[i].startswith("|"):
                block.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = block[0], [r for r in block[1:] if not all(re.fullmatch(r":?-+:?", c) for c in r)]
            out.append('<div class="tw"><table><thead><tr>' + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>")
            for row in body:
                t = tone(row)
                out.append(f'<tr class="{t}">' + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>")
            out.append("</tbody></table></div>")
            continue
        m = re.match(r"(#{1,4}) (.*)", line)
        if m:
            n = len(m.group(1))
            out.append(f"<h{n}>{inline(m.group(2))}</h{n}>")
        elif line.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].startswith(">"):
                quote.append(inline(lines[i].lstrip("> ").rstrip()))
                i += 1
            out.append("<blockquote>" + "<br>".join(quote) + "</blockquote>")
            continue
        elif re.match(r"\s*- ", line):
            items = []
            while i < len(lines) and re.match(r"\s*- ", lines[i]):
                depth = (len(lines[i]) - len(lines[i].lstrip())) // 2
                items.append(f'<li class="d{depth}">{inline(lines[i].strip()[2:])}</li>')
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        elif line.strip() == "---":
            out.append("<hr>")
        elif line.strip():
            out.append(f"<p>{inline(line)}</p>")
        i += 1
    return "\n".join(out)


CSS = """
:root{--bg:#f5f7fc;--card:#fff;--ink:#152238;--muted:#64748b;--line:#dbe4ef;--accent:#3157d5;
 --done:#1d8a4e;--partial:#d97706;--todo:#94a3b8;--blocked:#c4264a;--doing:#0071e3}
@media(prefers-color-scheme:dark){:root{--bg:#101b31;--card:#172641;--ink:#eef4fb;--muted:#9aabc0;--line:#22344c;--accent:#7ea2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
 font:14px/1.6 -apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",Roboto,sans-serif}
main{max-width:1180px;margin:0 auto;padding:32px 24px 64px}
h1{font-size:30px;letter-spacing:-.02em;margin:0 0 8px}h2{font-size:20px;margin:36px 0 12px}
h3{font-size:16px;margin:24px 0 8px;color:var(--muted)}a{color:var(--accent)}
blockquote{margin:0 0 16px;padding:12px 16px;border-left:4px solid var(--accent);background:var(--card);border-radius:10px;color:var(--muted)}
code{font:12.5px ui-monospace,SFMono-Regular,Menlo,monospace;background:color-mix(in srgb,var(--accent) 10%,transparent);padding:1px 5px;border-radius:5px}
hr{border:0;border-top:1px solid var(--line);margin:24px 0}ul{padding-left:20px}li.d1{margin-left:20px}
.tw{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:0 8px 24px rgba(16,35,63,.05)}
table{width:100%;border-collapse:collapse}th,td{padding:8px 12px;text-align:left;vertical-align:top;border-top:1px solid var(--line)}
th{border-top:0;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);background:color-mix(in srgb,var(--line) 35%,transparent)}
tr.done td:first-child{box-shadow:inset 4px 0 var(--done)}tr.partial td:first-child{box-shadow:inset 4px 0 var(--partial)}
tr.todo td:first-child{box-shadow:inset 4px 0 var(--todo)}tr.blocked td:first-child{box-shadow:inset 4px 0 var(--blocked)}
tr.doing td:first-child{box-shadow:inset 4px 0 var(--doing)}
tr.done{background:color-mix(in srgb,var(--done) 6%,transparent)}tr.partial{background:color-mix(in srgb,var(--partial) 7%,transparent)}
tr.blocked{background:color-mix(in srgb,var(--blocked) 7%,transparent)}
.gen{color:var(--muted);font-size:12px;margin-top:32px}
"""


def main() -> None:
    body = render(SRC.read_text(encoding="utf-8"))
    OUT.write_text(f"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AgentOS v3 — Bảng theo dõi dự án</title><style>{CSS}</style></head>
<body><main>
{body}
<p class="gen">Trang này sinh tự động từ <code>docs/project/tracker.md</code> bằng
<code>docs/project/_tools/gen-tracker-html.py</code> — sửa file .md, đừng sửa file này.</p>
</main></body></html>
""", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
