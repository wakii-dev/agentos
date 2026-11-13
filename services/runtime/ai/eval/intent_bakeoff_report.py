"""Render + compare intent bake-off reports (T-20 report, T-22 re-evaluation compare).

Deterministic and free: reads ``bakeoff.json`` files written by
:func:`.intent_bakeoff.write_report`. ``compare`` is the periodic re-evaluation gate:
a gated number of the same candidate on the same set that moves the wrong way by more
than :data:`.intent_bakeoff.REGRESSION_TOLERANCE`, or a previously selected candidate
that no longer passes the selection gate, is a regression (CLI exit 4).
"""
from __future__ import annotations

from typing import Any, Mapping

#: Columns of the comparison table (key, header, higher-is-better).
COLUMNS: tuple[tuple[str, str, bool], ...] = (
    ("strict_accuracy", "strict", True),
    ("family_accuracy", "family", True),
    ("clarify_precision", "clarify prec.", True),
    ("kb_misroute", "kb misroute", False),
    ("wrong_route_effectful", "wrong eff.", False),
    ("wrong_route", "wrong", False),
    ("rbac_leak", "rbac leak", False),
    ("clarify_rate", "clarify rate", False),
    ("ece_t1", "ECE", False),
    ("stage_b_p50_ms", "B p50 ms", False),
    ("stage_b_p95_ms", "B p95 ms", False),
)
#: Numbers ``compare`` gates on (the R-12 ones).
GATED = ("strict_accuracy", "family_accuracy", "clarify_precision", "kb_misroute",
         "wrong_route_effectful", "wrong_route", "rbac_leak")


def _fmt(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.4f}" if value < 10 else f"{value:.1f}"
    return str(value)


def render_markdown(report: Mapping[str, Any]) -> str:
    """A human-readable report: candidates, one table per set, the gate verdict."""
    lines = [f"# Intent router bake-off — {report.get('started', '')}", "",
             f"Card language modes: {', '.join(report.get('modes', []))}", "",
             "## Candidates", "", "| candidate | role | tier | model | status |",
             "|---|---|---|---|---|"]
    for cand in report.get("candidates", ()):
        status = f"skipped — {cand['unavailable']}" if cand.get("unavailable") else "run"
        lines.append(f"| {cand['name']} | {cand['role']} | {cand.get('tier') or '—'} | "
                     f"{cand.get('model') or '—'} | {status} |")
    for set_name, by_cand in (report.get("results") or {}).items():
        lines += ["", f"## Set `{set_name}`", "",
                  "| candidate | n | " + " | ".join(h for _, h, _ in COLUMNS) + " | tokens in/out |",
                  "|---|---|" + "---|" * len(COLUMNS) + "---|"]
        for name, summary in by_cand.items():
            tokens = summary.get("tokens") or {}
            lines.append(f"| {name} | {summary.get('n')} | "
                         + " | ".join(_fmt(summary.get(k)) for k, _, _ in COLUMNS)
                         + f" | {tokens.get('tokens_in', '—')}/{tokens.get('tokens_out', '—')} |")
    verdict = report.get("gate") or {}
    lines += ["", "## Selection gate (Cổng chọn)", "",
              f"**Selected:** {verdict.get('selected') or 'none — keep decision OFF (T-20b)'}",
              ""]
    for name, reasons in (verdict.get("checks") or {}).items():
        lines.append(f"- `{name}`: " + ("PASS" if not reasons else "; ".join(reasons)))
    return "\n".join(lines) + "\n"


def compare(old: Mapping[str, Any], new: Mapping[str, Any], *,
            tolerance: float | None = None) -> list[str]:
    """Regressions of ``new`` against ``old`` (empty list = none). Pure."""
    from .intent_bakeoff import REGRESSION_TOLERANCE

    tol = REGRESSION_TOLERANCE if tolerance is None else tolerance
    higher = {k for k, _, up in COLUMNS if up}
    out: list[str] = []
    for set_name, old_by in (old.get("results") or {}).items():
        new_by = (new.get("results") or {}).get(set_name) or {}
        for name, before in old_by.items():
            after = new_by.get(name)
            if after is None:
                continue
            for key in GATED:
                a, b = before.get(key), after.get(key)
                if a is None or b is None:
                    continue
                worse = (a - b) if key in higher else (b - a)
                if worse > tol:
                    out.append(f"{set_name}/{name}: {key} {a:.4f} → {b:.4f}")
    selected = (old.get("gate") or {}).get("selected")
    if selected and selected not in ((new.get("gate") or {}).get("passed") or ()):
        out.append(f"previously selected {selected} no longer passes the selection gate")
    return out


__all__ = ["COLUMNS", "GATED", "compare", "render_markdown"]
