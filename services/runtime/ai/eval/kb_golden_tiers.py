"""Serving-tier share of a golden run (R-38 / TD-0579): the ``T2_cache`` share a reader
needs beside two runs, because the first run after a cache-keyspace rotation is a
cold-cache FLOOR, not a regression. Split out of ``kb_golden_report`` (500-LOC budget);
the report re-exports both names, so callers are unchanged."""
from __future__ import annotations

import html
import json
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from ..kb_answer_frames import TIER_COMPOSER

__all__ = ["MODEL_TIERS", "cache_tier_card", "model_turns", "tier_shares"]

#: ``done.tier`` values that reached the answer composer (a paid model call on a paid
#: tier). FAQ / smalltalk / refusal / cache / clarify tiers make no composer call, so
#: TD-0305 stops ``kb_golden_run`` charging them. Self-hosted ``openai_compat`` is $0
#: (``llm_cost``) — the figure is then an upper bound, which ``cost_source`` states.
MODEL_TIERS = frozenset({TIER_COMPOSER})


def model_turns(record: dict[str, Any]) -> int:
    """How many of a conversation record's turns reached a model tier (TD-0305)."""
    return sum(1 for t in record.get("turns") or []
               if ((t.get("done") or {}).get("tier")) in MODEL_TIERS)


def tier_shares(run_dir: Path) -> dict[str, Any]:
    """Serving-tier distribution of a run from ``results.jsonl`` (R-38 / TD-0579 vế a).
    The ``T2_cache`` share is the variable a reader needs beside two runs: the first
    measurement after a keyspace rotation is a cold-cache FLOOR. Returns ``{"answered",
    "t2_cache", "t2_cache_share", "counts"}``; missing/empty file ⇒ ``{}`` (older run)."""
    results = run_dir / "results.jsonl"
    if not results.is_file():
        return {}
    counts: Counter[str] = Counter()
    for line in results.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        for turn in row.get("turns") or []:
            tier = (turn.get("done") or {}).get("tier")
            if tier:
                counts[tier] += 1
    total = sum(counts.values())
    if not total:
        return {}
    t2 = counts.get("T2_cache", 0)
    return {"answered": total, "t2_cache": t2,
            "t2_cache_share": t2 / total, "counts": dict(counts)}


def cache_tier_card(tiers_a: dict[str, Any], tiers_b: dict[str, Any],
                    name_a: str, name_b: str, fmt: Callable[[Any, str], str]) -> str:
    """``T2_cache`` share of both runs side by side (R-38 / TD-0579 vế a). A large
    DROP means run B's cache was cold (e.g. just after a keyspace rotation) so its
    numbers are a FLOOR, not a regression. Note-only when a run predates ``results.jsonl``."""
    if not tiers_a or not tiers_b:
        return ('<div class="card"><p class="note">Tỉ lệ tier <code>T2_cache</code> '
                'không đọc được (thiếu <code>results.jsonl</code>).</p></div>')
    sa, sb = tiers_a.get("t2_cache_share"), tiers_b.get("t2_cache_share")
    drop = sa is not None and sb is not None and (sa - sb) >= 0.15
    warn = ('<p class="note"><b>Cache nguội:</b> tỉ lệ <code>T2_cache</code> tụt mạnh '
            'ở run sau — run sau là SÀN sau rotate keyspace. Quy ước đo R-38: chạy '
            'cùng seed 2 lần, lấy run THỨ HAI.</p>' if drop else "")
    cells = "".join(
        f'<tr><th>{html.escape(n)}</th><td class="n">{fmt(t.get("t2_cache"), "int")}</td>'
        f'<td class="n">{fmt(t.get("answered"), "int")}</td>'
        f'<td class="n">{fmt(t.get("t2_cache_share"), "pct")}</td></tr>'
        for n, t in ((name_a, tiers_a), (name_b, tiers_b)))
    return (f'<h2>Tỉ lệ phục vụ từ cache (<code>T2_cache</code>)</h2>'
            f'<div class="card"><table><thead><tr><th>Run</th><th class="n">T2_cache</th>'
            f'<th class="n">Lượt có tier</th><th class="n">Tỉ lệ</th></tr></thead>'
            f'<tbody>{cells}</tbody></table>{warn}</div>')
