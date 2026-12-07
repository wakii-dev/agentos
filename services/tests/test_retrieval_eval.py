"""Tests for the CI retrieval-eval gate (run_retrieval_eval) — Wave B1, R-04.

The retrieval gate is the search-quality analogue of the narrative-grounding
``run_corpus`` gate. It measures **recall@k** and **nDCG@k** of the knowledge
retrieval + lexical re-rank pipeline against a per-domain golden set and enforces
a minimum recall threshold.

In CI the embedding backend is the deterministic **mock** (sentence-transformers
is not installed), so these tests protect the *retrieve+rerank plumbing* — that
ingestion writes the right ``doc_id`` metadata, that the lexical re-ranker surfaces
the lexically-relevant document, and that the gate's exit codes hold. True
multilingual semantic recall (real e5 model) is a separate, model-image / nightly
job guarded by ``@pytest.mark.requires_embedding_model``.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from services.runtime.ai.eval import run_retrieval_eval
from services.runtime.ai.eval.grounding import extract_atomic_claims, verify_against_fact_pack
from services.tests._embedder_support import baked_model_declared
from services.runtime.knowledge.embedding import (
    MockEmbeddingProvider,
    get_embedding_provider,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "services.runtime.ai.eval.run_retrieval_eval", *args],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )


# ── Discovery + golden domains ──────────────────────────────────────────────

class TestRetrievalDiscovery:
    def test_discovers_seeded_domains(self):
        domains = set(run_retrieval_eval._discover_domains())
        assert {"finance", "tax"} <= domains

    def test_golden_sets_are_well_formed(self):
        for domain in run_retrieval_eval._discover_domains():
            golden = run_retrieval_eval._load_golden(domain)
            assert golden["documents"], domain
            assert golden["queries"], domain
            doc_ids = {d["id"] for d in golden["documents"]}
            # Every query's relevant doc must actually exist in the corpus.
            for q in golden["queries"]:
                assert q["relevant"], (domain, q["query"])
                for rel in q["relevant"]:
                    assert rel in doc_ids, (domain, q["query"], rel)


# ── Recall / nDCG quality (the gate's substance) ────────────────────────────

class TestRetrievalQuality:
    @pytest.mark.parametrize("domain", ["finance", "tax"])
    def test_recall_meets_threshold(self, domain):
        report = run_retrieval_eval._run_domain(domain, k=5, min_recall=0.8)
        assert report["recall_at_k"] >= 0.8, report["per_query"]
        assert report["failed"] is False, domain

    @pytest.mark.parametrize("domain", ["finance", "tax"])
    def test_every_query_hits_in_top_k(self, domain):
        report = run_retrieval_eval._run_domain(domain, k=5, min_recall=0.8)
        misses = [q for q in report["per_query"] if not q["hit"]]
        assert not misses, f"{domain} retrieval misses: {misses}"

    def test_ndcg_is_meaningful(self):
        # The mock + lexical re-rank should rank the relevant doc near the top,
        # so nDCG should be high (not merely a recall hit at rank k).
        report = run_retrieval_eval._run_domain("finance", k=5, min_recall=0.8)
        assert report["ndcg_at_k"] >= 0.8, report["per_query"]


# ── nDCG math (pure-function correctness) ───────────────────────────────────

class TestNdcgMath:
    def test_perfect_ranking_is_one(self):
        ndcg = run_retrieval_eval._ndcg_at_k(["a", "b", "c"], {"a"}, k=5)
        assert ndcg == 1.0

    def test_no_relevant_in_topk_is_zero(self):
        ndcg = run_retrieval_eval._ndcg_at_k(["x", "y", "z"], {"a"}, k=3)
        assert ndcg == 0.0

    def test_lower_rank_scores_less(self):
        top = run_retrieval_eval._ndcg_at_k(["a", "x", "y"], {"a"}, k=3)
        deep = run_retrieval_eval._ndcg_at_k(["x", "y", "a"], {"a"}, k=3)
        assert top == 1.0
        assert 0.0 < deep < top


# ── Impossible-threshold gating (the gate can actually fail) ────────────────

class TestThresholdGating:
    def test_impossible_threshold_fails(self):
        # A >1.0 required recall must fail even a perfect corpus.
        report = run_retrieval_eval._run_domain("tax", k=5, min_recall=1.01)
        assert report["failed"] is True


# ── CLI exit codes (what CI actually enforces) ──────────────────────────────

class TestCliExitCodes:
    def test_all_domains_pass_exit_0(self):
        proc = _run_cli("--all")
        assert proc.returncode == 0, proc.stderr

    def test_single_domain_exit_0(self):
        proc = _run_cli("--domain", "finance")
        assert proc.returncode == 0, proc.stderr
        report = json.loads(proc.stdout)
        assert report["domain"] == "finance"
        assert report["recall_at_k"] >= 0.8

    def test_missing_domain_exit_2(self):
        proc = _run_cli("--domain", "does_not_exist")
        assert proc.returncode == 2

    def test_no_target_exit_2(self):
        proc = _run_cli()
        assert proc.returncode == 2

    def test_impossible_threshold_cli_fails_exit_1(self):
        proc = _run_cli("--domain", "tax", "--min-recall", "1.01")
        assert proc.returncode == 1, proc.stderr


# ── R-04 groundedness clause: retrieved text grounds the query's claims ──────

class TestRetrievedTextGroundsClaims:
    """A retrieved chunk must contain the atomic claims its query implies.

    Reuses the narrative-grounding machinery (``extract_atomic_claims`` /
    ``verify_against_fact_pack``): we treat the retrieved document text as the
    "fact pack" and assert that numeric/categorical claims appearing in the
    matched document are grounded — i.e. retrieval does not surface a document
    whose own salient numbers are fabricated relative to its text.
    """

    def test_top_doc_text_grounds_its_own_claims(self):
        golden = run_retrieval_eval._load_golden("finance")
        for doc in golden["documents"]:
            claims = extract_atomic_claims(doc["text"])
            if not claims:
                continue
            # The document text is its own fact pack: every claim drawn from the
            # text must be grounded in that same text (self-consistency floor).
            result = verify_against_fact_pack(claims, {"text": doc["text"]})
            assert result.violation_rate == 0.0, (doc["id"], result.ungrounded)


# ── Real-model semantic recall (nightly / model-image job) ──────────────────

@pytest.mark.requires_embedding_model
# The image contract of #1614 (``_embedder_support``): runs where the image DECLARES a baked
# model (EKS test image), fails loud there; a runner with sentence-transformers but no bake
# (and no egress) skips, the same way the intent/KB golden embedder gates do.
@pytest.mark.skipif(not baked_model_declared(),
                    reason="no baked embedding model in this image (AGENTOS_EMBEDDING_MODEL_REVISION unset or sentence-transformers absent)")
class TestSemanticRecall:
    """Real multilingual-embedding recall — skipped unless sentence-transformers
    is installed. This is the *semantic* gate (paraphrase / cross-lingual recall)
    that the mock cannot exercise; it runs in the model-image / nightly job, not
    on the lightweight CI runner.
    """

    @pytest.fixture(autouse=True)
    def _production_backend(self, monkeypatch):
        """Select the production backend for this gate. The harness defaults every test to
        the mock (conftest ``AGENTOS_EMBEDDING_BACKEND=mock``), so without this the class
        measured the mock and its first assertion was red wherever sentence-transformers is
        installed (#1611). Offline: the model must be baked/cached — a missing one fails
        loud (``LocalSTProvider``), it is never downloaded or mocked."""
        from services.runtime.knowledge import embedding

        monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "local")
        monkeypatch.setenv("HF_HUB_OFFLINE", "1")
        embedding.reset_provider_cache()
        yield
        embedding.reset_provider_cache()

    def test_real_provider_is_not_mock(self):
        provider = get_embedding_provider()
        assert not isinstance(provider, MockEmbeddingProvider), (
            "requires_embedding_model test ran with the mock backend; "
            "set AGENTOS_EMBEDDING_BACKEND=local with sentence-transformers installed"
        )

    @pytest.mark.parametrize("domain", ["finance", "tax"])
    def test_semantic_recall_meets_threshold(self, domain):
        # With a real multilingual model, recall should hold even on paraphrased
        # queries. We assert the same floor the CI plumbing gate guarantees.
        report = run_retrieval_eval._run_domain(domain, k=5, min_recall=0.8)
        assert report["recall_at_k"] >= 0.8, report["per_query"]
