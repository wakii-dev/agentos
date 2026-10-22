"""Serving-tier share of a golden run (R-38 / TD-0579 vế a) — ``kb_golden_tiers``.

Ported from v2 ``test_kb_guard_sampling`` (the measurement-convention half; the
guard half lives in v3's ``test_kb_guard_sampling``, owned by kb-v2-port T-1).
``kb_golden_report --compare`` shows the ``T2_cache`` share of both runs, so the
first run after a cache-keyspace rotation (e.g. the guard policy fingerprint) is
read as a cold-cache FLOOR, not a quality regression. Pure unit, no PG.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.ai.eval import kb_golden_report as rep


def _write_run(tmp_path: Path, name: str, tiers: list[str]) -> Path:
    run = tmp_path / name
    run.mkdir()
    (run / "scores.json").write_text(json.dumps({"overall": {}}), encoding="utf-8")
    with (run / "results.jsonl").open("w", encoding="utf-8") as fh:
        for i, tier in enumerate(tiers):
            fh.write(json.dumps({"id": f"c{i}", "turns": [{"done": {"tier": tier}}]}) + "\n")
    return run


def test_tier_shares_reads_t2_cache_from_results(tmp_path):
    run = _write_run(tmp_path, "r", ["T2_cache", "T2_cache", "T1_faq", "G_input"])
    shares = rep.tier_shares(run)
    assert shares["answered"] == 4
    assert shares["t2_cache"] == 2
    assert abs(shares["t2_cache_share"] - 0.5) < 1e-9


def test_tier_shares_missing_results_degrades():
    assert rep.tier_shares(Path("/nonexistent/run/dir")) == {}


def test_compare_card_warns_on_cold_cache_drop(tmp_path):
    """A large T2_cache drop (hot run → cold run after rotation) raises the
    'cache nguội' banner so the floor is not read as a regression."""
    hot = rep.tier_shares(_write_run(tmp_path, "hot", ["T2_cache"] * 8 + ["T1_faq"] * 2))
    cold = rep.tier_shares(_write_run(tmp_path, "cold", ["T2_cache"] * 1 + ["T1_faq"] * 9))
    card = rep._cache_tier_card(hot, cold, "hot", "cold")
    assert "Cache nguội" in card
    # no false alarm when the share is steady
    steady = rep._cache_tier_card(hot, hot, "hot", "hot2")
    assert "Cache nguội" not in steady


def test_compare_page_carries_the_cache_tier_card(tmp_path):
    """Wiring: ``--compare`` writes the card into compare.html (not only the helper)."""
    a = _write_run(tmp_path, "a", ["T2_cache"] * 8 + ["T1_faq"] * 2)
    b = _write_run(tmp_path, "b", ["T1_faq"] * 10)
    assert rep.main(["--compare", str(a), str(b)]) == 0
    page = next(tmp_path.rglob("compare*.html")).read_text(encoding="utf-8")
    assert "T2_cache" in page and "Cache nguội" in page
