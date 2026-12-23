"""Pluggable embedding providers for the knowledge layer (Wave B1, R-01).

The RAG path embeds text into vectors for similarity search. Three backends:

* :class:`LocalSTProvider` — **production default**. Wraps a local
  sentence-transformers multilingual model (default
  ``intfloat/multilingual-e5-base``, 768-dim). It runs in-process on the
  self-hosted Helm/k8s image, so NO document text egresses to a third party
  (Claude PII policy), there is no per-call cost, and results are deterministic.
  The heavy dependency is **lazy-imported** so importing this module is cheap and
  CI (which has no ``sentence-transformers`` installed) never pays for it.
* :class:`OpenAICompatEmbeddingProvider` — the same model served by vLLM
  ``POST {base}/embeddings`` on GPU card #2 (spec ``kb-v2-port`` R-6, ADR-0082).
  Self-hosted only (rules §4.1); same ``query: ``/``passage: `` prefix contract
  (:func:`instruction_prefix`, applied client-side because the server adds none);
  every returned vector is asserted against ``AGENTOS_EMBEDDING_DIM`` (mismatch ⇒
  :class:`EmbeddingDimensionError`). Transport = the canonical gateway via
  :func:`rerank_adapters.post_model_json` (timeout, one jittered retry rule).
  Latency + errors are metered by the one call site ``ingest._embed_batch``
  (``agentos_embedding_seconds`` / ``agentos_embedding_errors_total{backend}``).
  ``local`` stays a config choice: there is NO automatic fallback between backends.
* :class:`MockEmbeddingProvider` — deterministic, dependency-free, hash-derived
  unit vectors of the configured dim. **FOR TESTS / CI ONLY** — explicitly
  labelled so it is never mistaken for a real semantic embedding.

The backend is chosen by :mod:`services.api.config` (``Settings`` +
``get_embedding_*`` accessors), never by scattered ``os.environ`` reads
(code-health guardrail §4.1). Production defaults to ``local`` and FAILS LOUDLY
if ``sentence-transformers`` is missing — there is deliberately **no silent
fallback** to the mock (that would ship hash-noise similarity to prod, a
fail-safe-config violation).
"""
from __future__ import annotations

import hashlib
import logging
import struct
import threading
from typing import Any, Literal, Protocol, runtime_checkable

logger = logging.getLogger(__name__)

EmbedKind = Literal["query", "passage"]

# Asymmetric-retrieval instruction prefixes are a property of the MODEL, not of a
# deployment, so they are keyed by model id here rather than exposed as env config.
# multilingual-e5 / e5 are trained with "query: " / "passage: " and degrade without
# them (model card FAQ). A model not listed gets no prefix.
_MODEL_PREFIXES: tuple[tuple[str, dict[str, str]], ...] = (
    ("intfloat/multilingual-e5", {"query": "query: ", "passage": "passage: "}),
    ("intfloat/e5", {"query": "query: ", "passage": "passage: "}),
)


