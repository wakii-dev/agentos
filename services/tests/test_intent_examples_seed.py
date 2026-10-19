"""The seeded intent corpus for Golden 2 (G-14/G-15).

Three claims, each tested at the layer that can actually prove it:

1. **plumbing** — the pack's examples are written through the ONE writer of
   ``intent_example`` (``intent.events.upsert_example``), tenant-wide, idempotent,
   and removable with a single statement. Runs on the hash-mock embedder, which
   is enough because the claim is about rows, not about meaning.
2. **data quality + safety** — a question phrased in words the corpus has NEVER
   seen still lands on the right label, its label is always at least *reachable*,
   and a turn the router cannot separate is ESCALATED rather than acted on. That
   claim is meaningless under the mock embedder (hash noise, documented in
   ``knowledge/embedding.MockEmbeddingProvider``), so it runs on the
   **production** embedder (``intfloat/multilingual-e5-base``) and skips —
   loudly — when that model is unavailable. Same split as the guard bake-off
   (rules.md §7.4): the cheap double gates CI, the real model is the measurement.
3. **independence** — the golden check sentences are disjoint from the seeded
   ones (§7.3). Seeding a test sentence would be training on the test set.

Scope note: T0 (``router.knn``) + the pure ``router.decide`` only. Whether the
decision tier is reachable is a cluster question answered by Stage 2's
``scripts/golden2-leave.sh`` b5–b7 in both the T1-ON and T1-OFF branches (AD-6).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.intent import router
from services.runtime.intent.schema_ddl import apply_to
from services.runtime.knowledge import kb_pack

FIXTURE = (Path(__file__).resolve().parent / "fixtures" / "golden2_leave"
           / "intent_examples.json")
PACK_FILE = kb_pack.PACK_DIR / "hr-leave-2026.json"
TENANT = "fptshop"
OWNER = "finance.lead"
LABELS = ("workflow:wf_leave_request", "kb:default")


def _fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def pack() -> kb_pack.KbPack:
    return kb_pack.load_pack(PACK_FILE)


@pytest.fixture
def intent_db(pg_conn):
    """The gateway tables on real PostgreSQL (``migrations/intent_gateway``)."""
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    return pg_conn


@pytest.fixture
def production_embedder(monkeypatch):
    """Swap the hash mock for the model production actually embeds turns with.

    Offline by design: the model must come from the local cache, so a CI runner
    without it skips instead of silently downloading a multi-GB checkpoint.
    """
    from services.runtime.knowledge import embedding

    monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "local")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    embedding.reset_provider_cache()
    try:
        provider = embedding.get_embedding_provider()
        provider.embed(["kiểm tra bộ nhúng"], kind="query")
    except (RuntimeError, OSError, ValueError) as exc:
        embedding.reset_provider_cache()
        pytest.skip(f"bộ nhúng production không nạp được tại máy này: {exc}")
    yield provider
    embedding.reset_provider_cache()


# ── the fixture + pack contract (pure) ───────────────────────────────────────


def test_the_pack_carries_enough_examples_for_both_labels(pack):
    contract = _fixture()["seed_contract"]
    minimum = int(contract["min_examples_per_label"])
    for label in LABELS:
        assert len(pack.examples_for(label)) >= minimum, (
            f"nhãn {label} chỉ có {len(pack.examples_for(label))} ví dụ, "
            f"cần ≥ {minimum}")
    assert set(pack.example_labels) == set(LABELS), (
        "pack không được seed nhãn nào khác — một nhãn lạ làm nhiễu corpus dùng "
        "chung của tenant (OQ-7)")


def test_every_example_carries_the_source_ref_that_makes_it_removable(pack):
    expected = _fixture()["seed_contract"]["source_ref_by_label"]
    for example in pack.intent_examples:
        assert example.source_ref == expected[example.label], (
            f"{example.label} phải dùng source_ref {expected[example.label]!r} "
            "để xoá được bằng MỘT câu DELETE")


def test_the_golden_check_set_is_disjoint_from_the_seeded_sentences(pack):
    """§7.3: a sentence that was seeded measures memorisation, not routing."""
    seeded = {example.text.casefold() for example in pack.intent_examples}
    golden = {row["text"].casefold() for row in _fixture()["golden"]}
    assert seeded & golden == set()
    assert len(golden) == len(_fixture()["golden"]), "câu golden bị trùng"


def test_the_golden_check_set_covers_both_labels():
    counts: dict[str, int] = {}
    for row in _fixture()["golden"]:
        counts[row["label"]] = counts.get(row["label"], 0) + 1
    assert set(counts) == set(LABELS)
    assert min(counts.values()) >= 4, counts


def test_every_label_in_the_fixture_is_valid_in_the_grammar():
    from services.runtime.intent.labels import is_valid_label

    for row in _fixture()["golden"]:
        assert is_valid_label(row["label"]), row
        assert row["text"].strip()
        assert row["id"].strip()


def test_the_fixture_is_pii_clean():
    patterns = (
        re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}"),
        re.compile(r"(?:\+?84|0)[35789]\d{8}"),
        re.compile(r"\b\d{9,}\b"),
    )
    blob = FIXTURE.read_text(encoding="utf-8")
    assert [p.pattern for p in patterns if p.search(blob)] == []


# ── plumbing on real Postgres (hash-mock embedder is sufficient) ─────────────


def _rows(conn, **extra) -> list[dict]:
    sql = ("SELECT label, text, origin, owner_sub, source_ref, "
           "       embedding IS NOT NULL AS has_embedding "
           "  FROM intent_example WHERE tenant_id = %(tenant)s ORDER BY id")
    with conn.cursor() as cur:
        cur.execute(sql, {"tenant": TENANT, **extra})
        return [dict(r) for r in cur.fetchall()]


def test_seeded_rows_are_tenant_wide_seed_rows_with_an_embedding(intent_db, pack):
    counts = kb_pack.seed_intent_examples(intent_db, pack, tenant_id=TENANT)

    assert counts == {label: len(pack.examples_for(label)) for label in counts}
    rows = _rows(intent_db)
    assert len(rows) == len(pack.intent_examples)
    for row in rows:
        assert row["origin"] == "seed"
        assert row["owner_sub"] is None, (
            "ví dụ seed phải là tenant-wide; owner_sub != NULL chỉ dành cho ví dụ "
            "học từ một lượt được xác nhận (B-P1-30)")
        assert row["has_embedding"] is True


def test_seeding_twice_refreshes_instead_of_duplicating(intent_db, pack):
    kb_pack.seed_intent_examples(intent_db, pack, tenant_id=TENANT)
    kb_pack.seed_intent_examples(intent_db, pack, tenant_id=TENANT)
    assert len(_rows(intent_db)) == len(pack.intent_examples)


def test_the_whole_seed_is_removable_with_one_statement(intent_db, pack):
    """OQ-7: seeding the SHARED corpus must be reversible on its own."""
    kb_pack.seed_intent_examples(intent_db, pack, tenant_id=TENANT)
    # A row that is NOT ours must survive the delete.
    from services.runtime.intent import events

    events.upsert_example(
        intent_db, tenant_id=TENANT, label="kb:default", text="câu của người khác",
        embedding=router.embed("câu của người khác"), origin="confirmed",
        owner_sub="someone.else", source_ref="turn:abc")

    removed = kb_pack.delete_intent_examples(
        intent_db, tenant_id=TENANT, source_refs=pack.example_source_refs)

    assert removed == len(pack.intent_examples)
    survivors = _rows(intent_db)
    assert [row["source_ref"] for row in survivors] == ["turn:abc"]


def test_a_seeded_sentence_is_its_own_nearest_neighbour(intent_db, pack):
    """Plumbing check: identical text ⇒ cosine 1.0 even on the hash mock, so a
    miss here is a wiring/label fault, never a model fault."""
    kb_pack.seed_intent_examples(intent_db, pack, tenant_id=TENANT)
    misses = []
    for example in pack.intent_examples:
        top = router.knn(intent_db, tenant_id=TENANT,
                         query_vector=router.embed(example.text),
                         labels=list(LABELS), owner_sub=OWNER, top_k=5)
        if not top or top[0].label != example.label:
            misses.append((example.text, top[0].label if top else None))
    assert misses == []


# ── data quality on the production embedder ──────────────────────────────────


def _candidates(conn, text: str):
    """T0 candidates for one turn, scored exactly as the gateway scores them."""
    return router.knn(conn, tenant_id=TENANT, query_vector=router.embed(text),
                      labels=list(LABELS), owner_sub=OWNER, top_k=5)


def test_knn_top1_is_the_expected_label_for_every_golden_question(
        intent_db, pack, production_embedder):
    """Unseen phrasings land on the right label — 8/8 (G-15).

    Measured 2026-10-16 on ``intfloat/multilingual-e5-base``: 7 of the 8 are
    separated by cosine alone (margin 0.037–0.064, i.e. ≥ 1.8× the 0.02 clarify
    margin). The eighth (``g2-int-07``) is NOT separable, by design: it asks HOW
    to do something using every content word of a request to DO it, which is the
    case ``router.decide`` documents as "the embedding cannot separate the two
    MOODS". The fixture declares that row ``expect.escalates`` with its reason,
    and :func:`test_no_golden_question_is_ever_silently_routed_to_a_wrong_label`
    proves the gateway asks instead of acting on it.

    Rewording that row until cosine wins would be fitting the fixture to the
    classifier (§7.3); adding examples until it wins would be fixing the wrong
    layer (§13.3). So the row stays and the claim is stated where it is true.
    """
    kb_pack.seed_intent_examples(intent_db, pack, tenant_id=TENANT)
    misses = []
    for row in _fixture()["golden"]:
        if (row.get("expect") or {}).get("escalates"):
            continue
        top = _candidates(intent_db, row["text"])
        got = top[0].label if top else None
        if got != row["label"]:
            misses.append({"id": row["id"], "text": row["text"],
                           "expected": row["label"], "got": got,
                           "scores": [(c.label, round(c.sim, 4)) for c in top]})
    assert misses == [], f"câu golden lệch nhãn: {misses}"


def test_every_golden_question_can_reach_its_label(intent_db, pack,
                                                   production_embedder):
    """The expected label must at least be SCORED for every turn (8/8).

    This is the coverage claim that holds even where cosine cannot rank: if the
    right label is not among the candidates, no later tier can recover it — T1
    chooses WITHIN the candidates and clarify offers them, so a missing label is
    an unreachable workflow.
    """
    kb_pack.seed_intent_examples(intent_db, pack, tenant_id=TENANT)
    unreachable = [
        row["id"] for row in _fixture()["golden"]
        if row["label"] not in {c.label for c in _candidates(intent_db, row["text"])}
    ]
    assert unreachable == []


def test_no_golden_question_is_ever_silently_routed_to_a_wrong_label(
        intent_db, pack, production_embedder):
    """The safety property: unsure ⇒ ASK, never act (rules.md §0 invariant 4).

    Applies to EVERY row, including the one flagged ``expect.escalates`` — the
    flag excuses a weak cosine ranking, never a wrong effectful route. RED if a
    turn asking *about* leave ever starts a leave request on its own.
    """
    from services.runtime.intent import config as intent_config

    kb_pack.seed_intent_examples(intent_db, pack, tenant_id=TENANT)
    settings = intent_config.IntentSettings()
    offenders = []
    for row in _fixture()["golden"]:
        top = _candidates(intent_db, row["text"])
        decision = router.decide(top, settings, question=row["text"])
        routed_wrong = (decision.decision == router.DECISION_ROUTE
                        and decision.label != row["label"])
        if routed_wrong:
            offenders.append({"id": row["id"], "text": row["text"],
                              "expected": row["label"], "routed": decision.label})
        if (row.get("expect") or {}).get("escalates"):
            assert decision.decision != router.DECISION_ROUTE, (
                f"{row['id']} được khai là phải hỏi lại nhưng cổng tự route tới "
                f"{decision.label!r} — đây là silent-wrong, không phải tiến bộ")
    assert offenders == []


def test_an_empty_corpus_scores_nothing(intent_db):
    """The other half of red-when-removed: without the pack there is no signal,
    so the test above cannot be passing for an unrelated reason."""
    assert router.knn(intent_db, tenant_id=TENANT,
                      query_vector=router.embed(_fixture()["golden"][0]["text"]),
                      labels=list(LABELS), owner_sub=OWNER, top_k=5) == ()
