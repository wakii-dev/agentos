"""T-11 — the FIRST LLM-classify module, tested the way ADR-0073 frames it.

Reliability is in the HARNESS, not the model, so every test here is RED when its guard
is removed:

* let :func:`accept` keep a slug the catalog does not contain ⇒ ``…unknown_slug…`` and
  ``…hallucinated_slug…`` fail (a model could then invent a category that drives the
  wrong approval chain);
* send ``response_format`` on the ``complete`` call ⇒ ``…never_sends_response_format``
  fails (ollama answers HTTP 501 — TD-0310);
* make a model error raise instead of folding to no-suggestion ⇒
  ``…model_down_is_no_suggestion…`` fails (an upload would break on a convenience);
* hardcode a candidate list instead of reading the rows ⇒ ``…candidates_are_data``
  fails (a tenant's own categories would be ignored);
* auto-apply the suggestion ⇒ there is NOTHING to write to in this layer, which is the
  point — :func:`suggest` returns data and touches no store (``…returns_data_not_a_write``).

No DB and no live endpoint: the gateway is faked at the one seam the module imports it
through, so these run fast and per-file like the rest of the suite.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_category_classify as classify


CATALOG = [
    {"slug": "human-resources", "label": "Nhân sự", "status": "active"},
    {"slug": "payroll-benefits", "label": "Tiền lương", "status": "active"},
    {"slug": "retired-area", "label": "Hết dùng", "status": "archived"},
    {"slug": "human-resources", "label": "NS (override)", "status": "active"},  # dup slug
]


class _Resp:
    def __init__(self, text, model="gemma-4-26B"):
        self.text = text
        self.model = model


@pytest.fixture()
def capture(monkeypatch):
    """Fake ``LLMService.complete`` — records the kwargs it was called with and
    returns whatever ``reply`` the test set, so we can both assert the call shape and
    drive the parse path. No network, no DB."""
    calls: list[dict] = []
    box = {"reply": '{"slug": "human-resources", "reason": "nói về nghỉ phép"}'}

    class _Svc:
        def complete(self, **kw):
            calls.append(kw)
            return _Resp(box["reply"])

    monkeypatch.setattr(classify, "LLMService", _Svc, raising=False)
    # The module imports LLMService INSIDE _ask_model; patch the source symbol too.
    import services.runtime.ai.llm_service as llm_mod
    monkeypatch.setattr(llm_mod, "LLMService", _Svc)
    # Keep redaction + injection defence real but inert on plain ASCII fixtures.
    return calls, box


class TestCandidatesAreData:
    def test_candidates_are_data_active_slugs_deduped(self):
        """The candidate set is the tenant's ACTIVE rows, de-duplicated — not a
        literal. Archived rows are dropped; a tenant that renames a category changes
        the candidates with no code change (ADR-0073 Decision 6)."""
        assert classify.candidate_slugs(CATALOG) == ["human-resources", "payroll-benefits"]
        assert classify.candidate_slugs([]) == []

    def test_no_candidates_is_no_suggestion(self):
        """A tenant with no categories ⇒ empty set ⇒ zero suggestions (correct, not a
        bug) — and the model is never even called."""
        assert classify.suggest([], title="x", body="y", tenant_id="t") is None


class TestAcceptIsTheReliabilityStep:
    def test_a_valid_slug_survives(self):
        slug, reason = classify.accept(
            {"slug": "payroll-benefits", "reason": "lương"}, ["human-resources", "payroll-benefits"])
        assert slug == "payroll-benefits" and reason == "lương"

    def test_hallucinated_slug_is_dropped(self):
        """A slug outside the candidate set is rejected — the model cannot invent a
        category (ADR-0073 Decision 3)."""
        assert classify.accept({"slug": "travel-expenses"}, ["human-resources"]) == (None, "")

    def test_null_or_nonstring_slug_is_dropped(self):
        assert classify.accept({"slug": None}, ["human-resources"]) == (None, "")
        assert classify.accept({"slug": 7}, ["human-resources"]) == (None, "")
        assert classify.accept(None, ["human-resources"]) == (None, "")
        assert classify.accept({}, ["human-resources"]) == (None, "")


class TestSuggestFailClosed:
    def test_a_good_reply_becomes_a_suggestion(self, capture):
        s = classify.suggest(CATALOG, title="Nghỉ phép", body="quy định nghỉ phép",
                             tenant_id="fptshop")
        assert s is not None
        assert s.slug == "human-resources" and s.model == "gemma-4-26B"

    def test_never_sends_response_format(self, capture):
        """ollama returns HTTP 501 for response_format (TD-0310): the call MUST NOT
        send it — the lenient parser reads the object back instead."""
        calls, _ = capture
        classify.suggest(CATALOG, title="x", body="y", tenant_id="t")
        assert calls, "complete was not called"
        assert calls[0].get("response_format") is None
        assert calls[0].get("temperature") == 0.0   # a classification is reproducible

    def test_unparseable_output_is_no_suggestion(self, capture):
        _, box = capture
        box["reply"] = "Chào anh, tôi nghĩ là mục nhân sự ạ!"   # prose, no JSON
        assert classify.suggest(CATALOG, title="x", body="y", tenant_id="t") is None

    def test_unknown_slug_in_reply_is_no_suggestion(self, capture):
        _, box = capture
        box["reply"] = '{"slug": "not-a-real-category", "reason": "x"}'
        assert classify.suggest(CATALOG, title="x", body="y", tenant_id="t") is None

    def test_null_slug_in_reply_is_no_suggestion(self, capture):
        _, box = capture
        box["reply"] = '{"slug": null, "reason": "không rõ"}'
        assert classify.suggest(CATALOG, title="x", body="y", tenant_id="t") is None

    def test_model_down_is_no_suggestion_not_a_raise(self, monkeypatch):
        """An unreachable model folds to None — it must never block ingest
        (degrade-to-resolvable, §0)."""
        from services.runtime.ai.llm_errors import LLMUnavailableError
        import services.runtime.ai.llm_service as llm_mod

        class _Down:
            def complete(self, **kw):
                raise LLMUnavailableError("endpoint 503")

        monkeypatch.setattr(llm_mod, "LLMService", _Down)
        assert classify.suggest(CATALOG, title="x", body="y", tenant_id="t") is None

    def test_mock_path_suggests_nothing(self):
        """The deterministic dev path has no LLM tier — it must not fabricate one."""
        assert classify.suggest(CATALOG, title="x", body="y", tenant_id="t",
                                mock=True) is None


class TestZeroAutoApply:
    def test_returns_data_not_a_write(self, capture):
        """0 auto-apply is structural: suggest RETURNS a value and imports no store,
        so there is nothing it could write category_id to. A reviewer applies it."""
        import inspect

        s = classify.suggest(CATALOG, title="Nghỉ phép", body="nghỉ phép", tenant_id="t")
        assert isinstance(s, classify.CategorySuggestion)
        src = inspect.getsource(classify)
        # The module proposes only — it never ISSUES a write to a document's category
        # (the docstring may NAME kb_document.category_id to say it does not touch it).
        assert "UPDATE kb_document" not in src
        assert "SET category_id" not in src
        assert "category_id =" not in src
