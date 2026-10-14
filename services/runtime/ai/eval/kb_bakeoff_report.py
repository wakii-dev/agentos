"""Self-contained HTML report for an evidence-gate bake-off (spec T-12).

    python -m services.runtime.ai.eval.kb_bakeoff --out tmp/bakeoff
    # → tmp/bakeoff/bakeoff.html

One file, no external dependency, no build step: the report is opened straight
from the output directory (often over ``file://``), so a CDN stylesheet or a
diagram library would simply not render. Charts are therefore **inline SVG**
bars and every colour is a CSS variable with a ``prefers-color-scheme`` dark
override, per ``.kiro/steering/rules.md`` §1 — the same contract
:mod:`.kb_golden_report` follows.

Three views, in the order the decision is actually made (ADR-0049 §4):

1. **Comparison table** — accuracy, refuse precision/recall, ECE, p50/p95,
   audited cost per candidate, with the skipped ones stated as skipped rather
   than shown as zeros.
2. **Reliability diagram** per candidate — observed frequency vs mean predicted
   score per bin. This is what makes a miscalibrated candidate visible: perfect
   calibration is the diagonal, and the drawn grey diagonal is the reference.
3. **Disagreements** — items where candidates split, which is where a reviewer
   looks to understand *why* one wins.
"""
from __future__ import annotations

import html
import json
from typing import Any, Sequence

_CSS = """
:root{--bg:#f5f5f7;--card:#fff;--ink:#1d1d1f;--mute:#6e6e73;--line:#d2d2d7;
--accent:#0071e3;--good:#1d8a46;--warn:#b25000;--bad:#c81e1e;--chip:#f0f0f3;
--grid:#e3e3e8;}
@media(prefers-color-scheme:dark){:root{--bg:#000;--card:#1c1c1e;--ink:#f5f5f7;
--mute:#98989d;--line:#38383a;--accent:#0a84ff;--good:#30d158;--warn:#ff9f0a;
--bad:#ff453a;--chip:#2c2c2e;--grid:#2c2c2e;}}
*{box-sizing:border-box}
body{margin:0;padding:48px 24px 96px;background:var(--bg);color:var(--ink);
font:16px/1.55 -apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",system-ui,sans-serif;
-webkit-font-smoothing:antialiased}
.wrap{max-width:1120px;margin:0 auto}
h1{font-size:34px;letter-spacing:-.02em;margin:0 0 6px;font-weight:650}
h2{font-size:22px;letter-spacing:-.01em;margin:56px 0 16px;font-weight:620}
h3{font-size:16px;margin:28px 0 10px;font-weight:600}
.sub{color:var(--mute);margin:0 0 8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:18px;
padding:22px 24px;margin:18px 0}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:14px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px 18px}
.kpi .v{font-size:27px;font-weight:650;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.kpi .k{color:var(--mute);font-size:13px;margin-top:3px}
.kpi.ok .v{color:var(--good)}.kpi.warn .v{color:var(--warn)}.kpi.bad .v{color:var(--bad)}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--mute);font-weight:600;font-size:12.5px;text-transform:uppercase;
letter-spacing:.04em}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.chip{display:inline-block;background:var(--chip);border-radius:999px;
padding:2px 10px;font-size:12.5px;color:var(--mute)}
.skip{color:var(--warn)}
.note{color:var(--mute);font-size:13.5px}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:18px}
svg{display:block;max-width:100%;height:auto}
.legend{display:flex;gap:16px;flex-wrap:wrap;color:var(--mute);font-size:13px;
margin-top:10px}
.legend i{display:inline-block;width:12px;height:12px;border-radius:3px;
margin-right:6px;vertical-align:-1px}
"""

#: Columns of the comparison table: (key, label, format, higher-is-better?)
COLUMNS: tuple[tuple[str, str, str, bool | None], ...] = (
    ("accuracy", "Accuracy", "pct", True),
    ("refuse_precision", "Refuse P", "pct", True),
    ("refuse_recall", "Refuse R", "pct", True),
    ("ece", "ECE", "num", False),
    ("latency_p50", "p50 (s)", "num", False),
    ("latency_p95", "p95 (s)", "num", False),
    ("judged", "Judged", "int", None),
    ("skipped", "Skipped", "int", None),
    ("errors", "Errors", "int", None),
)


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def _fmt(value: Any, kind: str) -> str:
    if value is None:
        return "—"
    if kind == "pct":
        return f"{float(value) * 100:.1f}%"
    if kind == "int":
        return f"{int(value)}"
    return f"{float(value):.4f}".rstrip("0").rstrip(".")


