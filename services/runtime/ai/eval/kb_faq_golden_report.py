"""Report for the FAQ-generation golden (kb-faq-admin-restore R-1, T-2).

    python -m services.runtime.ai.eval.kb_faq_golden_report --run <run_dir>
    python -m services.runtime.ai.eval.kb_faq_golden_report --compare <runA> <runB> [--out f]

Renders ``scores.json`` (from ``kb_faq_golden_score``) as one self-contained HTML page:
gate table, per-document table, the report-only floors against v2-Sonnet and — for the
approver (A) — up to five run FAQ per document beside the v2 reference, read from the
run's ``results.jsonl`` and the LOCAL data dir (HR text: the page lands in the run dir,
which is gitignored, never in the repo).

``--compare`` puts two runs side by side with the delta coloured by direction (a rise
in a ``_max`` metric is worse) plus the v2-Sonnet baseline column, so a variant is read
against both the previous run and v2 (spec R-1 "--compare … với lần trước và với v2").
"""
from __future__ import annotations

import argparse
import html
import sys
from pathlib import Path
from typing import Any, Mapping

from . import kb_faq_golden_data as gd

#: Direction of each headline metric (True = higher is better).
METRICS: tuple[tuple[str, bool], ...] = (
    ("v2_coverage", True), ("v2_gemma_coverage", True), ("heading_only_rate", False),
    ("self_contained_rate", True), ("intra_doc_duplicate_rate", False),
    ("grounded_rate", True), ("max_tokens_hits", False), ("negative_rejected", True),
    ("section_coverage", True), ("faq_per_section", True),
    ("heldout_aspect_coverage", True))

_CSS = """
:root{--bg:#fff;--ink:#1d1d1f;--muted:#6e6e73;--line:#d2d2d7;--ok:#1b7f3b;--bad:#c4302b;
--warn:#a05a00;--card:#f5f5f7}
@media (prefers-color-scheme:dark){:root{--bg:#1c1c1e;--ink:#f5f5f7;--muted:#a1a1a6;
--line:#3a3a3c;--ok:#4cd964;--bad:#ff6961;--warn:#ffb340;--card:#2c2c2e}}
body{background:var(--bg);color:var(--ink);font:14px/1.5 -apple-system,system-ui,sans-serif;
margin:24px;max-width:1200px}table{border-collapse:collapse;width:100%;margin:12px 0}
th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600}.PASS,.up{color:var(--ok)}.FAIL,.down{color:var(--bad)}
.NOT_CHECKABLE{color:var(--warn)}.card{background:var(--card);border-radius:10px;padding:12px;
margin:12px 0}small{color:var(--muted)}"""


def _e(value: Any, limit: int = 600) -> str:
    return html.escape(str(value if value is not None else "—"))[:limit]


def _page(title: str, body: str) -> str:
    return (f"<!doctype html><html lang='vi'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{_e(title)}</title><style>{_CSS}</style></head><body>"
            f"<h1>{_e(title)}</h1>{body}</body></html>\n")


def _table(head: list[str], rows: list[list[str]]) -> str:
    th = "".join(f"<th>{_e(h)}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def _samples(run_dir: Path, data_dir: Path, manifest: Mapping[str, Any],
             per_doc: int = 5) -> str:
    """Five run FAQ beside five v2 reference FAQ per document (local text only)."""
    results = {r.get("key"): r for r in gd.read_jsonl(run_dir / "results.jsonl")}
    blocks = []
    for doc in gd.documents(manifest, role=gd.ROLE_POSITIVE):
        record = results.get(doc["key"])
        ref_key = doc.get("sonnet_reference_from") or doc["key"]
        ref_path = data_dir / gd.rel_references(ref_key)
        if record is None or not ref_path.is_file():
            continue
        refs = gd.read_json(ref_path)
        reference = refs.get(gd.REF_SONNET) or refs.get(gd.REF_GEMMA) or []
        run_faqs = record.get("faqs") or []
        rows = [[_e(f"{f.get('question')} → {f.get('answer')}", 300) if f else "",
                 _e(f"{r.get('question')} → {r.get('answer')}", 300) if r else ""]
                for f, r in zip(run_faqs[:per_doc] + [None] * per_doc,
                                reference[:per_doc] + [None] * per_doc)][:per_doc]
        blocks.append(f"<h3>{_e(doc['key'])}</h3>"
                      + _table(["run", f"v2 ({ref_key})"], rows))
    return "<h2>Mẫu đặt cạnh nhau</h2>" + "".join(blocks)


