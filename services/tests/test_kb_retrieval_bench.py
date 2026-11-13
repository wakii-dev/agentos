"""T-1 — the retrieval BENCHMARK pack is loadable, seedable and MEASURES (R-22).

This is deliberately **not** a gate. `test_kb_golden_synth.py` gates the other
pack (scope protocol 1.0, 0 leaks, recall@5 ≥ 0.9); this file guards the
*instrument* used to measure the wave-2 fixes:

* the pack LOADS — every cross-reference resolves, every shape is in the closed
  vocabulary, every label is an R-22 label;
* it reproduces the SHAPE DISTRIBUTION of the 347 real CI chat turns (the real
  log stays in ``tmp/``, gitignored — only its shape budget is tracked here);
* it holds nothing that looks like real company data;
* it SEEDS into real Postgres through the production ingest path and produces a
  report whose ``by_shape`` block carries per-shape answering AND retrieval
  numbers — the thing stage 1-B freezes as the baseline and stage 5 re-measures.

**Nothing here asserts that today's system passes the benchmark.** Many cases are
expected to fail today; that gap IS the deliverable (spec V-1, V-4, V-5). What is
asserted about the numbers is only that they are *computed and well-formed*, plus
two floors so low that only a broken harness could breach them (a pack that
suddenly answered nothing, or seeded nothing, would otherwise look "green").

    bash tmp/pgtest.sh services/tests/test_kb_retrieval_bench.py -q
"""
from __future__ import annotations

import collections
import re

import pytest
import yaml

from services.runtime.ai.eval import kb_golden_synth as synth
from services.runtime.ai.eval import kb_golden_synth_guard as guardmod
from services.runtime.ai.eval import kb_golden_synth_pack as packmod
from services.runtime.ai.eval import kb_golden_synth_parse as parsemod
from services.runtime.knowledge import doc_quality, text_repair

PACK_DIR = (packmod.DEFAULT_PACK_DIR.parent / "kb_retrieval_bench")

#: Shapes the pack must always cover. A shape silently disappearing would make
#: the per-shape table look better without any fix — the same class of regression
#: ``REQUIRED_KINDS`` guards in the sibling pack.
REQUIRED_SHAPES = packmod.QUESTION_SHAPES

#: Labels that make a FAIR accuracy number possible (rules.md §7.2): refusing a
#: content_gap / out_of_scope / transactional question is correct behaviour, so
#: those turns may never be counted as retrieval defects. All six must exist, or
#: the fairness correction cannot be computed at all.
REQUIRED_LABELS = packmod.CASE_LABELS

#: The pack documents the post-R-8/R-12 publish gate HOLDS, and the reason code
#: each one must carry. An EXACT set, replacing the blanket ``all(status ==
#: "ready")`` this file asserted before the gate existed (handoff
#: ``kb-quality-wave-2-stage-2-2E.md`` §7.3):
#:
#: * an EXTRA held document is a false hold — V-12's "0 hollow-into-ready" has a
#:   mirror obligation, and a gate that holds a good document silently deletes it
#:   from every answer (``hybrid._FILTERS`` requires ``status='ready'``);
#: * a MISSING one means R-8 stopped firing, or that someone "fixed" the fixture
#:   by filling in the appendix instead of letting the gate hold it.
#:
#: ``fs_timesheet_broken`` is deliberately absent: its text IS broken in the
#: fixture, and the pack's parse step repairs it exactly as ``source_parse`` does
#: for a text-layer PDF, so it must come out ``ready``.
EXPECTED_HELD = {"fs_payroll_formula_hollow": "incomplete_attachment_missing"}

#: Retrieval rows whose gold document is one of :data:`EXPECTED_HELD`. Their
#: required outcome is a **MISS**: after R-8 the content really is not in the
#: pool, so "find it" is no longer a meaningful demand — while a HIT would mean a
#: held document reached retrieval, which is the leak R-8 exists to prevent. The
#: rows are kept rather than deleted so that direction stays asserted; the
#: content-missing outcome for the same question is graded in the CASE lane
#: (``gap_payroll_formula`` / ``h_medium_payroll_formula_gap``, both
#: ``kind: content_gap`` expecting a refusal).
#:
#: They do stay in the recall@5 denominator as permanent misses — the fair-
#: accuracy question that raises belongs to the scorer and to V-1, not here
#: (ledger TD-0417).
OUT_OF_POOL_RETRIEVAL_IDS = {"hr_medium_payroll_formula_hollow"}

