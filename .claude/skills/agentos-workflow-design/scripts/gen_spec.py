#!/usr/bin/env python3
"""Spec generator of agentos-workflow-design (spec agentos-process-design-skill R-5, OQ-2).

Two modes, one template fill (docs/specs/_template.html, 9 sections of rule G1):

* NEW process: ``--brief brief.json --readiness r.json [--similar s.json] [--lint l.json
  --lint-base b.json]`` → ``docs/specs/<brief.slug>.html``: brief, reference workflows,
  step flow, gaps by owner, lint findings the shipped pack does not have, tasks to order
  and build.
* Existing workflow that runs on mocks (the wf-complete skill): ``--readiness r.json`` →
  spec + G2 handoff, or ``--existing-spec`` → a gap MD only.

A spec that exists is never overwritten (R-8). Stdlib only; writes only its outputs.
Exit 0 ok · 4 bad input / refusal.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _stdio  # noqa: E402,F401  (UTF-8 output on Windows)
import _spec_brief  # noqa: E402
import _spec_questions  # noqa: E402
from _repo import BriefError, Repo, complete_brief, validate_brief  # noqa: E402
from _spec_common import (  # noqa: E402
    CLS,
    LAYERS,
    OWNERS,
    SECTIONS,
    SLUG_RE,
    E,
    die,
    gate_cell,
    gate_cmd,
    layer_status,
    open_gaps,
    owner_rows,
    sec,
    task_text,
)


def build_sections(rep: dict, slug: str, day: str) -> dict[str, str]:
    wf, gaps = rep["workflow"], open_gaps(rep)
    s = rep["summary"]["by_status"]
    ex = rep["summary"]["exit"]
    unknown = [g for g in gaps if g["status"] == "unknown"]
    bad_layers = [ly for ly in LAYERS if layer_status(rep, ly) != "ok"]
    src = "".join(
        f"<tr><td><code>{E(str(k))}</code></td><td>{E(json.dumps(v, ensure_ascii=False))}</td></tr>"
        for k, v in rep.get("sources", {}).items()
    )
    out = {}
    out["Changelog"] = sec(
        f"<table><tr><th>Date</th><th>Change</th></tr><tr><td>{day}</td><td>Sinh tự động từ "
        f"<code>wf_readiness</code> (exit {ex}; missing {s.get('missing', 0)} · unknown "
        f'{s.get("unknown", 0)} · ok {s.get("ok", 0)}). <span class="gate">CHỜ approve spec '
        f"{E(slug)}</span></td></tr></table>"
    )
    out["Context"] = sec(
        f"<p>Workflow <code>{E(wf)}</code> (pack <code>{E(rep.get('pack', ''))}</code> "
        f"{E(str(rep.get('pack_version', '')))}) chưa chạy được E2E thật trên CI: "
        f"<code>scripts/wf_readiness.py</code> lúc {E(rep.get('generated_at', ''))} báo "
        f"{len(gaps)} gap mở (sau khi gộp theo lớp + subject). Spec này biến mỗi gap thành một "
        "task "
        "có owner + lệnh exit gate; gap <code>unknown</code> thành Open Question.</p>\n"
        f"<h3>Tổng hợp theo owner</h3>{owner_rows(rep)}\n"
        "<h3>Nguồn bằng chứng (<code>sources</code>)</h3><table><tr><th>Key</th><th>Giá trị"
        "</th></tr>"
        f"{src}</table>"
    )
    req = "".join(
        f"<tr><td>R-{i}</td><td>Lớp <code>{ly}</code> không còn gap missing/unknown.</td><td><code>"
        f"{E(gate_cmd(wf))}</code>: <code>summary.by_layer.{ly}</code> missing = 0 và unknown = 0."
        f'</td><td><span class="pill {"p1" if layer_status(rep, ly) == "missing" else "p2"}">'
        f"{'Must' if layer_status(rep, ly) == 'missing' else 'Should'}</span></td></tr>"
        for i, ly in enumerate(bad_layers, 1)
    )
    out["Requirements"] = sec(
        "<table><tr><th>ID</th><th>Requirement</th><th>Acceptance criteria</th><th>Priority</th>"
        "</tr>" + (req or '<tr><td colspan="4">Không còn lớp nào mở.</td></tr>') + "</table>"
    )
    nodes = '\n<span class="farrow">→</span>\n'.join(
        f'<div class="fnode {CLS[layer_status(rep, ly)]}"><span class="t">{ly}</span>'
        f'<span class="d">{layer_status(rep, ly)}</span></div>'
        for ly in LAYERS
    )
    rows = "".join(
        f"<tr><td>{E(g['status'])}</td><td>{E(g['layer'])}</td>"
        f"<td>{E(OWNERS.get(g['owner'], g['owner']))}"
        f"</td><td>{E(g['step'] or '—')}</td><td><code>{E(g['subject'])}</code></td>"
        f"<td>{E(g['evidence'])}</td><td>{E(g['fix_hint'])}</td></tr>"
        for g in rep["gaps"]
    )
    out["Design"] = sec(
        '<h3>8 lớp sẵn sàng (màu theo status)</h3>\n<div class="diagram"><div class="flow">\n'
        f'{nodes}\n</div><div class="legend"><span class="l-ok">ok</span>'
        '<span class="l-accent">unknown</span><span class="l-err">missing</span></div></div>\n'
        "<h3>Bảng gap đầy đủ</h3><table><tr><th>Status</th><th>Layer</th><th>Owner</th><th>Step"
        "</th>"
        f"<th>Subject</th><th>Evidence</th><th>Fix hint</th></tr>{rows}</table>\n"
        "<h3>Autonomous Decisions</h3><ul><li><!-- AD-n: điền khi implement --></li></ul>\n"
        "<h3>Technology verification (Context7)</h3><table><tr><th>Library</th><th>Version used"
        "</th>"
        '<th>Latest</th><th>Status</th></tr><tr><td colspan="4" class="muted">Điền khi một task '
        "chọn thư viện/công nghệ (G3).</td></tr></table>"
    )
    trs = "".join(
        f"<tr><td>T-{i}</td><td>{task_text(g)}</td><td>{E(OWNERS.get(g['owner'], g['owner']))}</td>"
        f"<td>—</td><td>⬜</td><td>{gate_cell(wf, g)}</td></tr>"
        for i, g in enumerate(gaps, 1)
    )
    n = len(gaps) + 1
    trs += (
        f"<tr><td>T-{n}</td><td>Chạy lại <code>wf_readiness</code> ⇒ exit 0</td><td>AgentOS (code)"
        f"</td><td>T-1..T-{n - 1}</td><td>⬜</td><td><code>{E(gate_cmd(wf))}</code> — exit 0</td>"
        "</tr>"
    )
    out["Tasks"] = sec(
        "<table><tr><th>ID</th><th>Task</th><th>Owner</th><th>Depends</th><th>Status</th>"
        f"<th>Exit gate (lệnh)</th></tr>{trs}</table>\n"
        '<p class="muted">Status: ⬜ Pending · 🔄 In-progress · ✅ Done · ❌ Blocked</p>'
    )
    out["Verification"] = sec(
        f"<ul><li><code>{E(gate_cmd(wf))}</code> ⇒ exit 0 (mọi lớp ok).</li>"
        "<li><code>bash scripts/e2e-local.sh --target eks --quick</code> — lane chứa "
        f"<code>{E(wf)}</code> "
        "xanh qua ingress thật (G1.7).</li></ul>"
    )
    oqs = "".join(
        f"<tr><td>OQ-{i}</td><td>Nguồn nào xác nhận <code>{E(g['layer'])}/{E(g['subject'])}"
        "</code>? "
        f'<span class="muted">({E(g["evidence"])})</span></td><td>—</td><td>—</td></tr>'
        for i, g in enumerate(unknown, 1)
    )
    out["Open Questions"] = sec(
        "<table><tr><th>ID</th><th>Question</th><th>Decision</th><th>Date</th></tr>"
        + (oqs or '<tr><td colspan="4">Không có gap unknown.</td></tr>')
        + "</table>"
    )
    out["References"] = sec(
        "<ul><li>Spec <code>docs/specs/wf-readiness.html</code></li><li><code>docs/integrations/"
        "README.md</code> §How far is one workflow from a real E2E on CI?</li>"
        "<li>Rules <code>.kiro/steering/rules.md</code> G1, G2, G13</li></ul>"
    )
    out["Reviewer Log"] = sec(f"<h3>Pass 1 — {day}</h3><p>Chưa review (spec chờ approve).</p>")
    return out


def fill_template(tpl: str, title: str, slug: str, day: str, sections: dict[str, str]) -> str:
    title = E(title)
    tpl = tpl.replace("<title><!-- TITLE --></title>", f"<title>{title}</title>")
    tpl = tpl.replace("<h1><!-- Spec title --></h1>", f"<h1>{title}</h1>")
    tpl, n = re.subn(
        r'<div class="sub">.*?</div>',
        f'<div class="sub">Spec slug <code>{E(slug)}</code>'
        f" · Owner <code>B</code> · Born {day}</div>",
        tpl,
        count=1,
        flags=re.DOTALL,
    )
    for name, body in sections.items():
        pat = re.compile(
            rf"(<h2>{re.escape(name)}</h2>\s*)<section class=\"card\">.*?</section>", re.DOTALL
        )
        tpl, k = pat.subn(lambda m, b=body: m.group(1) + b, tpl, count=1)
        n += k
    if n != len(SECTIONS) + 1 or re.findall(r"<h2>([^<]*)</h2>", tpl) != SECTIONS:
        die("docs/specs/_template.html shape changed (9 <h2> + .sub expected)")
    return tpl


from _spec_handoff import existing_md, handoff_md  # noqa: E402


def specs_naming(spec_dir: Path, wf_id: str) -> list[str]:
    """Specs (other than the template) naming ``wf_id`` as a whole word, most mentions first."""
    word = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(wf_id)}(?![A-Za-z0-9_])")
    hits = []
    for p in spec_dir.glob("*.html"):
        if p.name != "_template.html" and (n := len(word.findall(p.read_text(encoding="utf-8")))):
            hits.append((-n, f"docs/specs/{p.name}"))
    return [name for _, name in sorted(hits)]


def _draft_workflow(pack: dict, wf_id: str) -> dict:
    wf = next((w for w in pack.get("workflows") or [] if w.get("id") == wf_id), None)
    if wf is None:
        die(f"--draft has no workflow {wf_id!r}")
    return wf


def _catalog_doc(doc):
    """The saved answer of ``GET /skill-catalog``; an error view (``agentos_api.py`` exits
    non-zero and prints ``http_status``) is refused, never read as an empty catalog."""
    if doc is None:
        return None
    if not isinstance(doc, dict) or not {"tenant_id", "categories", "systems"} <= set(doc):
        die(
            "--catalog is not a GET /skill-catalog answer (save it only when agentos_api.py "
            "exits 0)"
        )
    return doc


def _json(path: str | None, what: str):
    if not path:
        return None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        die(f"{what} unreadable: {exc}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--readiness", required=True, help="JSON from wf_readiness.py --json")
    ap.add_argument("--repo", required=True, help="AgentOS repo root")
    ap.add_argument("--brief", help="brief.json of a NEW process (brief mode)")
    ap.add_argument("--similar", help="JSON from similar.py workflows (brief mode)")
    ap.add_argument("--lint", help="pack_lint --json of the draft pack (brief mode)")
    ap.add_argument("--lint-base", help="pack_lint --json of the shipped pack (brief mode)")
    ap.add_argument(
        "--readiness-base",
        help="wf_readiness --json of the workflow as shipped (brief mode, redesign): its gaps "
        "are shown as already there and not ordered again",
    )
    ap.add_argument("--draft", help="path of the draft pack, for the readiness gate (brief mode)")
    ap.add_argument("--catalog", help="saved answer of agentos-api GET /skill-catalog (brief mode)")
    ap.add_argument(
        "--round",
        type=int,
        default=1,
        help="clarification round of this spec (brief mode); 1 = first",
    )
    ap.add_argument("--slug")
    ap.add_argument(
        "--existing-spec", help="spec already approved for this WF ⇒ write only --out-md"
    )
    ap.add_argument("--out-spec")
    ap.add_argument("--out-handoff")
    ap.add_argument("--out-md")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()
    rep = _json(a.readiness, "readiness JSON")
    try:
        rep["gaps"], rep["summary"]["by_owner"], rep["workflow"]
    except (KeyError, TypeError) as exc:
        die(f"readiness JSON unreadable: {exc}")
    day = str(rep.get("generated_at", ""))[:10] or "unknown-date"

    def at(p: str | None, default: str) -> Path:
        q = Path(p or default)
        return q if q.is_absolute() else repo / q

    tpl_path = repo / "docs/specs/_template.html"
    if a.brief:
        try:
            repo_data = Repo.load(repo)
            brief = validate_brief(complete_brief(repo_data, _json(a.brief, "brief")))
        except BriefError as exc:
            die(f"brief invalid: {exc.problems}")
        if brief.get("wf_id") != rep["workflow"]:
            die(f"readiness is for {rep['workflow']!r}, brief for {brief.get('wf_id')!r}")
        slug = brief.get("slug", "")
        if not SLUG_RE.match(slug):
            die(f"slug {slug!r} is not ASCII lowercase kebab-case")
        out_spec = at(a.out_spec, f"docs/specs/{slug}.html")
        if out_spec.exists():
            die(
                f"{out_spec} exists — never overwrite a spec (R-8: rerun readiness, paste the "
                "delta)"
            )
        # specs that already talk about this workflow: a note (and stderr), never a block —
        # naming it is no proof that a spec owns it (ROOT: a gate blocks only when certain)
        related = specs_naming(repo / "docs/specs", brief["wf_id"])
        if related:
            print(
                f"gen_spec: {brief['wf_id']} is named in {len(related)} spec(s), most first: "
                f"{related[:5]} — ask whether to extend one of them (--existing-spec)",
                file=sys.stderr,
            )
        delta = _spec_brief.lint_delta(
            _json(a.lint, "lint JSON"), _json(a.lint_base, "lint base JSON")
        )
        base_rep = _json(a.readiness_base, "readiness base JSON")
        if base_rep is not None and base_rep.get("workflow") != rep["workflow"]:
            die("--readiness-base is for another workflow")
        sections = _spec_brief.build_sections(
            brief,
            _json(a.similar, "similar JSON") or [],
            rep,
            delta,
            day,
            base_rep,
            a.draft,
            related,
            _draft_workflow(_json(a.draft, "draft pack"), brief["wf_id"]) if a.draft else None,
            repo_data,
            catalog=_catalog_doc(_json(a.catalog, "catalog JSON")),
            round_no=a.round,
        )
        css, after = sections.pop("__css__"), sections.pop("__after__")
        status = sections.pop("__status__")
        page = fill_template(
            tpl_path.read_text(encoding="utf-8"),
            _spec_brief.brief_title(brief),
            slug,
            day,
            sections,
        )
        page = page.replace("</style>", css + "</style>", 1)
        tail = "\n</div>\n</body>"
        if tail not in page:
            die("docs/specs/_template.html shape changed (no closing wrap before </body>)")
        page = page.replace(tail, after + tail, 1)
        out_spec.write_text(page, encoding="utf-8")
        questions = _spec_questions.page_questions(page)
        print(
            json.dumps(
                {
                    "spec": str(out_spec),
                    "round": a.round,
                    "open_questions": len(questions),
                    "phase": "clarify" if questions else "ready_for_approval",
                    "status": status,
                },
                ensure_ascii=False,
            )
        )
        return
    wf_kebab = rep["workflow"].replace("_", "-").lower()
    slug = a.slug or f"{wf_kebab}-complete"
    if not SLUG_RE.match(slug):
        die(f"slug {slug!r} is not ASCII lowercase kebab-case")
    if a.existing_spec:
        spec = at(a.existing_spec, "")
        if not spec.is_file():
            die(f"--existing-spec not found: {spec}")
        out = at(a.out_md, f"docs/_handoff/{wf_kebab}-readiness-{day}.md")
        out.write_text(existing_md(rep, spec, a.existing_spec, day), encoding="utf-8")
        print(out)
        return
    out_spec = at(a.out_spec, f"docs/specs/{slug}.html")
    if out_spec.exists():
        die(f"{out_spec} exists — never overwrite a spec; use --existing-spec")
    title = f"{rep['workflow']} — hoàn thiện để chạy E2E thật trên CI"
    out_spec.write_text(
        fill_template(
            tpl_path.read_text(encoding="utf-8"), title, slug, day, build_sections(rep, slug, day)
        ),
        encoding="utf-8",
    )
    out_ho = at(a.out_handoff, f"docs/_handoff/{slug}.md")
    out_ho.write_text(handoff_md(rep, slug, repo), encoding="utf-8")
    print(out_spec, out_ho, sep="\n")


if __name__ == "__main__":
    main()
