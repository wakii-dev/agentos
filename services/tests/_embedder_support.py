"""The ONE production-embedder fixture for the real-model intent/KB gates (#1614).

The four golden modules each carried a copy that set ``HF_HUB_OFFLINE`` and
``pytest.skip``-ped on ANY load error. Two defects followed:

* ``huggingface_hub`` reads ``HF_HUB_OFFLINE`` once, at import — the per-test setenv was
  ignored once anything had imported it, so the load reached huggingface.co whenever the
  pod had egress;
* "network down ⇒ skip, network up ⇒ setup error" made the same commit flip between
  SKIPPED and ERROR depending on egress.

Now the condition is a property of the IMAGE, never of the network:

* the image declares a baked model by exporting ``AGENTOS_EMBEDDING_MODEL_REVISION``
  (infra/docker/{api,test}.Dockerfile). Declared ⇒ the model loads from that bake with
  ``local_files_only`` (:func:`config_tunables.get_embedding_local_files_only`, read per
  load) and any failure FAILS the test loudly;
* not declared (a lightweight runner without the model) ⇒ skipped, the same way on
  every run.
"""
from __future__ import annotations

import importlib.util
import os

import pytest

#: Read at import = the process environment the image/runner started with, before any
#: test's monkeypatch — the image contract, not a per-test toggle.
_BAKED_REVISION = os.environ.get("AGENTOS_EMBEDDING_MODEL_REVISION", "").strip()


def baked_model_declared() -> bool:
    """True when this image ships the pinned embedding model (and its runtime)."""
    return bool(_BAKED_REVISION) and importlib.util.find_spec("sentence_transformers") is not None


@pytest.fixture
def baked_embedder(monkeypatch):
    """The model production embeds with, loaded OFFLINE from the image bake."""
    if not baked_model_declared():
        pytest.skip("no baked embedding model in this image (AGENTOS_EMBEDDING_MODEL_REVISION "
                    "unset or sentence-transformers absent) — runs in the EKS test image")
    from services.runtime.knowledge import embedding

    monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "local")
    monkeypatch.setenv("AGENTOS_EMBEDDING_MODEL_REVISION", _BAKED_REVISION)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    embedding.reset_provider_cache()
    provider = embedding.get_embedding_provider()
    assert getattr(provider, "local_files_only", False), (
        "production embedder is not offline — it could reach huggingface.co")
    try:
        provider.embed(["kiểm tra bộ nhúng"], kind="query")
    except Exception as exc:  # noqa: BLE001 - re-raised as a loud failure, never a skip
        embedding.reset_provider_cache()
        pytest.fail(f"baked embedding model failed to load offline "
                    f"(revision {_BAKED_REVISION}): {type(exc).__name__}: {exc}")
    yield provider
    embedding.reset_provider_cache()
