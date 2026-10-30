"""T-2 (spec kb-policy-chatbot, ADR-0047): e5 query/passage instruction prefixes.

multilingual-e5 is trained with ``query: `` / ``passage: `` prefixes and degrades
without them (model card FAQ). The prefix is a property of the model, applied in
the provider; callers declare intent via ``kind``.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge.embedding import (
    LocalSTProvider,
    MockEmbeddingProvider,
    instruction_prefix,
)


class _FakeModel:
    """Stands in for SentenceTransformer: records what it was asked to encode."""

    def __init__(self, dim: int):
        self.dim = dim
        self.calls: list[list[str]] = []

    def encode(self, texts, normalize_embeddings, convert_to_numpy):
        assert normalize_embeddings is True
        self.calls.append(list(texts))
        return [[1.0] + [0.0] * (self.dim - 1) for _ in texts]


def _provider(model_id: str = "intfloat/multilingual-e5-base") -> tuple[LocalSTProvider, _FakeModel]:
    p = LocalSTProvider(model_id=model_id, dim=4)
    fake = _FakeModel(4)
    p._model = fake  # bypass the lazy download; exercise the real embed() path
    return p, fake


def test_e5_prefixes():
    assert instruction_prefix("intfloat/multilingual-e5-base", "query") == "query: "
    assert instruction_prefix("intfloat/multilingual-e5-large", "passage") == "passage: "
    assert instruction_prefix("intfloat/e5-base-v2", "query") == "query: "


def test_unknown_model_has_no_prefix():
    assert instruction_prefix("BAAI/bge-m3", "query") == ""
    assert instruction_prefix("mock-hash", "passage") == ""


def test_invalid_kind_fails_loud():
    with pytest.raises(ValueError):
        instruction_prefix("intfloat/multilingual-e5-base", "doc")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        MockEmbeddingProvider(dim=8).embed(["x"], kind="doc")  # type: ignore[arg-type]


def test_local_provider_prefixes_query_and_passage():
    p, fake = _provider()
    p.embed(["nghỉ phép năm được mấy ngày?"], kind="query")
    p.embed(["Điều 5. Nhân viên được nghỉ 12 ngày phép năm."], kind="passage")
    assert fake.calls[0] == ["query: nghỉ phép năm được mấy ngày?"]
    assert fake.calls[1] == ["passage: Điều 5. Nhân viên được nghỉ 12 ngày phép năm."]


def test_local_provider_default_kind_is_passage():
    p, fake = _provider()
    p.embed(["abc"])
    assert fake.calls == [["passage: abc"]]


def test_local_provider_non_e5_model_unprefixed():
    p, fake = _provider("BAAI/bge-m3")
    p.embed(["abc"], kind="query")
    assert fake.calls == [["abc"]]


def test_mock_vector_independent_of_kind():
    m = MockEmbeddingProvider(dim=16)
    assert m.embed(["same"], kind="query") == m.embed(["same"], kind="passage")


def test_factory_passes_pinned_revision(monkeypatch):
    """The image bakes the model at a pinned revision with HF_HUB_OFFLINE=1; the
    runtime must ask for that same revision or the offline cache lookup misses."""
    from services.runtime.knowledge import embedding as emb

    monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "local")
    monkeypatch.setenv("AGENTOS_EMBEDDING_MODEL_REVISION", "abc123")
    emb.reset_provider_cache()
    try:
        p = emb.get_embedding_provider()
        assert isinstance(p, LocalSTProvider) and p.revision == "abc123"
    finally:
        emb.reset_provider_cache()


@pytest.mark.parametrize(("offline", "expected"), [("1", True), ("", False)])
def test_local_model_load_honours_hf_hub_offline_at_load_time(monkeypatch, offline, expected):
    """#1614: ``huggingface_hub`` parses HF_HUB_OFFLINE once at import, so a later setenv
    never stopped a hub download. The provider now reads it per load and passes
    ``local_files_only`` + the pinned revision to SentenceTransformer itself."""
    import sys
    import types

    from services.runtime.knowledge import embedding

    seen: dict = {}

    class _ST:
        def __init__(self, model_id, **kwargs):
            seen.update(kwargs, model_id=model_id)

        def get_embedding_dimension(self):
            return 4

        def encode(self, texts, normalize_embeddings, convert_to_numpy):
            return [[1.0, 0.0, 0.0, 0.0] for _ in texts]

    monkeypatch.setitem(sys.modules, "sentence_transformers",
                        types.SimpleNamespace(SentenceTransformer=_ST))
    monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "local")
    monkeypatch.setenv("AGENTOS_EMBEDDING_DIM", "4")
    monkeypatch.setenv("AGENTOS_EMBEDDING_MODEL_REVISION", "abc123")
    monkeypatch.setenv("HF_HUB_OFFLINE", offline)
    embedding.reset_provider_cache()
    try:
        embedding.get_embedding_provider().embed(["x"], kind="query")
    finally:
        embedding.reset_provider_cache()
    assert seen["local_files_only"] is expected
    assert seen["revision"] == "abc123"