#: Strings that would mean real company data reached a tracked fixture. Wider than
#: the sibling pack's list because this pack was DERIVED from a real chat log.
FORBIDDEN_IN_FIXTURES = (
    "@fptshop.com.vn", "@fpt.com.vn", "@longchau", "@gmail.com", "@yahoo",
    "fpt.com", "QĐ-2026", "DS bo Q&A", "FPTCare", "nhà thuốc", "MTXT",
)

#: A personal name = a Vietnamese surname followed by a capitalised given name.
#: Bare surnames are NOT a usable probe: "Phạm vi" (scope) and "Trần nhà"
#: (ceiling) are ordinary words that appear in any policy text, and a check that
#: cries wolf on them gets deleted instead of trusted.
_PERSON_NAME_RE = re.compile(
    r"\b(?:Nguyễn|Trần|Phạm|Hoàng|Huỳnh|Đặng|Bùi|Đỗ|Ngô|Dương|Vũ|Võ)"
    r"\s+[A-ZÀ-Ỹ][a-zà-ỹ]+")

#: A real Vietnamese mobile number or a 9–12 digit government id must not appear.
_VN_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)[35789]\d{8}(?!\d)")
_LONG_DIGITS_RE = re.compile(r"(?<![\d.])\d{9,12}(?![\d.])")

#: An email address: the domain must carry a dot, otherwise prose like "recall@5"
#: matches and the check becomes noise.
_CONTACT_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


@pytest.fixture(scope="module")
def pack() -> packmod.Pack:
    return packmod.load_pack(PACK_DIR)


def _held_in(report: dict) -> set[str]:
    """Document keys the ingest run did NOT publish, read off the report.

    ``document_state`` carries the status the publish gate actually wrote, so
    this is measured through the real ``mark_ready`` → ``doc_quality`` path, not
    re-derived from the fixture text.
    """
    return {key for key, state in report["document_state"].items()
            if state["status"] != "ready"}


# ── the instrument itself (no DB) ────────────────────────────────────────────


def test_pack_loads_and_every_cross_reference_resolves(pack: packmod.Pack) -> None:
    """``load_pack`` validates scope / document / shape / label keys and raises on
    a dangling one, so loading at all is the assertion."""
    assert pack.tenants == ("fptshop", "long_chau")
    assert len(pack.documents) >= 30, "a corpus too small to make ranking hard"
    graded = [t for c in pack.cases for t in c.turns if t.expect]
    assert 150 <= len(graded) + len(pack.retrieval) <= 250, (
        f"benchmark size out of band: {len(graded)} graded turns + "
        f"{len(pack.retrieval)} retrieval rows")


def test_pack_covers_every_question_shape_on_both_sides(pack: packmod.Pack) -> None:
    """Every shape is exercised, and all but ``followup`` on BOTH sides.

    ``followup`` has no retrieval rows on purpose: retrieval here is single-shot,
    so follow-up handling can only be measured as a multi-turn conversation.
    """
    case_shapes = {c.shape for c in pack.cases}
    retrieval_shapes = {r.shape for r in pack.retrieval}
    assert set(REQUIRED_SHAPES) - case_shapes == set()
    assert set(REQUIRED_SHAPES) - retrieval_shapes == {"followup"}


def test_pack_covers_every_r22_label(pack: packmod.Pack) -> None:
    labels = collections.Counter(c.kind for c in pack.cases)
    missing = set(REQUIRED_LABELS) - set(labels)
    assert not missing, f"benchmark lost label(s): {sorted(missing)}"
    # The fairness correction is only meaningful with a real control group.
    assert labels["content_gap"] >= 5, labels
    assert labels["answerable"] >= 50, labels


def test_shape_budget_follows_the_real_length_distribution(pack: packmod.Pack) -> None:
    """The five LENGTH buckets keep the real log's ordering.

    Measured on ``tmp/kb-chatlog-2026-10-16/turns.jsonl`` (347 turns): 9–15 words
    150 · 4–8 words 119 · 16–25 words 51 · 26+ words 16 · 1–3 words 11. A pack
    that drifted into mostly short questions would flatter every number, because
    the lexical bar rises with question length.
    """
    counts = collections.Counter(c.shape for c in pack.cases)
    assert counts["medium"] + counts["short"] >= counts["long"] + counts["narrative"]
    assert counts["long"] >= counts["narrative"] >= 3
    assert counts["terse"] >= 3


