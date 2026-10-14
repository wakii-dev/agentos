"""Self-contained HTML report for a KB load test (R-16, TD-0313).

Reuses the KB golden report's stylesheet + page shell + value formatter
(:func:`kb_golden_report._page` / :func:`~kb_golden_report._fmt`) so both eval
reports share one Apple-clean, dark-aware theme. The charts here are different
(latency / throughput vs concurrency, not 0..1 bars) so they are inline SVG
written locally — every colour is a CSS variable, no external dependency, opened
straight from the run dir over ``file://`` (``.kiro/steering/rules.md`` §1).
"""
from __future__ import annotations

import html
import math
from typing import Any

from .kb_golden_report import _fmt, _page  # reuse the theme shell + value formatter


def _nice_ceiling(value: float) -> float:
    """Round a positive max up to a clean axis top (1 / 2 / 5 × 10ⁿ)."""
    if value <= 0:
        return 1.0
    exponent = math.floor(math.log10(value))
    base = 10 ** exponent
    for mult in (1, 2, 5, 10):
        if value <= mult * base:
            return float(mult * base)
    return float(10 * base)


def _svg_line_chart(x_labels: list[Any], series: list[dict[str, Any]], *,
                    unit: str, width: int = 760, height: int = 320) -> str:
    """Multi-series line chart with a shared y-axis.

    ``series`` = list of ``{"name", "color", "values": [float|None]}``; the i-th
    value maps to ``x_labels[i]`` (concurrency). Missing points are skipped so a
    level with no successful turns does not break the line.
    """
    pad_l, pad_r, pad_t, pad_b = 56, 14, 18, 42
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    present = [v for s in series for v in s["values"] if v is not None]
    ymax = _nice_ceiling(max(present)) if present else 1.0
    count = len(x_labels)

    def px(i: int) -> float:
        return pad_l + (plot_w * i / (count - 1) if count > 1 else plot_w / 2)

    def py(value: float) -> float:
        return pad_t + plot_h * (1 - value / ymax)

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
             f'aria-label="Độ trễ theo số user đồng thời">']
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = pad_t + plot_h * (1 - frac)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" '
                     f'y2="{y:.1f}" stroke="var(--line)" stroke-width="1"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" '
                     f'font-size="11" fill="var(--mute)">'
                     f'{ymax * frac:.1f}{html.escape(unit)}</text>')
    for i, label in enumerate(x_labels):
        parts.append(f'<text x="{px(i):.1f}" y="{height - 16}" text-anchor="middle" '
                     f'font-size="11.5" fill="var(--mute)">'
                     f'{html.escape(str(label))}</text>')
    parts.append(f'<text x="{pad_l + plot_w / 2:.1f}" y="{height - 2}" '
                 f'text-anchor="middle" font-size="11" fill="var(--mute)">'
                 f'Số user đồng thời</text>')
    for s in series:
        points = [(px(i), py(v)) for i, v in enumerate(s["values"]) if v is not None]
        if not points:
            continue
        poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        parts.append(f'<polyline points="{poly}" fill="none" '
                     f'stroke="{s["color"]}" stroke-width="2.5"/>')
        for x, y in points:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" '
                         f'fill="{s["color"]}"/>')
    parts.append("</svg>")
    parts.append(_legend(series))
    return "".join(parts)


def _legend(series: list[dict[str, Any]]) -> str:
    chips = "".join(
        f'<span class="chip"><span style="display:inline-block;width:10px;'
        f'height:10px;border-radius:3px;background:{s["color"]};margin-right:6px">'
        f'</span>{html.escape(s["name"])}</span>'
        for s in series)
    return f'<div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap">{chips}</div>'


def _svg_bar_chart(x_labels: list[Any], values: list[float | None], *, color: str,
                   width: int = 760, height: int = 240) -> str:
    """Vertical bars (one per level) for throughput req/s vs concurrency."""
    pad_l, pad_r, pad_t, pad_b = 56, 14, 18, 42
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    present = [v for v in values if v is not None]
    ymax = _nice_ceiling(max(present)) if present else 1.0
    slot = plot_w / max(1, len(values))
    bar_w = slot * 0.58

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
             f'aria-label="Thông lượng theo số user đồng thời">']
    for frac in (0.0, 0.5, 1.0):
        y = pad_t + plot_h * (1 - frac)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" '
                     f'y2="{y:.1f}" stroke="var(--line)" stroke-width="1"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" '
                     f'font-size="11" fill="var(--mute)">{ymax * frac:.1f}</text>')
    for i, value in enumerate(values):
        cx = pad_l + slot * (i + 0.5)
        if value is not None:
            bar_h = plot_h * (value / ymax)
            parts.append(f'<rect x="{cx - bar_w / 2:.1f}" '
                         f'y="{pad_t + plot_h - bar_h:.1f}" width="{bar_w:.1f}" '
                         f'height="{bar_h:.1f}" rx="3" fill="{color}"/>')
            parts.append(f'<text x="{cx:.1f}" y="{pad_t + plot_h - bar_h - 5:.1f}" '
                         f'text-anchor="middle" font-size="10.5" fill="var(--ink)">'
                         f'{value:.2f}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{height - 16}" text-anchor="middle" '
                     f'font-size="11.5" fill="var(--mute)">'
                     f'{html.escape(str(x_labels[i]))}</text>')
    parts.append(f'<text x="{pad_l + plot_w / 2:.1f}" y="{height - 2}" '
                 f'text-anchor="middle" font-size="11" fill="var(--mute)">'
                 f'Số user đồng thời (req/s)</text>')
    parts.append("</svg>")
    return "".join(parts)