def render(scores: Mapping[str, Any], *, title: str, samples: str = "") -> str:
    gates = _table(["metric", "limit", "observed", "status"],
                   [[_e(g["metric"]), _e(g["limit"]), _e(g["observed"]),
                     f"<span class='{g['status']}'>{_e(g['status'])}</span>"]
                    for g in scores.get("gates") or []])
    floors = _table(["metric (report-only)", "run", "v2-Sonnet", "floor", "status"],
                    [[_e(f["metric"]), _e(f["observed"]), _e(f["v2_sonnet"]), _e(f["floor"]),
                      f"<span class='{f['status']}'>{_e(f['status'])}</span>"]
                     for f in scores.get("floors_vs_sonnet") or []])
    docs = _table(["doc", "job", "served", "heading", "not self-contained", "near-dup",
                   "grounded", "v2 covered", "aspects covered"],
                  [[_e(d["key"]), _e(d.get("job_status")), _e(d["served"]),
                    _e(d["heading_only"]), _e(d["not_self_contained"]), _e(d.get("near_dup")),
                    _e(d["grounded"]), _e(f"{d.get('sonnet_covered')}/{d.get('sonnet_refs')}"),
                    _e(f"{d.get('aspects_covered')}/{d.get('aspects')}")]
                   for d in scores.get("documents") or []])
    head = (f"<div class='card'>Verdict <b class='{_e(scores.get('verdict'))}'>"
            f"{_e(scores.get('verdict'))}</b> · embedding <code>"
            f"{_e(scores.get('embedding_model'))}</code> · τ {_e(scores.get('near_dup_tau'))}"
            f" · missing {_e(', '.join(scores.get('missing_documents') or []) or '0')}</div>")
    return _page(title, head + "<h2>Cổng</h2>" + gates + "<h2>Sàn so v2-Sonnet</h2>"
                 + floors + "<h2>Theo văn bản</h2>" + docs + samples)


def _delta(a: Any, b: Any, higher_better: bool) -> str:
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return "—"
    diff = round(float(b) - float(a), 4)
    if diff == 0:
        return "0"
    better = diff > 0 if higher_better else diff < 0
    return f"<span class='{'up' if better else 'down'}'>{diff:+}</span>"


def render_compare(a: Mapping[str, Any], b: Mapping[str, Any], *, name_a: str,
                   name_b: str) -> str:
    oa, ob = a.get("overall") or {}, b.get("overall") or {}
    sonnet = b.get("v2_sonnet") or {}
    rows = [[_e(m), _e(oa.get(m)), _e(ob.get(m)), _delta(oa.get(m), ob.get(m), up),
             _e(sonnet.get(m)), _delta(sonnet.get(m), ob.get(m), up)]
            for m, up in METRICS]
    variants = _table(["setting", name_a, name_b],
                      [[_e(k), _e((a.get("variant") or {}).get(k, {}).get("value")),
                        _e((b.get("variant") or {}).get(k, {}).get("value"))]
                       for k in sorted({*(a.get("variant") or {}), *(b.get("variant") or {})})
                       if k.startswith("kb.faq.")])
    body = (f"<div class='card'>{_e(name_a)}: <b class='{_e(a.get('verdict'))}'>"
            f"{_e(a.get('verdict'))}</b> → {_e(name_b)}: <b class='{_e(b.get('verdict'))}'>"
            f"{_e(b.get('verdict'))}</b></div>"
            + _table(["metric", name_a, name_b, "Δ vs previous", "v2-Sonnet", "Δ vs v2"], rows)
            + "<h2>Biến thể</h2>" + variants)
    return _page(f"FAQ golden: {name_a} → {name_b}", body)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report a KB FAQ-generation golden run")
    parser.add_argument("--run")
    parser.add_argument("--compare", nargs=2, metavar=("RUN_A", "RUN_B"))
    parser.add_argument("--out")
    parser.add_argument("--manifest", default=str(gd.MANIFEST_PATH))
    parser.add_argument("--data-dir", default=str(gd.DEFAULT_DATA_DIR))
    args = parser.parse_args(argv)
    if args.compare:
        dir_a, dir_b = Path(args.compare[0]), Path(args.compare[1])
        scores = [dir_a / "scores.json", dir_b / "scores.json"]
        if not all(p.is_file() for p in scores):
            print("ERROR: both runs need scores.json (run kb_faq_golden_score)",
                  file=sys.stderr)
            return 2
        out = Path(args.out) if args.out else dir_b / "compare.html"
        out.write_text(render_compare(gd.read_json(scores[0]), gd.read_json(scores[1]),
                                      name_a=dir_a.name, name_b=dir_b.name), encoding="utf-8")
        print(out)
        return 0
    if not args.run:
        print("ERROR: pass --run <dir> or --compare <a> <b>", file=sys.stderr)
        return 2
    run_dir = Path(args.run)
    if not (run_dir / "scores.json").is_file():
        print(f"ERROR: no scores.json in {run_dir}", file=sys.stderr)
        return 2
    samples = _samples(run_dir, Path(args.data_dir), gd.load_manifest(Path(args.manifest)))
    out = Path(args.out) if args.out else run_dir / "report.html"
    out.write_text(render(gd.read_json(run_dir / "scores.json"),
                          title=f"FAQ golden — {run_dir.name}", samples=samples),
                   encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