def instruction_prefix(model_id: str, kind: EmbedKind) -> str:
    """Prefix the model expects for ``kind`` ('' when the model needs none)."""
    if kind not in ("query", "passage"):
        raise ValueError(f"embed kind must be 'query' or 'passage', got {kind!r}")
    for model_prefix, prefixes in _MODEL_PREFIXES:
        if model_id.startswith(model_prefix):
            return prefixes[kind]
    return ""


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Structural contract every embedding backend honours."""

    model_id: str
    dim: int

    def embed(self, texts: list[str], *, kind: EmbedKind = "passage") -> list[list[float]]:
        """Return one L2-normalized vector (length ``dim``) per input text.

        ``kind`` distinguishes a search query from a stored passage for models
        trained on asymmetric retrieval (e5); symmetric callers use ``passage``
        for stored text and ``query`` for the lookup text."""
        ...


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = sum(v * v for v in vec) ** 0.5
    if norm > 0:
        return [v / norm for v in vec]
    return vec


class MockEmbeddingProvider:
    """Deterministic hash-based embeddings — **TEST/CI ONLY, not semantic**.

    Expands an MD5 digest of the text to ``dim`` bytes and L2-normalizes. Two
    identical strings map to identical vectors (cosine 1.0); unrelated strings
    map to near-orthogonal noise. Good enough to exercise the storage/retrieval
    plumbing and the lexical re-ranker deterministically, without downloading a
    multi-GB model in CI.
    """

    model_id = "mock-hash"

    def __init__(self, dim: int = 768):
        if dim <= 0:
            raise ValueError("embedding dim must be a positive integer")
        self.dim = int(dim)

    def embed(self, texts: list[str], *, kind: EmbedKind = "passage") -> list[list[float]]:
        # The mock is not semantic; ``kind`` is validated but does not change the
        # vector, so identical text still maps to an identical vector in tests.
        instruction_prefix(self.model_id, kind)
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        digest = hashlib.md5(text.encode("utf-8")).digest()  # noqa: S324 - non-crypto, test fixture
        reps = (self.dim // len(digest)) + 1
        seed = digest * reps
        vec = [struct.unpack_from("B", seed, i)[0] / 255.0 for i in range(self.dim)]
        return _l2_normalize(vec)


def _model_dim(model: object) -> int:
    """Native embedding width of a loaded ``SentenceTransformer``.

    sentence-transformers v5.4 renamed ``get_sentence_embedding_dimension()`` to
    ``get_embedding_dimension()``; the old name still works but emits a
    ``FutureWarning`` (verified against the upstream migration guide via Context7,
    2026-10-08). Prefer the current API and fall back to the legacy name so the
    provider also loads on an older pin.
    """
    for attr in ("get_embedding_dimension", "get_sentence_embedding_dimension"):
        getter = getattr(model, attr, None)
        if callable(getter):
            return int(getter())
    raise RuntimeError(
        "sentence-transformers model exposes neither get_embedding_dimension() nor "
        "get_sentence_embedding_dimension(); cannot verify AGENTOS_EMBEDDING_DIM"
    )


class LocalSTProvider:
    """Local sentence-transformers multilingual provider (production default).

    Lazy-loads the model on first :meth:`embed` so import stays cheap and a
    missing dependency surfaces only when a real embedding is actually needed
    (and then loudly, never as a silent mock fallback).
    """

    def __init__(self, model_id: str, dim: int, revision: str | None = None,
                 local_files_only: bool = False):
        self.model_id = model_id
        self.revision = revision
        # True ⇒ the baked cache only (#1614): offline is decided per load, not by when
        # huggingface_hub happened to be imported.
        self.local_files_only = bool(local_files_only)
        self.dim = int(dim)
        self._model = None
        self._lock = threading.Lock()

    def _ensure_model(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:  # fail loud — no silent mock fallback
                raise RuntimeError(
                    "embedding_backend='local' requires the 'sentence-transformers' "
                    "package. Install it in the runtime image, or set "
                    "AGENTOS_EMBEDDING_BACKEND=mock for tests/CI."
                ) from exc
            model = SentenceTransformer(self.model_id, revision=self.revision,
                                        local_files_only=self.local_files_only)
            got = _model_dim(model)
            if got != self.dim:
                raise RuntimeError(
                    f"configured embedding_dim={self.dim} != model "
                    f"'{self.model_id}' native dim={got}; fix AGENTOS_EMBEDDING_DIM"
                )
            self._model = model
            return self._model

    def embed(self, texts: list[str], *, kind: EmbedKind = "passage") -> list[list[float]]:
        prefix = instruction_prefix(self.model_id, kind)
        if not texts:
            return []
        model = self._ensure_model()
        vectors = model.encode(
            [prefix + t for t in texts], normalize_embeddings=True, convert_to_numpy=True,
        )
        return [list(map(float, v)) for v in vectors]


class EmbeddingDimensionError(RuntimeError):
    """The endpoint returned a vector whose length is not ``AGENTOS_EMBEDDING_DIM``.

    Never truncated or padded: a wrong-width vector either fails the pgvector write
    or — worse — would be stored next to vectors of another model. Fix the config
    (or follow the new-dimension migration path, spec kb-v2-port §Design-3)."""


class EmbeddingWireError(RuntimeError):
    """A 2xx ``/embeddings`` body that does not match the OpenAI contract."""


#: Texts per ``/embeddings`` request — bounds request/response size (a 1024-d batch
#: of 64 is ~1.3 MB of JSON); larger inputs are split client-side, order preserved.
OPENAI_COMPAT_BATCH = 64
#: Per-request timeout (s). Bounded so a wedged endpoint fails loud, never hangs.
OPENAI_COMPAT_TIMEOUT_S = 30.0
#: Total attempts; only connection-class faults are retried (rerank_adapters rule).
OPENAI_COMPAT_ATTEMPTS = 3
#: Response byte cap per request.
OPENAI_COMPAT_RESPONSE_CAP_BYTES = 32 * 1024 * 1024


def _vectors_by_index(data: Any, *, count: int, dim: int) -> list[list[float]]:
    """``{data: [{index, embedding}]}`` → ``count`` vectors in INPUT order, each of
    length ``dim`` and L2-normalised. Fails loud on any hole, stray index or width."""
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise EmbeddingWireError("embeddings body has no 'data' list")
    out: list[list[float] | None] = [None] * count
    for row in rows:
        try:
            idx = int(row["index"])
            vec = [float(v) for v in row["embedding"]]
        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingWireError(f"embedding row missing index/embedding: {exc}") from exc
        if not 0 <= idx < count:
            raise EmbeddingWireError(f"embedding index {idx} outside the {count} sent")
        if len(vec) != dim:
            raise EmbeddingDimensionError(
                f"endpoint returned a {len(vec)}-d vector but AGENTOS_EMBEDDING_DIM={dim}; "
                "fix AGENTOS_EMBEDDING_DIM / AGENTOS_EMBEDDING_MODEL")
        out[idx] = _l2_normalize(vec)
    missing = [i for i, v in enumerate(out) if v is None]
    if missing:
        raise EmbeddingWireError(f"no embedding returned for input(s) {missing[:5]}")
    return out  # type: ignore[return-value]


class OpenAICompatEmbeddingProvider:
    """Self-hosted OpenAI-compatible ``/embeddings`` (vLLM pooling runner, card #2)."""

    backend = "openai_compat"

    def __init__(self, base_url: str, model_id: str, dim: int, api_key: str = ""):
        if dim <= 0:
            raise ValueError("embedding dim must be a positive integer")
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.dim = int(dim)
        self._api_key = api_key  # private: never in repr/log/metric

    def __repr__(self) -> str:
        return (f"OpenAICompatEmbeddingProvider(base_url={self.base_url!r}, "
                f"model={self.model_id!r}, dim={self.dim})")

    def embed(self, texts: list[str], *, kind: EmbedKind = "passage") -> list[list[float]]:
        prefix = instruction_prefix(self.model_id, kind)
        if not texts:
            return []
        from .rerank_adapters import post_model_json

        out: list[list[float]] = []
        for start in range(0, len(texts), OPENAI_COMPAT_BATCH):
            batch = [prefix + t for t in texts[start:start + OPENAI_COMPAT_BATCH]]
            data = post_model_json(
                f"{self.base_url}/embeddings",
                {"model": self.model_id, "input": batch, "encoding_format": "float"},
                timeout_s=OPENAI_COMPAT_TIMEOUT_S, api_key=self._api_key,
                cap_bytes=OPENAI_COMPAT_RESPONSE_CAP_BYTES,
                attempts=OPENAI_COMPAT_ATTEMPTS)
            out.extend(_vectors_by_index(data, count=len(batch), dim=self.dim))
        return out


# ── Factory ──────────────────────────────────────────────────────────────────
# Cache keyed by (backend, model, dim, base_url) so a monkeypatched env in tests yields a
# fresh provider (different key) without an explicit reset, while production
# reuses one warm model instance.
_provider_cache: dict[tuple[str, str, int, str], EmbeddingProvider] = {}
_cache_lock = threading.Lock()


def get_embedding_provider() -> EmbeddingProvider:
    """Return the configured embedding provider (singleton per config tuple)."""
    from services.api.config import (
        get_embedding_backend,
        get_embedding_dim,
        get_embedding_model,
    )
    from services.api.config.flags import get_embedding_model_revision
    from services.api.config.tunables import (
        get_embedding_api_key,
        get_embedding_base_url,
        get_embedding_local_files_only,
    )

    backend = get_embedding_backend()
    model = get_embedding_model()
    dim = get_embedding_dim()
    base_url = get_embedding_base_url() if backend == "openai_compat" else ""
    revision = get_embedding_model_revision() if backend == "local" else None
    offline = get_embedding_local_files_only() if backend == "local" else False
    key = (backend, model, dim, base_url, revision, offline)

    cached = _provider_cache.get(key)
    if cached is not None:
        return cached
    with _cache_lock:
        cached = _provider_cache.get(key)
        if cached is not None:
            return cached
        if backend == "mock":
            provider: EmbeddingProvider = MockEmbeddingProvider(dim=dim)
        elif backend == "local":
            provider = LocalSTProvider(model_id=model, dim=dim, revision=revision,
                                       local_files_only=offline)
        elif backend == "openai_compat":
            if not base_url:  # no localhost default — a mis-deploy fails loud
                raise ValueError(
                    "embedding_backend='openai_compat' requires AGENTOS_EMBEDDING_BASE_URL "
                    "(e.g. http://<vllm-embedding-service>:8000/v1); there is no default "
                    "and no fallback to another backend")
            provider = OpenAICompatEmbeddingProvider(
                base_url=base_url, model_id=model, dim=dim, api_key=get_embedding_api_key())
        else:
            raise ValueError(
                f"unknown embedding_backend={backend!r} "
                "(expected 'local', 'openai_compat' or 'mock')"
            )
        _provider_cache[key] = provider
        return provider


def reset_provider_cache() -> None:
    """Test hook: drop cached providers so a changed backend takes effect."""
    with _cache_lock:
        _provider_cache.clear()
