#!/usr/bin/env python3
"""Build a static `public/` site for GitLab Pages from the repo's HTML docs.

Layout produced:

    public/
      index.html                        (sprint-grouped landing page)
      HO_AgentOps_Platform_Roadmap_Architecture.html
      docs/
        adr/HO_AgentOps_Multi_Agent_Workflow_ADR.html
        design/sprint-NN-*.html
        plans/sprint-NN-*.html (+ HO_AgentOps_Next_Execution_Plan_v2.html)

Source HTML files are copied verbatim — no rewriting — so authored content
behaves identically locally and on Pages. `docs/requirements/` (the .docx
specs) is intentionally excluded so private requirements never ship to
Pages.
"""

from __future__ import annotations

import html
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"

ROADMAP = ROOT / "HO_AgentOps_Platform_Roadmap_Architecture.html"
ADR_DIR = ROOT / "docs" / "adr"
DESIGN_DIR = ROOT / "docs" / "design"
PLANS_DIR = ROOT / "docs" / "plans"
PROTOTYPES_DIR = ROOT / "docs" / "prototypes"


# ----------------------------- helpers ---------------------------------


# Match any `sprint-NN-<slug>.html`; the kind (plan vs sdd) is inferred
# from the directory (docs/plans → plan, docs/design → sdd) so docs whose
# slug doesn't end with -plan / -sdd (e.g. architecture-board-...) still
# get grouped under the right sprint.
SPRINT_RE = re.compile(r"^sprint-(\d{2})-(.+)\.html$")
TITLE_RE = re.compile(r"<title>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def read_title(path: Path, fallback: str) -> str:
    """Extract <title> from an HTML file; fall back to a given string."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return fallback
    m = TITLE_RE.search(text)
    if not m:
        return fallback
    return re.sub(r"\s+", " ", m.group(1)).strip() or fallback


def slug_to_label(slug: str) -> str:
    """`live-fptshop-tax-e2e-automation` → `Live FPT Shop tax e2e automation`."""
    words = slug.replace("_", "-").split("-")
    out: list[str] = []
    for w in words:
        if not w:
            continue
        # Preserve known acronyms / brand spellings.
        upper = w.upper()
        if upper in {"AF", "BO", "MVP", "SDK", "API", "UI", "CI", "E2E",
                     "FPT", "RBAC", "OTEL", "PII", "DR", "RPO", "RTO",
                     "JWT", "K8S"}:
            out.append(upper)
        elif w == "fptshop":
            out.append("FPT Shop")
        elif w == "longchau":
            out.append("Long Châu")
        else:
            out.append(w.capitalize())
    return " ".join(out)


# ----------------------------- copy stage ------------------------------


def copy_sources() -> None:
    if PUBLIC.exists():
        shutil.rmtree(PUBLIC)
    PUBLIC.mkdir(parents=True)

    # Roadmap at top of public/ so its href is /roadmap-like.
    if ROADMAP.exists():
        shutil.copy2(ROADMAP, PUBLIC / ROADMAP.name)

    for sub in ("adr", "design", "plans"):
        src = ROOT / "docs" / sub
        if not src.is_dir():
            continue
        dst = PUBLIC / "docs" / sub
        dst.mkdir(parents=True, exist_ok=True)
        for f in sorted(src.glob("*.html")):
            shutil.copy2(f, dst / f.name)

    # UX prototype — copy whole tree (HTML + shared/ CSS+JS).
    if PROTOTYPES_DIR.is_dir():
        dst = PUBLIC / "prototypes"
        shutil.copytree(PROTOTYPES_DIR, dst, dirs_exist_ok=True)


# ----------------------------- index stage -----------------------------


def collect_sprint_docs() -> dict[int, dict[str, list[tuple[str, str, str]]]]:
    """Return {sprint_no: {"plan": [(href, title, slug)], "sdd": [...]}}."""
    buckets: dict[int, dict[str, list[tuple[str, str, str]]]] = {}
    for kind_dir, kind in ((PLANS_DIR, "plan"), (DESIGN_DIR, "sdd")):
        for path in sorted(kind_dir.glob("sprint-*.html")):
            m = SPRINT_RE.match(path.name)
            if not m:
                continue
            sprint_no = int(m.group(1))
            # Strip the trailing -plan / -sdd suffix from the slug if present
            # so the human label is the same regardless of doc kind.
            slug = re.sub(r"-(plan|sdd)$", "", m.group(2))
            href = f"docs/{kind_dir.name}/{path.name}"
            title = read_title(path, fallback=slug_to_label(slug))
            buckets.setdefault(sprint_no, {"plan": [], "sdd": []})[kind].append(
                (href, title, slug)
            )
    return buckets


def collect_legacy_plans() -> list[tuple[str, str]]:
    """Non-sprint-named plans (e.g. HO_AgentOps_Next_Execution_Plan_v2)."""
    out: list[tuple[str, str]] = []
    for path in sorted(PLANS_DIR.glob("*.html")):
        if SPRINT_RE.match(path.name):
            continue
        href = f"docs/plans/{path.name}"
        title = read_title(path, fallback=path.stem)
        out.append((href, title))
    return out


def collect_adrs() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if not ADR_DIR.is_dir():
        return out
    for path in sorted(ADR_DIR.glob("*.html")):
        href = f"docs/adr/{path.name}"
        title = read_title(path, fallback=path.stem)
        out.append((href, title))
    return out


def render_index() -> str:
    sprints = collect_sprint_docs()
    adrs = collect_adrs()
    legacy_plans = collect_legacy_plans()

    rows: list[str] = []
    for sprint_no in sorted(sprints):
        bucket = sprints[sprint_no]
        plan_links = " · ".join(
            f'<a href="{html.escape(h)}">{html.escape(t)}</a>'
            for h, t, _ in bucket["plan"]
        ) or '<span class="muted">—</span>'
        sdd_links = " · ".join(
            f'<a href="{html.escape(h)}">{html.escape(t)}</a>'
            for h, t, _ in bucket["sdd"]
        ) or '<span class="muted">—</span>'
        rows.append(
            f"<tr><td><strong>Sprint {sprint_no:02d}</strong></td>"
            f"<td>{plan_links}</td><td>{sdd_links}</td></tr>"
        )

    adr_items = "\n".join(
        f'<li><a href="{html.escape(h)}">{html.escape(t)}</a></li>'
        for h, t in adrs
    ) or '<li class="muted">No ADRs published.</li>'

    legacy_items = "\n".join(
        f'<li><a href="{html.escape(h)}">{html.escape(t)}</a></li>'
        for h, t in legacy_plans
    )

    roadmap_link = (
        f'<a href="{html.escape(ROADMAP.name)}">'
        f'{html.escape(read_title(ROADMAP, fallback="Platform Roadmap & Architecture"))}'
        "</a>"
        if ROADMAP.exists()
        else '<span class="muted">Roadmap not published.</span>'
    )

    legacy_section = (
        f"<section><h2>Other plans</h2><ul>{legacy_items}</ul></section>"
        if legacy_items
        else ""
    )

    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>HO AgentOps — Documentation</title>
  <style>
    :root {{
      color-scheme: light dark;
      --bg:#f5f5f7; --paper:#fff; --ink:#1d1d1f; --muted:#6e6e73;
      --line:#d2d2d7; --accent:#007a78; --shadow:rgba(0,0,0,.05);
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg:#111113; --paper:#1c1c1e; --ink:#f5f5f7; --muted:#a1a1a6;
        --line:#3a3a3c; --shadow:rgba(0,0,0,.35);
      }}
    }}
    * {{ box-sizing:border-box; }}
    body {{
      margin:0; background:var(--bg); color:var(--ink); line-height:1.55;
      font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","SF Pro Text","Segoe UI",sans-serif;
    }}
    main {{ max-width:1120px; margin:0 auto; padding:48px 24px 80px; }}
    header, section {{
      background:var(--paper); border:1px solid var(--line); border-radius:18px;
      padding:28px 30px; margin-bottom:18px; box-shadow:0 18px 60px var(--shadow);
    }}
    h1 {{ margin:0 0 12px; font-size:clamp(30px,5vw,46px); letter-spacing:0; }}
    h2 {{ margin:0 0 14px; font-size:22px; letter-spacing:0; }}
    p {{ margin:0 0 10px; color:var(--muted); }}
    a {{ color:var(--accent); text-decoration:none; }}
    a:hover {{ text-decoration:underline; }}
    table {{ width:100%; border-collapse:collapse; margin-top:10px; font-size:14px; }}
    th, td {{ border:1px solid var(--line); padding:10px 12px; text-align:left; vertical-align:top; }}
    th {{ background:color-mix(in srgb,var(--paper),var(--bg) 55%); }}
    .muted {{ color:var(--muted); }}
    ul {{ margin:8px 0 0; padding-left:22px; }}
    li {{ margin:6px 0; }}
    .eyebrow {{ color:var(--accent); font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:.08em; }}
    @media (max-width:760px) {{
      main {{ padding:28px 14px 56px; }}
      header, section {{ padding:22px; border-radius:14px; }}
      table {{ display:block; overflow-x:auto; white-space:nowrap; }}
    }}
  </style>
</head>
<body>
<main>
  <header>
    <p class="eyebrow">HO AgentOps</p>
    <h1>Documentation</h1>
    <p>Roadmap, architecture decision records, sprint plans and sprint design documents. Generated from the repository by <code>scripts/build_pages.py</code>.</p>
  </header>

  <section>
    <h2>Roadmap &amp; Architecture</h2>
    <p>{roadmap_link}</p>
  </section>

  <section>
    <h2>UX Prototype (interactive)</h2>
    <p>Clickable HTML prototype of the redesigned AgentOps UI for non-tech users. Whole-system shell with deep-dive on the Finance reconciliation flow (drag-drop file upload + 4-step wizard + AI column-mapping matcher + approval slide-over). FRT-branded.</p>
    <p><a href="prototypes/index.html"><strong>→ Open prototype</strong></a> &nbsp;·&nbsp; <a href="prototypes/login.html">Login</a> &nbsp;·&nbsp; <a href="prototypes/templates.html">Templates</a> &nbsp;·&nbsp; <a href="prototypes/run-new.html">Run wizard</a> &nbsp;·&nbsp; <a href="prototypes/approvals.html">Approvals</a> &nbsp;·&nbsp; <a href="prototypes/audit.html">Audit</a> &nbsp;·&nbsp; <a href="prototypes/sessions.html">Sessions</a> &nbsp;·&nbsp; <a href="prototypes/builder.html">Builder</a> &nbsp;·&nbsp; <a href="prototypes/settings.html">Settings</a></p>
  </section>

  <section>
    <h2>Architecture Decision Records</h2>
    <ul>
      {adr_items}
    </ul>
  </section>

  <section>
    <h2>Sprints</h2>
    <table>
      <thead><tr><th>Sprint</th><th>Plan</th><th>SDD</th></tr></thead>
      <tbody>
        {chr(10).join(rows) if rows else '<tr><td colspan="3" class="muted">No sprint docs found.</td></tr>'}
      </tbody>
    </table>
  </section>

  {legacy_section}
</main>
</body>
</html>
"""


# ----------------------------- main ------------------------------------


def main() -> int:
    copy_sources()
    (PUBLIC / "index.html").write_text(render_index(), encoding="utf-8")

    # Report what we shipped so CI logs are readable.
    files = sorted(p.relative_to(PUBLIC).as_posix() for p in PUBLIC.rglob("*") if p.is_file())
    print(f"Wrote {len(files)} files under public/:")
    for f in files:
        print(f"  {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
