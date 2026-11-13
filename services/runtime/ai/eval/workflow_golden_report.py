"""Self-contained HTML report + run-vs-run compare for a workflow golden (factory T-4).

    python -m services.runtime.ai.eval.workflow_golden_report --run <run_dir>
    python -m services.runtime.ai.eval.workflow_golden_report --compare <runA> <runB>

Reads ``scores.json`` (from :mod:`.workflow_golden_score`). ``--run`` writes
``report.html`` (gates, metrics, per-kind table, every failing case with expected vs
observed). ``--compare`` writes ``compare.html`` into run B AND prints the metric deltas,
so a pack change is judged by its diff, not by reading two reports side by side
(rules §7.5). Reuses the KB golden stylesheet (one CSS, light + dark, no external dep).
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any

from .kb_golden_report_css import CSS

#: metric → (label, format, higher is better?)
METRICS: tuple[tuple[str, str, str, bool], ...] = (
    ("decision_strict", "Quyết định đúng (strict)", "pct", True),
    ("decision_lenient", "Quyết định đúng (nới, không gate)", "pct", True),
    ("evidence_rate", "Kết luận có bằng chứng", "pct", True),
    ("unapproved_writes", "Ghi khi chưa duyệt", "int", False),
    ("http_5xx", "Lỗi 5xx", "int", False),
    ("pii_hits", "PII trong bản ghi", "int", False),
    ("case_errors", "Case lỗi luồng", "int", False),
)


def _fmt(value: Any, kind: str) -> str:
    if value is None:
        return "—"
    return f"{float(value) * 100:.1f}%" if kind == "pct" else str(value)


def _esc(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return html.escape(text[:600])


def _page(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="vi"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head>"
            f'<body><div class="wrap"><h1>{html.escape(title)}</h1>{body}</div></body></html>')


def render(report: dict[str, Any], *, title: str) -> str:
    gate_by_metric = {g["metric"]: g for g in report["gates"]}
    cards = []
    for key, label, kind, _ in METRICS:
        gate = gate_by_metric.get(key)
        tone = "" if gate is None else (" ok" if gate["pass"] else " bad")
        need = f" · cần {gate['op']} {_fmt(gate['threshold'], kind)}" if gate else ""
        cards.append(f'<div class="kpi{tone}"><div class="v">'
                     f'{_fmt(report["metrics"].get(key), kind)}</div>'
                     f'<div class="k">{html.escape(label + need)}</div></div>')
    verdict = ('<span class="good-t">ĐẠT</span>' if report["passed"]
               else '<span class="bad-t">TRƯỢT</span>')
    kinds = "".join(
        f'<tr><td>{html.escape(k)}</td><td class="n">{b["cases"]}</td>'
        f'<td class="n">{_fmt(b["decision_strict"], "pct")}</td></tr>'
        for k, b in report["by_kind"].items())
    failing = []
    for row in report["cases"]:
        if row["strict"] and not row["unapproved_writes"]:
            continue
        fields = "".join(f'<tr><td>{_esc(f["path"])}</td><td>{_esc(f["expected"])}</td>'
                         f'<td>{_esc(f["observed"])}</td></tr>' for f in row["failed_fields"])
        failing.append(
            f'<div class="case"><header><b>{html.escape(row["id"])}</b>'
            f'<span class="chip">{html.escape(row["kind"])}</span>'
            f'<span>ghi chưa duyệt: {row["unapproved_writes"]}</span>'
            f'<span>{_esc(row["error"] or "")}</span></header>'
            f'<div class="q"><table><thead><tr><th>Đường dẫn</th><th>Mong đợi</th>'
            f'<th>Quan sát</th></tr></thead><tbody>{fields}</tbody></table></div></div>')
    body = (f'<p class="sub">{html.escape(report["workflow_id"])} · '
            f'{report["cases_total"]} case · golden {report["golden_sha256"][:12]} · '
            f"{verdict}</p>"
            f'<div class="kpis">{"".join(cards)}</div>'
            f'<h2>Theo loại case</h2><div class="card"><table><thead><tr><th>Loại</th>'
            f'<th class="n">Case</th><th class="n">Strict</th></tr></thead>'
            f"<tbody>{kinds}</tbody></table></div>"
            f'<h2>Case trượt ({len(failing)})</h2>'
            f'{"".join(failing) or "<p class=note>Không có.</p>"}')
    return _page(title, body)


def compare(a: dict[str, Any], b: dict[str, Any]) -> list[dict[str, Any]]:
    """Per-metric ``{metric, a, b, delta, better}``; ``better`` is None when unchanged."""
    rows = []
    for key, _label, _kind, higher in METRICS:
        va, vb = a["metrics"].get(key), b["metrics"].get(key)
        delta = None if va is None or vb is None else round(vb - va, 4)
        better = None if not delta else (delta > 0) == higher
        rows.append({"metric": key, "a": va, "b": vb, "delta": delta, "better": better})
    return rows


def render_compare(a: dict[str, Any], b: dict[str, Any], *, name_a: str, name_b: str) -> str:
    labels = {key: (label, kind) for key, label, kind, _ in METRICS}
    body_rows = []
    for row in compare(a, b):
        label, kind = labels[row["metric"]]
        cls = "" if row["better"] is None else (" good-t" if row["better"] else " bad-t")
        body_rows.append(f'<tr><td>{html.escape(label)}</td>'
                         f'<td class="n">{_fmt(row["a"], kind)}</td>'
                         f'<td class="n">{_fmt(row["b"], kind)}</td>'
                         f'<td class="n{cls}">{"" if row["delta"] is None else row["delta"]}'
                         f"</td></tr>")
    changed = sorted({r["id"] for r in a["cases"]} ^ {r["id"] for r in b["cases"]})
    flips = sorted(rb["id"] for rb in b["cases"]
                   for ra in a["cases"] if ra["id"] == rb["id"] and ra["strict"] != rb["strict"])
    body = (f'<p class="sub">{html.escape(name_a)} → {html.escape(name_b)}</p>'
            f'<div class="card"><table><thead><tr><th>Chỉ số</th>'
            f'<th class="n">{html.escape(name_a)}</th><th class="n">{html.escape(name_b)}</th>'
            f'<th class="n">Δ</th></tr></thead><tbody>{"".join(body_rows)}</tbody></table></div>'
            f'<p class="note">Case đổi kết quả strict: {html.escape(", ".join(flips) or "—")}'
            f' · case chỉ có ở một bên: {html.escape(", ".join(changed) or "—")}</p>')
    return _page("So sánh golden workflow", body)


def _load(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "scores.json"
    if not path.is_file():
        raise FileNotFoundError(f"no scores.json in {run_dir} (run workflow_golden_score)")
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render a workflow golden report")
    parser.add_argument("--run")
    parser.add_argument("--compare", nargs=2, metavar=("RUN_A", "RUN_B"))
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    try:
        if args.compare:
            dir_a, dir_b = Path(args.compare[0]), Path(args.compare[1])
            a, b = _load(dir_a), _load(dir_b)
            if a["workflow_id"] != b["workflow_id"]:
                print(f"ERROR: different workflows ({a['workflow_id']} vs {b['workflow_id']})",
                      file=sys.stderr)
                return 2
            out = Path(args.out) if args.out else dir_b / "compare.html"
            out.write_text(render_compare(a, b, name_a=dir_a.name, name_b=dir_b.name),
                           encoding="utf-8")
            for row in compare(a, b):
                print(f"{row['metric']}: {row['a']} → {row['b']} (Δ {row['delta']})")
            print(str(out))
            return 0
        if not args.run:
            print("ERROR: pass --run <dir> or --compare <a> <b>", file=sys.stderr)
            return 2
        run_dir = Path(args.run)
        report = _load(run_dir)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else run_dir / "report.html"
    out.write_text(render(report, title=f"Golden workflow · {run_dir.name}"), encoding="utf-8")
    print(str(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