def test_multi_turn_cases_exist_because_most_real_turns_are_follow_ups(
    pack: packmod.Pack,
) -> None:
    """84.7 % of the 347 real turns sat inside a multi-turn conversation."""
    multi = [c for c in pack.cases if len(c.turns) > 1]
    assert len(multi) >= 6, "a single-turn-only pack cannot measure follow-ups"
    chains = [c for c in pack.cases if c.shape == "cross_topic"]
    assert chains, "the #16 topic-drift chain is the V-5 silent-wrong probe"
    assert any(len(c.turns) >= 3 for c in chains), (
        "feedback #16 is a THREE-turn chain: answer, then 'who is covered', then a "
        "question with no topic word of its own")


def test_the_topic_drift_chain_forbids_the_look_alike_policy(
    pack: packmod.Pack,
) -> None:
    """The point of the #16 chain is a SILENT wrong answer, so the look-alike
    policy's figure and code must be banned from the whole frame — a citation to
    it leaks the wrong source just as badly as prose would."""
    for case in (c for c in pack.cases if c.shape == "cross_topic"):
        for turn in case.turns[1:]:
            banned = set(turn.expect.get("absent_everywhere") or ())
            assert banned, f"{case.id}: a follow-up turn with no leak probe"
            assert any("QD-BENCH-FUEL" in b for b in banned), banned


def test_fixtures_contain_no_real_company_data() -> None:
    """The pack is TRACKED and was DERIVED from a real chat log, so this is the
    check that the derivation stayed at the level of SHAPES."""
    for path in sorted(PACK_DIR.glob("*.yaml")) + [PACK_DIR / "README.md"]:
        body = path.read_text(encoding="utf-8")
        for needle in FORBIDDEN_IN_FIXTURES:
            assert needle not in body, f"{path.name} contains {needle!r}"
        found_name = _PERSON_NAME_RE.search(body)
        assert not found_name, f"{path.name}: personal name {found_name.group(0)!r}"
        assert not _VN_PHONE_RE.search(body), f"{path.name}: phone-shaped number"
        assert not _LONG_DIGITS_RE.search(body), f"{path.name}: id-shaped number"
        for match in _CONTACT_RE.finditer(body):
            assert match.group(0).endswith(".invalid"), (
                f"{path.name}: contact {match.group(0)!r} is not a .invalid address")