def _tone(key: str, value: Any) -> str:
    """Green/amber/red by direction — never decorative."""
    if value is None:
        return ""
    number = float(value)
    if key == "accuracy":
        return "ok" if number >= 0.9 else ("warn" if number >= 0.75 else "bad")
    if key == "ece":
        return "ok" if number <= 0.05 else ("warn" if number <= 0.15 else "bad")
    if key.startswith("latency"):
        return "ok" if number <= 0.5 else ("warn" if number <= 2.0 else "bad")
    return ""


def _reliability_svg(bins: Sequence[dict[str, Any]], width: int = 340,
                     height: int = 200) -> str:
    """Observed frequency per bin as bars, with the perfect-calibration diagonal.

    A bar at the diagonal means "when this candidate said 0.7, it was right 70%
    of the time". Empty bins are drawn as a tick on the baseline so the reader
    can see WHERE the candidate never scored — a classifier that only emits
    0.0/1.0 shows two bars and eight gaps.
    """
    pad_l, pad_b, pad_t = 34, 24, 10
    plot_w = width - pad_l - 10
    plot_h = height - pad_b - pad_t
    count = max(1, len(bins))
    slot = plot_w / count
    parts: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Reliability diagram">'
    ]
    # grid + axes
    for step in range(5):
        y = pad_t + plot_h - (step / 4) * plot_h
        parts.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}" '
            f'stroke="var(--grid)" stroke-width="1"/>'
            f'<text x="{pad_l - 6}" y="{y + 3:.1f}" font-size="9" '
            f'fill="var(--mute)" text-anchor="end">{step * 25}%</text>')
    parts.append(
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l + plot_w}" '
        f'y2="{pad_t}" stroke="var(--mute)" stroke-width="1" '
        f'stroke-dasharray="3 3"/>')
    for index, bucket in enumerate(bins):
        x = pad_l + index * slot
        observed = bucket.get("observed")
        if observed is None:
            parts.append(
                f'<line x1="{x + slot / 2:.1f}" y1="{pad_t + plot_h}" '
                f'x2="{x + slot / 2:.1f}" y2="{pad_t + plot_h - 3}" '
                f'stroke="var(--mute)" stroke-width="1"/>')
            continue
        bar_h = float(observed) * plot_h
        parts.append(
            f'<rect x="{x + slot * 0.18:.1f}" y="{pad_t + plot_h - bar_h:.1f}" '
            f'width="{slot * 0.64:.1f}" height="{bar_h:.1f}" rx="2" '
            f'fill="var(--accent)" opacity="0.85"><title>'
            f'{bucket["lo"]}–{bucket["hi"]}: n={bucket["count"]}, '
            f'observed={observed}</title></rect>')
    parts.append(
        f'<text x="{pad_l}" y="{height - 6}" font-size="9" fill="var(--mute)">0.0'
        f'</text><text x="{pad_l + plot_w}" y="{height - 6}" font-size="9" '
        f'fill="var(--mute)" text-anchor="end">1.0</text>'
        f'<text x="{pad_l + plot_w / 2}" y="{height - 6}" font-size="9" '
        f'fill="var(--mute)" text-anchor="middle">predicted P(sufficient)</text>')
    parts.append("</svg>")
    return "".join(parts)


