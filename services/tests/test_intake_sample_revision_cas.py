"""Intake rebuild must not overwrite samples uploaded while the build was running."""
from __future__ import annotations

from contextlib import contextmanager

import pytest
from fastapi import HTTPException

from services.api._intake_routes_helpers import persist_intake_if_sample_unchanged


class _Store:
    def __init__(self, revision: int):
        self.data = {"intake_spec": {"source_sample_revision": revision}}

    @contextmanager
    def locked_session(self, _session: str, _tenant: str):
        class Locked:
            data = self.data

            def merge(inner, patch):
                inner.data.update(patch)

        yield Locked()


def test_rebuild_refuses_to_overwrite_newer_sample_manifest():
    store = _Store(2)
    with pytest.raises(HTTPException) as exc:
        persist_intake_if_sample_unchanged(
            store, "session", "tenant", 1,
            {"source_sample_revision": 1, "source_samples": {}},
        )
    assert exc.value.status_code == 409
    assert store.data["intake_spec"]["source_sample_revision"] == 2


def test_rebuild_writes_when_sample_revision_is_unchanged():
    store = _Store(1)
    spec = {"source_sample_revision": 1, "source_samples": {"A": {"kind": "upload"}}}
    persist_intake_if_sample_unchanged(store, "session", "tenant", 1, spec)
    assert store.data["intake_spec"] is spec