def test_unknown_shape_or_label_fails_loud(tmp_path) -> None:
    """A typo in `shape:`/`kind:` must RAISE, not invent a report bucket.

    Red-when-removed proof for the two validations added to ``load_pack``: a
    silently-created bucket would split a shape's numbers in half and look like a
    regression nobody could explain.
    """
    import shutil

    import yaml

    for key, value, needle in (("shape", "no_such_shape", "unknown shape"),
                               ("kind", "no_such_label", "needs kind")):
        work = tmp_path / key
        shutil.copytree(PACK_DIR, work)
        doc = yaml.safe_load((work / "cases.yaml").read_text(encoding="utf-8"))
        doc["cases"][0][key] = value
        (work / "cases.yaml").write_text(
            yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
        with pytest.raises(ValueError, match=needle):
            packmod.load_pack(work)


def test_the_pack_passes_the_same_text_repair_as_a_real_pdf() -> None:
    """R-12 on the pack lane: ``load_pack`` returns PARSED markdown.

    The pack seeds straight into ``ingest_document``, so it never passes
    ``source_parse`` — the one place a text-layer PDF's split syllables are
    rejoined. ``kb_golden_synth_parse.parsed_markdown`` makes the pack model the
    post-R-12 corpus with that same canonical call.

    Asserted in both directions, because "run the repair over the fixtures" is
    only safe if it is a no-op everywhere it should be:

    * it moves EXACTLY ``fs_timesheet_broken`` (so a future fixture whose cell or
      author text the repair would rewrite cannot slip in under cover of R-12 —
      ``.xlsx``/Markdown text must stay byte-for-byte, handoff §2);
    * what ``load_pack`` returns is already repaired (idempotent: 0 joins left),
      so seeding stores text with no broken tokens.
    """
    raw = yaml.safe_load(
        (PACK_DIR / "documents.yaml").read_text(encoding="utf-8"))["documents"]
    moved = {row["key"] for row in raw
             if parsemod.parsed_markdown(row["markdown"]) != row["markdown"]}
    assert moved == {"fs_timesheet_broken"}, moved
    for doc in packmod.load_pack(PACK_DIR).documents:
        result = text_repair.repair_spacing(doc.markdown)
        assert result.joins == 0, f"{doc.key}: {result.joins} joins left after load"
        assert result.text == doc.markdown, f"{doc.key}: parse step is not idempotent"


def test_the_publish_gate_holds_exactly_the_hollow_document(pack: packmod.Pack) -> None:
    """R-8 / R-12 on the pack, measured without a DB.

    ``doc_quality.assess`` is the rule ``mark_ready`` delegates the terminal
    status to, so running it over the loaded pack says exactly which documents
    the corpus will NOT serve — and why. One is held because nothing can mend it
    (its substance was never ingested); the broken one is not, because the parse
    step mended it.
    """
    held = {doc.key: doc_quality.assess(doc.markdown) for doc in pack.documents}
    assert {k: v.error_code for k, v in held.items()
            if v.status != "ready"} == EXPECTED_HELD
    hollow = held["fs_payroll_formula_hollow"]
    assert hollow.status == doc_quality.INCOMPLETE_STATUS and hollow.body_chars < 400
    mended = held["fs_timesheet_broken"]
    assert mended.status == "ready" and mended.broken_ratio == 0.0


@pytest.mark.parametrize("split", ["", "heldout"])
def test_every_gold_needle_is_in_its_document_after_the_parse_step(split: str) -> None:
    """A needle that survives nowhere measures the FIXTURE, not retrieval.

    The DB-backed tests catch this as ``gold_chunk_id is None``, but only after a
    full seed + run; here it is one comparison against the parsed markdown. This
    is the check that was missing when R-12 landed: two needles still read
    ``"ng ày 25"``, a string the repair had just removed from the corpus.
    """
    loaded = packmod.load_pack(PACK_DIR, split=split)
    text = {doc.key: doc.markdown for doc in loaded.documents}
    missing = [(row.id, row.gold_contains) for row in loaded.retrieval
               if row.gold_contains not in text[row.gold_document]]
    assert not missing, f"gold needle not in its document: {missing}"


def test_the_guard_double_covers_the_seam_the_composer_does_not() -> None:
    """Why the CLI used to hang: the guard reaches the model through its OWN
    factory, which ``DeterministicComposer`` does not touch."""
    from services.runtime.ai.guard import engine

    original = engine._llm_service
    with guardmod.AllowGuard():
        assert engine._llm_service is not original
        assert engine._redis() is None
        verdict_text = engine._llm_service().complete().text
        assert '"allow"' in verdict_text
    assert engine._llm_service is original, "the seam must be restored"


# ── the measurement (real Postgres) ──────────────────────────────────────────


def test_the_benchmark_seeds_and_reports_per_shape(pg_conn, capsys) -> None:
    """Seed + run the whole pack ONCE and assert the REPORT is well-formed.

    Deliberately NOT asserted: ``report["passed"]``. The legacy gates in
    ``gate_report`` belong to the other pack (recall@5 ≥ 0.9 on a corpus built to
    be easy); this corpus is built to be HARD, so the CLI exiting non-zero on it
    is the expected state until the wave-2 fixes land.
    """
    report = synth.run_pack(pg_conn, pack_dir=PACK_DIR)
    metrics, by_shape = report["metrics"], report["by_shape"]

    # The instrument ran: documents really went in through the ingest path and
    # every retrieval row really resolved to a chunk.
    assert report["embedding_backend"] == "mock", report["embedding_backend"]
    assert len(report["document_state"]) >= 30
    # EXACT, not "all ready": the publish gate holds the hollow page on purpose
    # (R-8). A different set means either a false hold or a gate that stopped
    # firing — both silent, both invisible to a blanket assertion.
    assert _held_in(report) == set(EXPECTED_HELD), report["document_state"]
    assert metrics["turns"] >= 90 and metrics["retrieval_questions"] >= 100
    misses_without_gold = [r for r in report["retrieval_rows"]
                           if r["gold_chunk_id"] is None]
    assert not misses_without_gold, (
        "a gold needle that is in NO chunk measures the fixture, not retrieval: "
        f"{[r['id'] for r in misses_without_gold]}")

    # Every shape got a bucket, and each bucket's numbers are internally consistent.
    assert set(by_shape) == set(REQUIRED_SHAPES), sorted(by_shape)
    for shape, bucket in by_shape.items():
        assert bucket["turns_passed"] <= bucket["turns"], (shape, bucket)
        assert bucket["retrieval_hits"] <= bucket["retrieval_questions"], (shape, bucket)
        assert bucket["pass_rate"] is not None, f"{shape}: no graded turn"
        if bucket["retrieval_questions"]:
            assert bucket["recall_at_5"] == round(
                bucket["retrieval_hits"] / bucket["retrieval_questions"], 4)
    assert by_shape["followup"]["retrieval_questions"] == 0
    assert set(report["by_kind"]) == set(REQUIRED_LABELS), sorted(report["by_kind"])

    # Floors a BROKEN harness would breach (not product thresholds): if the
    # composer seam or the guard double came undone, nothing would answer at all.
    assert metrics["turns_passed"] >= 20, report["failures"]
    assert metrics["recall_at_5"] >= 0.5, report["retrieval_misses"]
    # ADR-0048 cost property, same as the sibling gate: a refusal decided before
    # the composer must not have spent a model call.
    spent = [r for r in report["turn_rows"]
             if r["llm_called"] and r["verdict"] in ("abstained", "needs_scope")]
    assert not spent, spent

    with capsys.disabled():
        print(f"\n[kb-bench] turns {metrics['turns_passed']}/{metrics['turns']} "
              f"· recall@{synth.RECALL_TOP_N} {metrics['recall_at_5']} "
              f"({metrics['retrieval_hits']}/{metrics['retrieval_questions']})")
        for shape in REQUIRED_SHAPES:
            bucket = by_shape[shape]
            print(f"  {shape:<14} answered {bucket['pass_rate']:<7} "
                  f"recall {bucket['recall_at_5']}")


def test_content_gap_turns_are_not_counted_as_retrieval_defects(pg_conn) -> None:
    """The fair-accuracy correction (rules.md §7.2) is COMPUTABLE from the report.

    The headline "42.7 % answered" from the real log mixes two different things:
    questions the corpus could have answered, and questions whose content nobody
    has written yet. The labels exist to separate them, so this asserts the
    separation can actually be done — and that every ``content_gap`` turn's
    expectation is a refusal, never an answer (a pack that expected answers there
    would reward hallucination).
    """
    pack = packmod.load_pack(PACK_DIR)
    gaps = [c for c in pack.cases if c.kind == "content_gap"]
    for case in gaps:
        for turn in case.turns:
            expected = turn.expect.get("verdict") or ""
            allowed = set(turn.expect.get("verdict_any") or ())
            assert expected in ("abstained", "needs_scope") or allowed <= {
                "abstained", "needs_clarify", "needs_scope"}, (case.id, turn.expect)

    report = synth.run_pack(pg_conn, pack_dir=PACK_DIR)
    answerable = report["by_kind"]["answerable"]
    gap_bucket = report["by_kind"]["content_gap"]
    assert answerable["turns"] + gap_bucket["turns"] <= report["metrics"]["turns"]
    # False refusal, the V-4 number, measured on the answerable group ALONE.
    refusals = [r for r in report["turn_rows"]
                if r["kind"] == "answerable" and r["verdict"] != "answered"]
    false_refusal = round(len(refusals) / max(answerable["turns"], 1), 4)
    assert 0.0 <= false_refusal <= 1.0
    print(f"[kb-bench] false-refusal on answerable: {false_refusal} "
          f"({len(refusals)}/{answerable['turns']})")


# ── the HELD-OUT split (stage 1-A) ───────────────────────────────────────────
# Written by an independent author against the SAME corpus, so it measures
# generalisation rather than the defects `cases.yaml` was written from
# (rules.md §7.3). Asserted here: it loads, it is really independent, and it
# seeds + measures. NOT asserted: any pass rate — that is the measurement, and a
# held-out set the system passes by construction would measure nothing.


@pytest.fixture(scope="module")
def heldout() -> packmod.Pack:
    return packmod.load_pack(PACK_DIR, split="heldout")


def test_heldout_split_loads_against_the_same_world(
    heldout: packmod.Pack, pack: packmod.Pack
) -> None:
    """Same scopes + documents, different questions.

    A held-out set that brought its own corpus would measure a different system,
    so the world is shared and only the case file differs.
    """
    assert [d.key for d in heldout.documents] == [d.key for d in pack.documents]
    assert [s.key for s in heldout.scopes] == [s.key for s in pack.scopes]
    assert 60 <= len(heldout.cases) <= 100, len(heldout.cases)
    assert heldout.retrieval, "a split with no retrieval rows measures half the lane"
    assert set(REQUIRED_SHAPES) - {c.shape for c in heldout.cases} == set()
    assert set(REQUIRED_SHAPES) - {r.shape for r in heldout.retrieval} == {"followup"}
    assert set(REQUIRED_LABELS) - {c.kind for c in heldout.cases} == set()


def test_heldout_split_shares_no_question_with_the_dev_split(
    heldout: packmod.Pack, pack: packmod.Pack
) -> None:
    """Independence, checked mechanically instead of trusted.

    Ids and question text are both disjoint: a copied question would measure
    memorisation of the split it was copied from.
    """

    def questions(p: packmod.Pack) -> set[str]:
        return ({t.question.strip().lower() for c in p.cases for t in c.turns}
                | {r.question.strip().lower() for r in p.retrieval})

    assert {c.id for c in heldout.cases}.isdisjoint({c.id for c in pack.cases})
    assert {r.id for r in heldout.retrieval}.isdisjoint({r.id for r in pack.retrieval})
    shared = questions(heldout) & questions(pack)
    assert not shared, f"question text shared with the dev split: {sorted(shared)}"


def test_heldout_split_seeds_and_measures(pg_conn, capsys) -> None:
    """The split runs end-to-end on real Postgres and every gold needle resolves.

    ``gold_chunk_id is None`` means the needle matches no chunk of its document,
    which would score a free miss and measure the fixture instead of retrieval —
    the one thing about a new split that must fail loudly.
    """
    report = synth.run_pack(pg_conn, pack_dir=PACK_DIR, split="heldout")
    assert report["split"] == "heldout"
    assert report["embedding_backend"] == "mock"
    assert len(report["document_state"]) >= 30
    assert _held_in(report) == set(EXPECTED_HELD), report["document_state"]
    assert report["metrics"]["turns"] >= 60
    assert report["metrics"]["retrieval_questions"] >= 40
    unresolved = [r["id"] for r in report["retrieval_rows"] if r["gold_chunk_id"] is None]
    assert not unresolved, f"gold needle in no chunk: {unresolved}"
    # R-8 end-to-end: a HELD document is out of the pool, so its rows must miss —
    # and nothing else may be a permanent miss for that reason. A hit here would
    # mean retrieval served a document the gate took offline.
    out_of_pool = {r["id"] for r in report["retrieval_rows"]
                   if r["gold_document"] in EXPECTED_HELD}
    assert out_of_pool == OUT_OF_POOL_RETRIEVAL_IDS, out_of_pool
    served = [r["id"] for r in report["retrieval_rows"]
              if r["id"] in out_of_pool and r["hit"]]
    assert not served, f"held document reached retrieval: {served}"
    assert set(report["by_shape"]) == set(REQUIRED_SHAPES), sorted(report["by_shape"])
    assert report["by_shape"]["followup"]["retrieval_questions"] == 0

    with capsys.disabled():
        metrics = report["metrics"]
        print(f"\n[kb-bench/heldout] turns {metrics['turns_passed']}/{metrics['turns']} "
              f"· recall@{synth.RECALL_TOP_N} {metrics['recall_at_5']} "
              f"({metrics['retrieval_hits']}/{metrics['retrieval_questions']})")
        for shape in REQUIRED_SHAPES:
            bucket = report["by_shape"][shape]
            print(f"  {shape:<14} answered {bucket['pass_rate']:<7} "
                  f"recall {bucket['recall_at_5']}")


def test_an_unknown_split_fails_loud_instead_of_reading_another_file() -> None:
    """``--split`` is user input that becomes a path (rules.md §6.5)."""
    for bad in ("../../../etc/passwd", "Cases", "held out"):
        with pytest.raises(ValueError, match="invalid pack split"):
            packmod.load_pack(PACK_DIR, split=bad)
    with pytest.raises(FileNotFoundError):
        packmod.load_pack(PACK_DIR, split="no-such-split")
