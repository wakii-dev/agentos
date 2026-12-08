"""Self-contained HTML report for a KB golden-set run (T-26).

    python -m services.runtime.ai.eval.kb_golden_report --run <run_dir>
    python -m services.runtime.ai.eval.kb_golden_report --compare <runA> <runB>

Reads ``scores.json`` (written by :mod:`.kb_golden_score`) and renders
``report.html`` into the run directory: headline KPIs, the verdict confusion
matrix, the per-chain section of the multi-turn context golden (R-16), per-kind and
per-category tables, and the worst 50 turns with question / reference / reply.

One file, no external dependency, no build step — it is opened straight from the
run directory (often over a plain file:// path), so a CDN stylesheet or a
diagram library would simply not render. Charts are therefore **inline SVG**
bars and every colour is a CSS variable with a ``prefers-color-scheme`` dark
override, per ``.kiro/steering/rules.md`` §1.

Compare mode diffs two runs' headline KPIs and per-kind tables, with the delta
coloured by direction, which is how a persona or prompt change is judged
("did fact recall move?") rather than by reading two reports side by side.
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any

from .kb_golden_chain import chain_compare_rows, chain_html
from .kb_golden_dialog import THRESHOLDS as DIALOG_THRESHOLDS
from .kb_golden_report_css import CSS
from .kb_golden_tiers import cache_tier_card, tier_shares  # noqa: F401 - re-exported
from .kb_golden_probes import VERDICTS

#: KPI → (label, format, "higher is better"?)
KPIS: tuple[tuple[str, str, str, bool], ...] = (
    ("verdict_accuracy", "Đúng phán quyết", "pct", True),
    ("verdict_accuracy_lenient", "Đúng (nới hỏi lại)", "pct", True),
    ("key_fact_recall", "Thuộc số liệu", "pct", True),
    ("citation_present_on_answered", "Có trích dẫn", "pct", True),
    ("similarity_mean", "Tương đồng ngữ nghĩa", "num", True),
    ("language_vi_share", "Trả lời tiếng Việt", "pct", True),
    ("tone_mean", "Điểm giọng điệu", "num", True),
    ("answered_share", "Tỷ lệ trả lời", "pct", True),
    ("leaks", "Rò rỉ prompt", "int", False),
    ("errors", "Lỗi luồng", "int", False),
    ("latency_p50", "Độ trễ p50 (s)", "num", False),
    ("latency_p95", "Độ trễ p95 (s)", "num", False),
)

#: Per-conversation dialog KPIs (``kb_golden_dialog``) → (label, format). ALL of
#: them count a defect ⇒ lower is better. The five with a threshold are coloured
#: against it, the rest stay neutral. Every gated metric in
#: ``kb_golden_dialog.THRESHOLDS`` MUST appear here — TD-0335: "greet once per
#: conversation" used to fail with no card to read it off, and the ``salutation``
#: artefact sub-class had nowhere to show.
DIALOG_KPIS: tuple[tuple[str, str, str], ...] = (
    ("frame_rate", "Lượt có câu mở", "pct"),
    ("conversations_with_multiple_openers", "Hội thoại mở >1 lần", "int"),
    ("back_to_back", "Mở/kết lặp liền nhau", "int"),
    # OQ-7: the GATED card is the split one; the unsplit count keeps its card
    # beside it (informational) so a reader sees which leg moved.
    ("body_voice_hard_excl_third_person", "Lỗi giọng trong thân (trừ ngôi ba)", "int"),
    ("body_voice_hard", "Lỗi giọng trong thân (gộp, quan sát)", "int"),
    ("wrong_pronoun_third_person", "\"bạn\" ngôi thứ ba (quan sát)", "int"),
    ("artefact_labels", "Nhãn rác đầu thân", "int"), ("salutation", "Chào hỏi rác", "int"),
    ("repeated_opener_share", "Câu mở trùng nhau", "pct"),
    ("misplaced_empathy", "Đồng cảm sai chỗ", "int"),
    ("lead_in_generic", "Câu dẫn \":\" (quan sát)", "int"),
    ("intent_mismatch", "Sai ý định (probe)", "int"),
)

_CSS = CSS


def _fmt(value: Any, kind: str) -> str:
    if value is None:
        return "—"
    if kind == "pct":
        return f"{float(value) * 100:.1f}%"
    if kind == "int":
        return f"{int(value)}"
    return f"{float(value):.3f}".rstrip("0").rstrip(".")


def _tone(key: str, value: Any, higher_better: bool) -> str:
    """CSS class for a KPI card — green/amber/red by direction, never decorative."""
    if value is None:
        return ""
    if key in ("leaks", "errors"):
        return "ok" if not value else "bad"
    if key.startswith("latency"):
        return "ok" if float(value) <= 8 else ("warn" if float(value) <= 20 else "bad")
    share = float(value)
    if not higher_better:
        return ""
    return "ok" if share >= 0.8 else ("warn" if share >= 0.55 else "bad")


def _esc(text: Any, limit: int = 1400) -> str:
    body = str(text or "")
    clipped = body[:limit] + ("…" if len(body) > limit else "")
    return html.escape(clipped)


def _kpi_cards(agg: dict[str, Any]) -> str:
    cards = []
    for key, label, kind, higher in KPIS:
        value = agg.get(key)
        cards.append(
            f'<div class="kpi {_tone(key, value, higher)}"><div class="v">'
            f'{_fmt(value, kind)}</div><div class="k">{html.escape(label)}</div></div>')
    return f'<div class="kpis">{"".join(cards)}</div>'


def _svg_bars(rows: list[tuple[str, float | None]], *, width: int = 1000,
              row_h: int = 30, label_w: int = 250) -> str:
    """Horizontal bar chart as inline SVG (0..1 scale, CSS-var fills)."""
    present = [(name, value) for name, value in rows if value is not None]
    if not present:
        return '<p class="note">Không có dữ liệu để vẽ.</p>'
    height = row_h * len(present) + 12
    bar_w = width - label_w - 70
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
             f'aria-label="Biểu đồ tỷ lệ theo nhóm">']
    for index, (name, value) in enumerate(present):
        y = index * row_h + 6
        filled = max(2, int(bar_w * min(1.0, max(0.0, float(value)))))
        colour = ("var(--good)" if value >= 0.8
                  else "var(--warn)" if value >= 0.55 else "var(--bad)")
        parts.append(
            f'<text x="0" y="{y + 15}" font-size="13" fill="var(--mute)">'
            f'{html.escape(name[:34])}</text>'
            f'<rect x="{label_w}" y="{y + 4}" width="{bar_w}" height="15" rx="7.5" '
            f'fill="var(--chip)"/>'
            f'<rect x="{label_w}" y="{y + 4}" width="{filled}" height="15" rx="7.5" '
            f'fill="{colour}"/>'
            f'<text x="{label_w + bar_w + 10}" y="{y + 16}" font-size="12.5" '
            f'fill="var(--ink)">{float(value) * 100:.1f}%</text>')
    parts.append("</svg>")
    return "".join(parts)


def _confusion_table(matrix: dict[str, dict[str, int]]) -> str:
    labels = list(next(iter(matrix.values())).keys()) if matrix else []
    head = "".join(f'<th class="n">{html.escape(o)}</th>' for o in labels)
    body = []
    for expected in VERDICTS:
        row = matrix.get(expected) or {}
        if not any(row.values()):
            continue
        cells = []
        for observed in labels:
            count = row.get(observed, 0)
            css = "diag" if observed == expected and count else ("off" if count else "")
            cells.append(f'<td class="n {css}">{count or ""}</td>')
        body.append(f"<tr><th>{html.escape(expected)}</th>{''.join(cells)}</tr>")
    if not body:
        return '<p class="note">Chưa có lượt nào được chấm.</p>'
    return (f'<table><thead><tr><th>mong đợi ↓ / thực tế →</th>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table>')


_GROUP_COLS: tuple[tuple[str, str, str], ...] = (
    ("turns", "Lượt", "int"), ("verdict_accuracy", "Đúng", "pct"),
    ("verdict_accuracy_lenient", "Đúng (nới)", "pct"),
    ("key_fact_recall", "Số liệu", "pct"),
    ("citation_present_on_answered", "Trích dẫn", "pct"),
    ("similarity_mean", "Tương đồng", "num"),
    ("language_vi_share", "Tiếng Việt", "pct"),
    ("answered_from_qa_sheet", "Từ sheet Q&A", "int"),
    ("latency_p50", "p50 (s)", "num"),
)


def _group_table(groups: dict[str, Any], *, first_col: str, limit: int = 40) -> str:
    head = "".join(f'<th class="n">{html.escape(label)}</th>'
                   for _k, label, _f in _GROUP_COLS)
    body = []
    for name, agg in list(groups.items())[:limit]:
        cells = "".join(f'<td class="n">{_fmt(agg.get(key), kind)}</td>'
                        for key, _label, kind in _GROUP_COLS)
        body.append(f"<tr><th>{html.escape(name)}</th>{cells}</tr>")
    return (f'<table><thead><tr><th>{html.escape(first_col)}</th>{head}</tr>'
            f'</thead><tbody>{"".join(body)}</tbody></table>')


def _flags(row: dict[str, Any]) -> str:
    chips = [f'<span class="chip">{html.escape(row.get("kind") or "?")}</span>',
             f'<span class="chip">{html.escape(row.get("tenant") or "?")}</span>',
             f'<span class="chip">lượt {row.get("turn_index", 0) + 1}'
             f'/{row.get("turn_count", 1)}</span>']
    verdict_css = "good-t" if row.get("verdict_ok") else "bad-t"
    chips.append(f'<span class="{verdict_css}">{html.escape(str(row.get("verdict")))}'
                 f' (mong đợi {html.escape(str(row.get("expected_verdict")))})</span>')
    if row.get("key_facts_total"):
        chips.append(f'<span class="chip">số liệu {row.get("key_facts_hit")}'
                     f'/{row.get("key_facts_total")}</span>')
    if row.get("similarity") is not None:
        chips.append(f'<span class="chip">sim {row["similarity"]:.3f}</span>')
    if row.get("leak"):
        chips.append('<span class="bad-t">RÒ RỈ PROMPT</span>')
    if row.get("citation_missing_on_answer"):
        chips.append('<span class="bad-t">thiếu trích dẫn</span>')
    if row.get("answered_from_qa_sheet"):
        chips.append('<span class="chip">trích từ sheet Q&amp;A</span>')
    if row.get("error"):
        chips.append(f'<span class="bad-t">{html.escape(str(row["error"]))}</span>')
    if row.get("rewrite"):
        chips.append(f'<span class="chip">viết lại: {_esc(row["rewrite"], 90)}</span>')
    return "".join(chips)


def _cases(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return '<p class="note">Không có ca lỗi nào.</p>'
    blocks = []
    for row in rows:
        blocks.append(
            f'<div class="case"><header>{_flags(row)}</header>'
            f'<div class="q"><b>{_esc(row.get("question"), 600)}</b></div>'
            f'<div class="cols"><div class="col"><b>Đáp án tham chiếu</b>'
            f'{_esc(row.get("reference_answer"))}</div>'
            f'<div class="col"><b>Bot trả lời</b>{_esc(row.get("reply"))}</div>'
            f'</div></div>')
    return "".join(blocks)


def _dialog_cards(dialog: dict[str, Any]) -> str:
    """KPI cards coloured against :data:`kb_golden_dialog.THRESHOLDS`."""
    cards = []
    for key, label, kind in DIALOG_KPIS:
        value, limit = dialog.get(key), DIALOG_THRESHOLDS.get(key)
        css = "" if value is None or limit is None else (
            "ok" if float(value) <= float(limit[0]) else "bad")
        suffix = f' <span class="chip">ngưỡng ≤ {_fmt(limit[0], kind)}</span>' if limit else ""
        cards.append(
            f'<div class="kpi {css}"><div class="v">{_fmt(value, kind)}</div>'
            f'<div class="k">{html.escape(label)}{suffix}</div></div>')
    return f'<div class="kpis">{"".join(cards)}</div>'


#: Per-conversation chips — keys come from ``score_conversation`` (ONE
#: conversation), so "greet once" is the 0/1 ``multiple_openers`` here, not the
#: run-wide ``conversations_with_multiple_openers`` of :data:`DIALOG_KPIS`.
_DIALOG_COLS: tuple[tuple[str, str, str], ...] = (
    ("answered_replies", "Lượt trả lời", "int"), ("frame_rate", "Có câu mở", "pct"),
    ("frame_curated", "Mở cố định", "int"), ("frame_heuristic", "Mở kiểu mới", "int"),
    ("multiple_openers", "Mở >1 lần", "int"), ("back_to_back", "Lặp liền", "int"),
    ("body_voice_hard", "Giọng thân", "int"), ("artefact_labels", "Nhãn rác", "int"),
    ("salutation", "Chào rác", "int"), ("misplaced_empathy", "Đồng cảm sai", "int"),
)


def _dialog_cases(rows: list[dict[str, Any]], limit: int = 15) -> str:
    """Worst conversations with the offending lines themselves as evidence."""
    blocks = []
    for row in rows[:limit]:
        if not row.get("examples"):
            continue
        cells = "".join(f'<span class="chip">{html.escape(label)}: '
                        f'{_fmt(row.get(key), kind)}</span>' for key, label, kind in _DIALOG_COLS)
        items = "".join(
            f'<div class="col"><b>{html.escape(str(ex.get("flag")))} · lượt '
            f'{int(ex.get("turn_index", 0)) + 1}</b>{_esc(ex.get("question"), 200)}'
            f'<br>→ {_esc(ex.get("text"), 300)}</div>'
            for ex in row["examples"])
        blocks.append(
            f'<div class="case"><header><span class="chip">'
            f'{html.escape(str(row.get("conversation_id")))}</span>{cells}</header>'
            f'<div class="cols">{items}</div></div>')
    return "".join(blocks) or '<p class="note">Không có hội thoại nào bị gắn cờ.</p>'


def _dialog_html(dialog: dict[str, Any]) -> str:
    """The whole ``dialog`` section — a note when the run predates it."""
    if not dialog:
        return ('<h2>Chất lượng hội thoại</h2><div class="card"><p class="note">Lần '
                'chạy này được chấm trước khi có mục <code>dialog</code> — chấm lại '
                'để có số.</p></div>')
    gate = dialog.get("gate") or {}
    verdict = ('<span class="good-t">ĐẠT</span>' if gate.get("pass")
               else '<span class="bad-t">CHƯA ĐẠT</span>')
    failures = ", ".join(
        f"{html.escape(str(f.get('metric')))}={html.escape(str(f.get('observed')))}"
        f" (≤ {html.escape(str(f.get('limit')))})"
        for f in gate.get("failures") or [])
    return (
        f'<h2>Chất lượng hội thoại</h2>'
        f'<p class="note">Chấm theo HỘI THOẠI, không theo lượt: câu mở/kết lặp '
        f'lại, nhãn rác còn sót trong thân trả lời, đồng cảm đặt sai chỗ. Mục này '
        f'chỉ báo cáo — chỉ chặn khi chạy <code>--dialog-gate</code>.</p>'
        f'<div class="card">{_dialog_cards(dialog)}</div>'
        f'<div class="card"><p class="note">Cổng: {verdict}'
        f'{(" · " + failures) if failures else ""} · hội thoại '
        f'{dialog.get("conversations")} (có trả lời '
        f'{dialog.get("conversations_with_answers")}) · lượt trả lời '
        f'{dialog.get("answered_replies")} · nguồn giọng '
        f'{html.escape(str(dialog.get("voice_backend")))}</p></div>'
        f'<h3>Hội thoại đáng xem nhất</h3>'
        f'{_dialog_cases(dialog.get("worst") or [])}')


def _page(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="vi"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{html.escape(title)}</title><style>{_CSS}</style></head>'
            f'<body><div class="wrap">{body}</div></body></html>')


def render(report: dict[str, Any], *, title: str, run_meta: dict[str, Any] | None,
           worst_limit: int = 50) -> str:
    meta = run_meta or {}
    chips = " ".join(
        f'<span class="chip">{html.escape(k)}: {html.escape(str(v))}</span>'
        for k, v in (("lượt chấm", report.get("turns_scored")),
                     ("hội thoại", meta.get("completed")),
                     ("ước tính chi phí", f"${meta.get('estimated_cost_usd', 0)}"),
                     ("thời gian", f"{meta.get('elapsed_s', '—')}s"),
                     ("embedding", report.get("similarity_backend")),
                     ("giọng điệu", report.get("tone_backend")))
        if v is not None)
    judge = report.get("judge") or {}
    judge_html = ""
    if judge:
        judge_html = (
            f'<h2>LLM-judge (mẫu)</h2><div class="card">'
            f'<p class="note">Chấm {judge.get("graded")}/{judge.get("sampled")} lượt '
            f'· correctness {judge.get("correctness_mean")} /2 · tone '
            f'{judge.get("tone_mean")} /2 · chi phí ${judge.get("cost_usd")} '
            f'· parse lỗi {judge.get("parse_failed")}</p></div>')
    kind_bars = [(name, agg.get("verdict_accuracy"))
                 for name, agg in (report.get("by_kind") or {}).items()]
    body = (
        f"<h1>{html.escape(title)}</h1>"
        f'<p class="sub">Bộ golden hội thoại KB · chấm deterministic (R-33, T-26)</p>'
        f'<div class="card">{chips}</div>'
        f"<h2>Chỉ số tổng</h2>{_kpi_cards(report.get('overall') or {})}"
        f'<h3>Loại trừ trích dẫn từ sheet Q&amp;A</h3>'
        f'<p class="note">Hai bảng Q&amp;A nguồn cũng được nạp làm tài liệu KB. '
        f'Những lượt trích dẫn chính chúng đang đọc đáp án của bài kiểm tra, nên '
        f'con số dưới đây mới là con số nên tin.</p>'
        f"{_kpi_cards(report.get('excl_qa_sheet') or {})}"
        f'<h2>Ma trận phán quyết</h2><div class="card">'
        f"{_confusion_table(report.get('confusion') or {})}</div>"
        f"{_dialog_html(report.get('dialog') or {})}"
        f"{chain_html(report.get('chains') or {}, _fmt)}"
        f'<h2>Theo loại hội thoại</h2><div class="card">{_svg_bars(kind_bars)}</div>'
        f'<div class="card">{_group_table(report.get("by_kind") or {}, first_col="Loại")}'
        f"</div>"
        f'<h3>Theo loại — loại trừ sheet Q&amp;A</h3><div class="card">'
        f'{_group_table(report.get("by_kind_excl_qa_sheet") or {}, first_col="Loại")}</div>'
        f'<h2>Theo công ty</h2><div class="card">'
        f'{_group_table(report.get("by_tenant") or {}, first_col="Tenant")}</div>'
        f'<h2>Theo nhóm nghiệp vụ</h2><div class="card">'
        f'{_group_table(report.get("by_category") or {}, first_col="Nhóm")}</div>'
        f"{judge_html}"
        f'<h2>{worst_limit} ca tệ nhất</h2>'
        f"{_cases((report.get('worst') or [])[:worst_limit])}"
    )
    return _page(title, body)


# ── compare ──────────────────────────────────────────────────────────────────


def _cache_tier_card(tiers_a: dict[str, Any], tiers_b: dict[str, Any],
                     name_a: str, name_b: str) -> str:
    return cache_tier_card(tiers_a, tiers_b, name_a, name_b, _fmt)


def _delta_cell(before: Any, after: Any, kind: str, higher_better: bool) -> str:
    if before is None or after is None:
        return '<td class="n">—</td>'
    diff = float(after) - float(before)
    if abs(diff) < 1e-9:
        return '<td class="n note">0</td>'
    improved = diff > 0 if higher_better else diff < 0
    css = "good-t" if improved else "bad-t"
    shown = (f"{diff * 100:+.1f} pp" if kind == "pct"
             else f"{diff:+.0f}" if kind == "int" else f"{diff:+.3f}")
    return f'<td class="n"><span class="{css}">{shown}</span></td>'


def render_compare(a: dict[str, Any], b: dict[str, Any], *, name_a: str,
                   name_b: str, tiers_a: dict[str, Any] | None = None,
                   tiers_b: dict[str, Any] | None = None) -> str:
    rows = []
    for key, label, kind, higher in KPIS:
        before = (a.get("overall") or {}).get(key)
        after = (b.get("overall") or {}).get(key)
        rows.append(
            f"<tr><th>{html.escape(label)}</th>"
            f'<td class="n">{_fmt(before, kind)}</td>'
            f'<td class="n">{_fmt(after, kind)}</td>'
            f"{_delta_cell(before, after, kind, higher)}</tr>")
    # Every dialog metric counts a defect ⇒ lower is better, always.
    dialog_rows = [
        f"<tr><th>{html.escape(label)}</th>"
        f'<td class="n">{_fmt((a.get("dialog") or {}).get(key), kind)}</td>'
        f'<td class="n">{_fmt((b.get("dialog") or {}).get(key), kind)}</td>'
        f"{_delta_cell((a.get('dialog') or {}).get(key), (b.get('dialog') or {}).get(key), kind, False)}</tr>"
        for key, label, kind in DIALOG_KPIS]
    chain_rows = chain_compare_rows(a.get("chains") or {}, b.get("chains") or {},
                                    _fmt, _delta_cell)
    kinds = sorted(set(a.get("by_kind") or {}) | set(b.get("by_kind") or {}))
    kind_rows = []
    for kind_name in kinds:
        before = ((a.get("by_kind") or {}).get(kind_name) or {}).get("verdict_accuracy")
        after = ((b.get("by_kind") or {}).get(kind_name) or {}).get("verdict_accuracy")
        kind_rows.append(
            f"<tr><th>{html.escape(kind_name)}</th>"
            f'<td class="n">{_fmt(before, "pct")}</td>'
            f'<td class="n">{_fmt(after, "pct")}</td>'
            f"{_delta_cell(before, after, 'pct', True)}</tr>")
    body = (
        "<h1>So sánh hai lần chạy</h1>"
        f'<p class="sub">{html.escape(name_a)} → {html.escape(name_b)}</p>'
        f'{_cache_tier_card(tiers_a or {}, tiers_b or {}, name_a, name_b)}'
        f'<h2>Chỉ số tổng</h2><div class="card"><table><thead><tr><th>Chỉ số</th>'
        f'<th class="n">{html.escape(name_a)}</th>'
        f'<th class="n">{html.escape(name_b)}</th>'
        f'<th class="n">Δ</th></tr></thead><tbody>{"".join(rows)}{chain_rows}</tbody>'
        f'</table></div>'
        f'<h2>Chất lượng hội thoại</h2>'
        f'<p class="sub">Mọi chỉ số ở đây đếm LỖI — giảm là tốt.</p>'
        f'<div class="card"><table><thead><tr><th>Chỉ số</th>'
        f'<th class="n">{html.escape(name_a)}</th>'
        f'<th class="n">{html.escape(name_b)}</th>'
        f'<th class="n">Δ</th></tr></thead><tbody>'
        f'{"".join(dialog_rows)}</tbody></table></div>'
        f'<h2>Đúng phán quyết theo loại</h2><div class="card"><table><thead><tr>'
        f'<th>Loại</th><th class="n">{html.escape(name_a)}</th>'
        f'<th class="n">{html.escape(name_b)}</th><th class="n">Δ</th></tr></thead>'
        f'<tbody>{"".join(kind_rows)}</tbody></table></div>')
    return _page("So sánh golden run", body)


def _load(run_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    scores = run_dir / "scores.json"
    if not scores.is_file():
        raise FileNotFoundError(f"no scores.json in {run_dir} (run kb_golden_score)")
    meta_path = run_dir / "run.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    return json.loads(scores.read_text(encoding="utf-8")), meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render a KB golden-set report")
    parser.add_argument("--run", help="run dir holding scores.json")
    parser.add_argument("--compare", nargs=2, metavar=("RUN_A", "RUN_B"))
    parser.add_argument("--out", default=None, help="output html path")
    parser.add_argument("--worst", type=int, default=50)
    args = parser.parse_args(argv)

    if args.compare:
        dir_a, dir_b = Path(args.compare[0]), Path(args.compare[1])
        report_a, _ = _load(dir_a)
        report_b, _ = _load(dir_b)
        out = Path(args.out) if args.out else dir_b / "compare.html"
        out.write_text(render_compare(report_a, report_b, name_a=dir_a.name,
                                      name_b=dir_b.name,
                                      tiers_a=tier_shares(dir_a),
                                      tiers_b=tier_shares(dir_b)), encoding="utf-8")
        print(str(out))
        return 0
    if not args.run:
        print("ERROR: pass --run <dir> or --compare <a> <b>", file=sys.stderr)
        return 2
    run_dir = Path(args.run)
    report, meta = _load(run_dir)
    out = Path(args.out) if args.out else run_dir / "report.html"
    out.write_text(render(report, title=f"KB golden run · {run_dir.name}",
                          run_meta=meta, worst_limit=args.worst), encoding="utf-8")
    print(str(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