def _comparison_table(report: dict[str, Any]) -> str:
    head = "".join(f'<th class="n">{_esc(label)}</th>'
                   for _key, label, _kind, _hb in COLUMNS)
    rows: list[str] = []
    costs = report.get("costs") or {}
    for summary in report.get("candidates") or ():
        name = summary.get("candidate")
        if summary.get("unavailable"):
            rows.append(
                f'<tr><td><b>{_esc(name)}</b><div class="note">'
                f'{_esc(summary.get("note"))}</div></td>'
                f'<td class="skip" colspan="{len(COLUMNS) + 1}">SKIPPED — '
                f'{_esc(summary["unavailable"])}</td></tr>')
            continue
        cells = []
        for key, _label, kind, _hb in COLUMNS:
            value = summary.get(key)
            cells.append(f'<td class="n {_tone(key, value)}">'
                         f'{_fmt(value, kind)}</td>')
        cost = costs.get(name) or {}
        cost_cell = ("—" if not cost else
                     f'${cost.get("cost_usd", 0.0):.6f}'
                     f'<div class="note">{cost.get("calls", 0)} calls</div>')
        rows.append(
            f'<tr><td><b>{_esc(name)}</b><div class="note">'
            f'{_esc(summary.get("note"))} · τ={_fmt(summary.get("threshold"), "num")}'
            f'</div></td>{"".join(cells)}<td class="n">{cost_cell}</td></tr>')
    return (f'<table><thead><tr><th>Candidate</th>{head}'
            f'<th class="n">Cost (audited)</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def _disagreements(report: dict[str, Any], limit: int = 40) -> str:
    """Items where the candidates do not agree — where a reviewer should look."""
    judged = [s for s in (report.get("candidates") or ())
              if not s.get("unavailable")]
    if len(judged) < 2:
        return '<p class="note">Fewer than two candidates ran — nothing to diff.</p>'
    by_item: dict[str, dict[str, Any]] = {}
    for summary in judged:
        for row in summary.get("rows") or ():
            entry = by_item.setdefault(
                row["id"], {"gold": row["gold"], "preds": {}, "scores": {}})
            entry["preds"][summary["candidate"]] = row["predicted"]
            entry["scores"][summary["candidate"]] = row["score"]
    names = [s["candidate"] for s in judged]
    rows: list[str] = []
    for item_id, entry in by_item.items():
        values = [entry["preds"].get(n) for n in names]
        if len(set(values)) <= 1:
            continue
        cells = "".join(
            f'<td class="n">{_fmt(entry["scores"].get(n), "num")}'
            f'<div class="note">{"sufficient" if entry["preds"].get(n) else "refuse"}'
            f'</div></td>' for n in names)
        rows.append(
            f'<tr><td><code>{_esc(item_id)}</code></td>'
            f'<td><span class="chip">'
            f'{"sufficient" if entry["gold"] else "refuse"}</span></td>{cells}</tr>')
        if len(rows) >= limit:
            break
    if not rows:
        return '<p class="note">Every candidate agreed on every item.</p>'
    head = "".join(f'<th class="n">{_esc(n)}</th>' for n in names)
    return (f'<table><thead><tr><th>Item</th><th>Gold</th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def render(report: dict[str, Any]) -> str:
    """The whole report as one self-contained HTML document."""
    ran = [s for s in (report.get("candidates") or ()) if not s.get("unavailable")]
    best = max(ran, key=lambda s: (s.get("accuracy") or 0.0), default=None)
    kpis = [
        ("Items", _fmt(report.get("items"), "int"), ""),
        ("Answerable", _fmt(report.get("positives"), "int"), ""),
        ("Unanswerable", _fmt(report.get("negatives"), "int"), ""),
        ("Candidates run", _fmt(len(ran), "int"),
         "" if ran else "bad"),
        ("Best accuracy",
         _fmt(best.get("accuracy") if best else None, "pct"),
         _tone("accuracy", best.get("accuracy") if best else None)),
    ]
    kpi_html = "".join(
        f'<div class="kpi {tone}"><div class="v">{_esc(value)}</div>'
        f'<div class="k">{_esc(label)}</div></div>'
        for label, value, tone in kpis)
    diagrams = "".join(
        f'<div class="card"><h3>{_esc(s["candidate"])}</h3>'
        f'{_reliability_svg(s.get("bins") or [])}'
        f'<div class="legend"><span><i style="background:var(--accent)"></i>'
        f'observed frequency</span><span><i style="background:var(--mute)"></i>'
        f'perfect calibration (diagonal)</span></div>'
        f'<p class="note">ECE {_fmt(s.get("ece"), "num")} · '
        f'{_fmt(s.get("judged"), "int")} judged</p></div>'
        for s in ran)
    return f"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Evidence-gate bake-off — KB policy chatbot (T-12)</title>
<style>{_CSS}</style></head><body><div class="wrap">
<h1>Evidence-gate bake-off</h1>
<p class="sub">spec <code>kb-policy-chatbot</code> T-12 · R-15/R-16 · ADR-0049 —
run {_esc(report.get("started"))}</p>
<div class="kpis">{kpi_html}</div>

<h2>So sánh ứng viên</h2>
<div class="card">{_comparison_table(report)}</div>
<p class="note">Refuse P/R tính trên lớp <em>từ chối</em> (câu không trả lời
được) — đúng mục tiêu R-15. ECE thấp hơn là tốt hơn: cổng chặn là một
<em>ngưỡng</em> trên xác suất, nên xác suất lệch chuẩn còn tệ hơn xác suất thấp.
Cost lấy từ <code>ai_invocations</code> trong cửa sổ của lần chạy này.</p>

<h2>Reliability diagram</h2>
<div class="grid2">{diagrams or '<p class="note">No candidate produced a score.</p>'}</div>

<h2>Điểm bất đồng</h2>
<div class="card">{_disagreements(report)}</div>

<h2>Dữ liệu thô</h2>
<div class="card"><p class="note">Bản JSON đầy đủ nằm cạnh file này
(<code>bakeoff.json</code>): {_esc(len(json.dumps(report)))} bytes.</p></div>
</div></body></html>
"""


__all__ = ["COLUMNS", "render"]
