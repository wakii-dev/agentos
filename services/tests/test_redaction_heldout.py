"""R-9b (spec kb-learning-loop) — the PII redactor on the INDEPENDENT held-out set.

``fixtures/redaction_heldout/cases.json`` (120 synthetic cases) was written by an
independent author who never read the redactor (rules §7.3). It is scored here, never edited: a case
believed wrong is reported, not changed.

Scoring follows the fixture README: after redaction every ``must_mask`` substring is
absent and every ``must_keep`` substring present. Two modes, one rule set:

* ``regex`` — the deterministic layer alone (``use_presidio_ner=False``);
* ``ner`` — regex + Presidio, the end-user posture (skipped only when the NER engine
  cannot be built in this venv, with the reason).

Each case's ``vocabulary`` is THAT case's tenant vocabulary (``vocabulary_for`` is
replaced per case); the admin-area gazetteer is the real one, seeded in the PG clone
with the province bootstrap, read through the production path.

Gates: **0 must_mask leaks** in both modes, and per-category must_keep never below the
floor measured on this branch BEFORE R-9b (R-9 numbers) — the recognisers may not buy
recall by masking more ordinary words.
"""
from __future__ import annotations

import collections
import json
import pathlib
import sys

import pytest

from services.runtime.ai import redactor_ner
from services.runtime.ai.redactor import PolicyRegistry, RedactionPolicy, Redactor
from services.runtime.knowledge import entity_seed_admin_area as gaz
from services.runtime.knowledge import tenant_vocabulary as tv

CASES = pathlib.Path(__file__).parent / "fixtures" / "redaction_heldout" / "cases.json"
TENANT = "fptshop"
END_USER = ("finance", "p2_capture_spec_gen")

#: must_keep kept per category, measured on feat/kb-learning-loop with R-9 and WITHOUT
#: R-9b (2026-10-29). ``{mode: {category: (kept, total)}}``. Raise, never lower.
KEEP_FLOOR = {
    "regex": {"real_pii": (46, 46), "non_pii_in_vocabulary": (15, 26),
              "non_pii_not_in_vocabulary": (14, 27), "hard_mixed": (13, 35)},
    "ner": {"real_pii": (46, 46), "non_pii_in_vocabulary": (15, 26),
            "non_pii_not_in_vocabulary": (14, 27), "hard_mixed": (12, 35)},
}
#: must_mask leaked per category at that same baseline (for the printed before/after).
LEAK_BEFORE = {
    "regex": {"real_pii": (22, 46), "hard_mixed": (11, 33)},
    "ner": {"real_pii": (14, 46), "hard_mixed": (6, 33)},
}


def _cases() -> list[dict]:
    return json.loads(CASES.read_text(encoding="utf-8"))["cases"]


@pytest.fixture(autouse=True)
def _clean_state():
    redactor_ner.reset_state()
    gaz.invalidate_gazetteer()
    tv.invalidate_vocabulary()
    PolicyRegistry.reset()
    yield
    redactor_ner.reset_state()
    gaz.invalidate_gazetteer()
    tv.invalidate_vocabulary()
    PolicyRegistry.reset()


@pytest.fixture
def seeded(pg_store, pg_conn, monkeypatch):
    """PG clone with the province bootstrap published for TENANT (real gazetteer read)."""
    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    gaz.seed_admin_area(pg_conn, TENANT)
    pg_conn.commit()
    gaz.invalidate_gazetteer()
    assert len(gaz.gazetteer_for(TENANT)) >= 30
    return pg_conn


def _score(mode: str, monkeypatch) -> tuple[dict, list[str]]:
    policy = RedactionPolicy(domain=END_USER[0], feature=END_USER[1],
                             use_presidio_ner=(mode == "ner"), ner_required=(mode == "ner"))
    stats: dict = collections.defaultdict(lambda: {"leak": 0, "mask": 0, "kept": 0, "keep": 0})
    problems: list[str] = []
    for case in _cases():
        vocab = tv.TenantVocabulary(TENANT, case["vocabulary"])
        monkeypatch.setattr(tv, "vocabulary_for", lambda _t, v=vocab: v)
        out, _map = Redactor().redact(case["text"], policy, tenant_id=TENANT)
        s = stats[case["category"]]
        for value in case["must_mask"]:
            s["mask"] += 1
            if value in out:
                s["leak"] += 1
                problems.append(f"LEAK {case['id']}: {value!r} in {out!r}")
        for value in case["must_keep"]:
            s["keep"] += 1
            if value in out:
                s["kept"] += 1
    return dict(stats), problems


def _report(mode: str, stats: dict) -> str:
    rows = [f"\nheld-out [{mode}]  category | leaked before→after | kept (floor)"]
    for cat in sorted(stats):
        s = stats[cat]
        before = LEAK_BEFORE[mode].get(cat, (0, s["mask"]))
        rows.append(f"  {cat:27s} | {before[0]}/{before[1]} → {s['leak']}/{s['mask']} | "
                    f"{s['kept']}/{s['keep']} ({KEEP_FLOOR[mode][cat][0]})")
    return "\n".join(rows)


def _assert_gates(mode: str, stats: dict, problems: list[str]) -> None:
    # ``sys.__stdout__`` so the table shows with ``-s -n 0`` (xdist workers swallow it).
    sys.__stdout__.write(_report(mode, stats) + "\n")
    assert not problems, "\n".join(problems)
    assert set(stats) == set(KEEP_FLOOR[mode])
    for cat, (floor, total) in KEEP_FLOOR[mode].items():
        assert stats[cat]["keep"] == total, (cat, stats[cat])
        assert stats[cat]["kept"] >= floor, (mode, cat, stats[cat], floor)


class TestRedactionHeldOut:
    def test_fixture_shape(self):
        cases = _cases()
        assert len(cases) == 120
        assert collections.Counter(c["category"] for c in cases) == {
            "real_pii": 40, "non_pii_in_vocabulary": 25,
            "non_pii_not_in_vocabulary": 25, "hard_mixed": 30}
        for c in cases:
            for value in (*c["must_mask"], *c["must_keep"], *c["vocabulary"]):
                assert value in c["text"], (c["id"], value)

    def test_regex_layer_alone_masks_every_must_mask(self, seeded, monkeypatch):
        _assert_gates("regex", *_score("regex", monkeypatch))

    def test_regex_plus_ner_masks_every_must_mask(self, seeded, monkeypatch):
        if redactor_ner._engine() is None:  # noqa: SLF001 - availability probe
            pytest.skip(f"NER engine unavailable: {redactor_ner.unavailable_reason()}")
        _assert_gates("ner", *_score("ner", monkeypatch))