def _meta_card(meta: dict[str, Any]) -> str:
    chips = " ".join(
        f'<span class="chip">{html.escape(label)}: {html.escape(str(value))}</span>'
        for label, value in (
            ("base", meta.get("base_url")),
            ("mức", ",".join(str(x) for x in meta.get("levels", []))),
            ("thời lượng/mức", f'{meta.get("duration_s", "—")}s'),
            ("số câu hỏi", meta.get("question_count")),
            ("TLS verify", meta.get("tls_verify")),
            ("lúc", meta.get("generated_at")))
        if value is not None)
    return f'<div class="card">{chips}</div>'


def _saturation_card(saturation: dict[str, Any]) -> str:
    if saturation.get("saturated"):
        reasons = "; ".join(saturation.get("reasons") or [])
        return (f'<div class="card"><h3 class="bad-t">Điểm bão hoà: '
                f'{html.escape(str(saturation.get("concurrency")))} user đồng thời'
                f'</h3><p class="note">{html.escape(reasons)}</p></div>')
    return ('<div class="card"><h3 class="good-t">Chưa chạm bão hoà</h3>'
            '<p class="note">Không mức nào vượt p95 > 2× mức nền hoặc tỷ lệ lỗi '
            '> 1% trong dải đã chạy.</p></div>')


#: (key in level stat, column label, _fmt kind)
_COLS: tuple[tuple[str, str, str], ...] = (
    ("concurrency", "User", "num"),
    ("turns", "Lượt", "num"),
    ("throughput_rps", "req/s", "num"),
    ("total_p50", "p50 (s)", "num"),
    ("total_p95", "p95 (s)", "num"),
    ("ttff_p95", "TTFF p95 (s)", "num"),
    ("error_rate", "Tỷ lệ lỗi", "pct"),
    ("healthz_max_s", "/healthz tối đa (s)", "num"),
    ("rejected_delta", "LLM rớt (Δ)", "num"),
)


def _levels_table(levels: list[dict[str, Any]]) -> str:
    head = "".join(f'<th class="n">{html.escape(label)}</th>' for _k, label, _f in _COLS)
    rows = []
    for level in levels:
        cells = "".join(f'<td class="n">{_fmt(level.get(key), kind)}</td>'
                        for key, _label, kind in _COLS)
        rows.append(f"<tr>{cells}</tr>")
    return (f'<table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def render_report(report: dict[str, Any]) -> str:
    """One self-contained HTML page: meta, saturation callout, latency +
    throughput charts, and the per-level detail table."""
    meta = report.get("meta") or {}
    levels = report.get("levels") or []
    saturation = report.get("saturation") or {}
    x_labels = [level["concurrency"] for level in levels]

    latency_series = [
        {"name": "Tổng p95", "color": "var(--bad)",
         "values": [level.get("total_p95") for level in levels]},
        {"name": "Tổng p50", "color": "var(--accent)",
         "values": [level.get("total_p50") for level in levels]},
        {"name": "TTFF p95", "color": "var(--warn)",
         "values": [level.get("ttff_p95") for level in levels]},
        {"name": "/healthz tối đa", "color": "var(--good)",
         "values": [level.get("healthz_max_s") for level in levels]},
    ]
    throughput = [level.get("throughput_rps") for level in levels]

    body = (
        "<h1>Load test KB chatbot</h1>"
        '<p class="sub">p95 ↔ số user đồng thời · tín hiệu đói sự kiện (TD-0313) · '
        "R-16, R-12/R-13 (đo), T-9</p>"
        f"{_meta_card(meta)}"
        f"{_saturation_card(saturation)}"
        "<h2>Độ trễ theo số user đồng thời</h2>"
        f'<div class="card">{_svg_line_chart(x_labels, latency_series, unit="s")}</div>'
        "<h2>Thông lượng</h2>"
        f'<div class="card">{_svg_bar_chart(x_labels, throughput, color="var(--accent)")}'
        "</div>"
        "<h2>Chi tiết theo mức</h2>"
        f'<div class="card">{_levels_table(levels)}</div>'
    )
    return _page("Load test KB chatbot", body)
