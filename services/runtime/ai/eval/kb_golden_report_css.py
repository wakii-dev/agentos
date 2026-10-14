"""Stylesheet for the KB golden HTML reports — zero logic, one string.

Split out of :mod:`kb_golden_report` purely for the 500-LOC code-health guardrail
(the same reason :mod:`services.runtime.ai.kb_persona_guard` and
:mod:`services.runtime.knowledge.faq_clean_rules` are separate files): a 47-line
stylesheet is the most cohesive, least logic-bearing block in that module, so
moving it leaves the report free to grow a KPI without a refactor. Imported back
as ``CSS`` — :mod:`kb_golden_report` stays the only import surface for callers.

Apple-clean, self-contained, light + dark via ``prefers-color-scheme``; no
external dependency, because a golden report has to open from a file:// path on a
reviewer's laptop with no network.
"""
from __future__ import annotations

#: The whole stylesheet, inlined into ``<style>`` by ``kb_golden_report._page``.
CSS = """
:root{--bg:#f5f5f7;--card:#fff;--ink:#1d1d1f;--mute:#6e6e73;--line:#d2d2d7;
--accent:#0071e3;--good:#1d8a46;--warn:#b25000;--bad:#c81e1e;--chip:#f0f0f3;}
@media(prefers-color-scheme:dark){:root{--bg:#000;--card:#1c1c1e;--ink:#f5f5f7;
--mute:#98989d;--line:#38383a;--accent:#0a84ff;--good:#30d158;--warn:#ff9f0a;
--bad:#ff453a;--chip:#2c2c2e;}}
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
th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line);
vertical-align:top}
th{color:var(--mute);font-weight:600;font-size:12.5px;text-transform:uppercase;
letter-spacing:.04em}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.chip{display:inline-block;background:var(--chip);border-radius:999px;
padding:2px 10px;font-size:12.5px;color:var(--mute)}
.diag{background:rgba(29,138,70,.14)}
.off{background:rgba(200,30,30,.12)}
.case{border:1px solid var(--line);border-radius:14px;padding:0;margin:12px 0;
background:var(--card);overflow:hidden}
.case header{padding:12px 16px;border-bottom:1px solid var(--line);display:flex;
gap:10px;flex-wrap:wrap;align-items:center;font-size:13px;color:var(--mute)}
.case .cols{display:grid;grid-template-columns:1fr 1fr;gap:0}
.case .col{padding:14px 16px;font-size:13.5px;white-space:pre-wrap;word-break:break-word}
.case .col+.col{border-left:1px solid var(--line)}
.case .col b{display:block;color:var(--mute);font-size:11.5px;font-weight:600;
text-transform:uppercase;letter-spacing:.04em;margin-bottom:6px}
.q{padding:14px 16px;font-size:14.5px;border-bottom:1px solid var(--line)}
.bad-t{color:var(--bad);font-weight:600}.good-t{color:var(--good);font-weight:600}
.note{color:var(--mute);font-size:13.5px}
@media(max-width:720px){.case .cols{grid-template-columns:1fr}
.case .col+.col{border-left:0;border-top:1px solid var(--line)}}
"""

__all__ = ["CSS"]
