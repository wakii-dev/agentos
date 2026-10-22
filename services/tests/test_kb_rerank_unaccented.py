"""Unaccented questions reach the reranker in the corpus's script (R-6, T-5).

Spec: ``docs/specs/kb-harness-hardening.html`` R-6 (slice 1-F), evidence row G5(b).

**The failure this pins.** 3.2 % of the real question log is typed without tone
marks (``services/tests/fixtures/kb_retrieval_bench/cases.yaml``, shape
``no_diacritics``) while the corpus is written WITH them. The lexical leg survives
that for free — its tsvector and its query both pass through ``kb_unaccent`` — so
the chunk that answers is still RETRIEVED; the semantic tier then re-scores the
pool with a ``(question, passage)`` pair whose two halves are in different scripts
and ranks it badly, which is how a question that "works" ends in a refusal.

What this suite proves, in order:

1. An unaccented question is sent folded **on both sides**; an accented one is sent
   byte-identical (the fold is a recovery, never a default — folding is lossy in
   Vietnamese: "tăng"/"tặng" → "tang").
2. The accented and unaccented wordings of the same question land on the **same
   top-1**, which is the R-6 acceptance test.
3. The **displayed/cited text is never folded** — only the request payload is.
4. The folded path is observable (``agentos_kb_rerank_query_fold_total``), with a
   closed label.

**Why a hand-written diacritic-sensitive fake and not the repo's ``mock``
backend.** :class:`rerank.MockRerankProvider` folds internally (its
``_content_tokens`` runs the same ``_ascii_fold``), so it scores an unaccented
question against accented text perfectly well and would stay green with R-6
reverted — it cannot see the bug. :class:`_ExactScriptProvider` below stands in for
what a real cross-encoder actually does: tokenize the two strings as given. That
property is asserted directly (``test_the_repo_mock_cannot_show_this_bug``) so the
fake's purpose cannot be mistaken later.

No model, no network, no DB. Ported from v2 ``frt-aix-bo`` @ ``a51e47ba`` by spec
``kb-v2-port`` T-8; the ``hybrid._fuse`` insertion-point trace stays with the retrieval
merge (T-6), which owns ``hybrid``.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import rerank

# ── Fixture texts: the benchmark's own failure shape ─────────────────────────
#: The same question in the two scripts an employee may type it in.
QUESTION_ACCENTED = "nghỉ phép năm được bao nhiêu ngày"
QUESTION_UNACCENTED = "nghi phep nam duoc bao nhieu ngay"

#: The passage that answers, as the corpus holds it (with diacritics).
ANSWER_TEXT = ("Chế độ nghỉ phép năm nhân viên được nghỉ phép năm 12 ngày "
               "mỗi năm")
#: A same-tenant look-alike that shares nothing with the question.
DECOY_TEXT = "Quy định đồng phục nhân viên shop mặc đồng phục theo mẫu"

_PUNCTUATION = ".,;:()"


@pytest.fixture(autouse=True)
def _rerank_env(monkeypatch):
    """Start from the production default (tier OFF) and a cold provider cache."""
    for key in ("AGENTOS_RERANK_BACKEND", "AGENTOS_RERANK_BASE_URL",
                "AGENTOS_RERANK_MODEL", "AGENTOS_RERANK_TOP_K",
                "AGENTOS_RERANK_TIMEOUT_S", "AGENTOS_RERANK_MAX_DOC_CHARS"):
        monkeypatch.delenv(key, raising=False)
    rerank.reset_provider_cache()
    yield
    rerank.reset_provider_cache()


class _Recorder:
    """Captures the exact ``(query, passages)`` handed to the wire."""

    backend, model_id = "tei", "recorder"

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str]]] = []

    def score(self, query: str, passages: list[str]) -> list[float]:
        self.calls.append((query, list(passages)))
        return [0.0] * len(passages)


class _ExactScriptProvider:
    """Share of the question's tokens a passage repeats — **as given**.

    Deliberately diacritic-SENSITIVE: tokens are compared after lower-casing and
    punctuation trimming only, never folded. That is the property of a real
    cross-encoder's tokenizer that R-6 exists for — "nghi" and "nghỉ" are two
    different tokens — and it is what makes the tests below red when the fold is
    reverted.
    """

    backend, model_id = "vllm", "exact-script-fake"

    @staticmethod
    def _tokens(text: str) -> set[str]:
        return {t.strip(_PUNCTUATION) for t in text.lower().split()
                if t.strip(_PUNCTUATION)}

    def score(self, query: str, passages: list[str]) -> list[float]:
        wanted = self._tokens(query)
        if not wanted:
            return [0.0] * len(passages)
        return [len(wanted & self._tokens(p)) / len(wanted) for p in passages]


def _hits(*, section_path: str = "") -> list[dict]:
    """A two-candidate pool with the DECOY fused first (the shape that fails)."""
    return [{"chunk_id": 1, "text": DECOY_TEXT, "section_path": section_path},
            {"chunk_id": 2, "text": ANSWER_TEXT, "section_path": section_path}]


def _fold_count(mode: str) -> float:
    """Current ``agentos_kb_rerank_query_fold_total{mode=…}`` sample."""
    return rerank.RERANK_QUERY_FOLD.labels(mode=mode)._value.get()


class TestThePayloadSentToTheReranker:
    """R-6: fold both sides for an unaccented question, nothing otherwise.

    The query is redacted before the fold (T-22, ``rerank._redacted``); that step is
    pinned in ``test_kb_rerank.py::TestTheQueryLeavesRedacted``. Here it is the
    identity, so a title-case question ("Nghỉ Phép Năm", which the name heuristic
    masks) still exercises the FOLD rule it was written for.
    """

    @pytest.fixture(autouse=True)
    def _identity_redaction(self, monkeypatch):
        monkeypatch.setattr(rerank, "_redacted", lambda text: text)

    def test_an_unaccented_question_is_sent_folded_with_its_passages(
            self, monkeypatch):
        recorder = _Recorder()
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: recorder)
        rerank.rerank_hits(_hits(section_path="Chương II > Điều 7"),
                           query_text=QUESTION_UNACCENTED)
        query, passages = recorder.calls[0]
        assert query == "nghi phep nam duoc bao nhieu ngay"
        # Both the section label and the body of each passage are folded, so the
        # pair the model scores is entirely in one script.
        assert passages == [
            "chuong ii > dieu 7\nquy dinh dong phuc nhan vien shop mac dong "
            "phuc theo mau",
            "chuong ii > dieu 7\nche do nghi phep nam nhan vien duoc nghi phep "
            "nam 12 ngay moi nam",
        ]

    def test_an_accented_question_is_sent_byte_identical(self, monkeypatch):
        """The fold is a recovery for a script mismatch, never a default: folding
        an accented question would collapse distinct words onto one syllable."""
        recorder = _Recorder()
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: recorder)
        rerank.rerank_hits(_hits(), query_text=QUESTION_ACCENTED)
        query, passages = recorder.calls[0]
        assert query == QUESTION_ACCENTED
        assert passages == [DECOY_TEXT, ANSWER_TEXT]

    @pytest.mark.parametrize("question", [
        "đăng ký nghỉ phép",      # tone marks + đ
        "đi lam som co duoc khong",  # PARTIALLY accented: one đ, nothing else
        "Nghỉ Phép Năm",          # mixed case, accented
    ])
    def test_a_question_carrying_any_vietnamese_mark_is_sent_as_typed(
            self, monkeypatch, question):
        """``đ`` counts: typing it requires a Vietnamese keyboard, so the marks the
        user DID type are signal. R-6 is scoped to "chỉ khi câu hỏi không dấu"."""
        recorder = _Recorder()
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: recorder)
        rerank.rerank_hits(_hits(), query_text=question)
        query, passages = recorder.calls[0]
        assert query == question
        assert passages == [DECOY_TEXT, ANSWER_TEXT]

    def test_an_ascii_question_with_uppercase_is_still_unaccented(self, monkeypatch):
        recorder = _Recorder()
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: recorder)
        rerank.rerank_hits(_hits(), query_text="NGHI PHEP NAM")
        assert recorder.calls[0][0] == "nghi phep nam"

    def test_the_char_cap_still_bounds_the_folded_payload(self, monkeypatch):
        """Folding runs AFTER the cost cap, so it can only shrink what was bounded."""
        recorder = _Recorder()
        monkeypatch.setenv("AGENTOS_RERANK_MAX_DOC_CHARS", "30")
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: recorder)
        rerank.rerank_hits(_hits(), query_text=QUESTION_UNACCENTED)
        assert all(len(p) <= 30 for p in recorder.calls[0][1])


class TestTheSameQuestionInBothScripts:
    """The R-6 acceptance test: same meaning ⇒ same top-1."""

    def test_both_wordings_rank_the_answering_passage_first(self, monkeypatch):
        """RED when the fold is reverted: with the pair left in two scripts the
        provider scores every candidate 0.0, the stable sort keeps the fused order
        and the DECOY (fused rank 1) stays top-1."""
        monkeypatch.setattr(rerank, "get_rerank_provider",
                            lambda: _ExactScriptProvider())
        tops = []
        for question in (QUESTION_ACCENTED, QUESTION_UNACCENTED):
            out = rerank.rerank_hits(_hits(), query_text=question)
            tops.append(out[0]["chunk_id"])
        assert tops == [2, 2], "both scripts must put the answering chunk first"

    def test_the_fake_really_is_diacritic_sensitive(self):
        """The control that makes the two tests above meaningful: without folding,
        an unaccented question scores the accented answer at zero."""
        provider = _ExactScriptProvider()
        assert provider.score(QUESTION_ACCENTED, [ANSWER_TEXT])[0] > 0
        assert provider.score(QUESTION_UNACCENTED, [ANSWER_TEXT]) == [0.0]

    def test_the_repo_mock_cannot_show_this_bug(self):
        """Why this suite does not use ``AGENTOS_RERANK_BACKEND=mock``: the proxy
        folds internally, so it is blind to the script mismatch R-6 fixes."""
        mock = rerank.MockRerankProvider()
        assert mock.score(QUESTION_UNACCENTED, [ANSWER_TEXT]) == mock.score(
            QUESTION_ACCENTED, [ANSWER_TEXT])


class TestTheCitedTextIsNeverFolded:
    """The fold is a request-payload concern only."""

    def test_the_hits_keep_their_diacritics_after_a_folded_rerank(self, monkeypatch):
        monkeypatch.setattr(rerank, "get_rerank_provider",
                            lambda: _ExactScriptProvider())
        pool = _hits(section_path="Chương II > Điều 7")
        out = rerank.rerank_hits(pool, query_text=QUESTION_UNACCENTED)
        by_id = {h["chunk_id"]: h for h in out}
        assert by_id[2]["text"] == ANSWER_TEXT
        assert by_id[1]["text"] == DECOY_TEXT
        assert by_id[2]["section_path"] == "Chương II > Điều 7"

    def test_the_tier_adds_only_its_two_own_keys(self, monkeypatch):
        """A folded turn must be indistinguishable from an accented one downstream
        (``citations.py`` / the answer composer read these dicts)."""
        monkeypatch.setattr(rerank, "get_rerank_provider",
                            lambda: _ExactScriptProvider())
        before = set(_hits()[0])
        out = rerank.rerank_hits(_hits(), query_text=QUESTION_UNACCENTED)
        assert set(out[0]) - before == {rerank.SCORE_KEY, rerank.RANK_KEY}


class TestTheFoldMetric:
    """Observability: how much traffic is typed without diacritics."""

    def test_a_folded_payload_is_counted(self, monkeypatch):
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: _Recorder())
        before = _fold_count("folded")
        rerank.rerank_hits(_hits(), query_text=QUESTION_UNACCENTED)
        assert _fold_count("folded") == before + 1

    def test_an_as_typed_payload_is_counted_separately(self, monkeypatch):
        """Both modes are counted, so the share of unaccented traffic is readable."""
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: _Recorder())
        before_typed, before_folded = _fold_count("as_typed"), _fold_count("folded")
        rerank.rerank_hits(_hits(), query_text=QUESTION_ACCENTED)
        assert _fold_count("as_typed") == before_typed + 1
        assert _fold_count("folded") == before_folded

    def test_a_turn_that_never_reaches_the_wire_is_not_counted(self, monkeypatch):
        """The tier being OFF is not "a question we chose not to fold"."""
        before = _fold_count("folded") + _fold_count("as_typed")
        rerank.rerank_hits(_hits(), query_text=QUESTION_UNACCENTED)  # backend off
        assert _fold_count("folded") + _fold_count("as_typed") == before

    def test_the_exported_sample_name_is_the_one_a_dashboard_queries(
            self, monkeypatch):
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: _Recorder())
        rerank.rerank_hits(_hits(), query_text=QUESTION_UNACCENTED)
        exported = {sample.name
                    for family in rerank.RERANK_QUERY_FOLD.collect()
                    for sample in family.samples}
        assert "agentos_kb_rerank_query_fold_total" in exported

    def test_the_mode_label_is_a_closed_two_value_set(self, monkeypatch):
        """Never the query text or a per-question value (rules §6.7)."""
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: _Recorder())
        for question in (QUESTION_ACCENTED, QUESTION_UNACCENTED):
            rerank.rerank_hits(_hits(), query_text=question)
        modes = {sample.labels["mode"]
                 for family in rerank.RERANK_QUERY_FOLD.collect()
                 for sample in family.samples
                 if sample.name == "agentos_kb_rerank_query_fold_total"}
        assert modes == {"folded", "as_typed"}

