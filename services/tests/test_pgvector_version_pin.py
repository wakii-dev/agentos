"""TD-0257 — every place that names the self-built pgvector image agrees on ONE version.

The image is built from ``infra/postgres/pgvector.Dockerfile`` and referenced by tag
from the bootstrap script, two Helm value files and the Track-A README
(``infra/k8s/local/postgres-replica.yaml`` is a v2-namespace leftover, not part of
the v3 bootstrap — left out on purpose). A bump that misses one file is
silent: ``install-all.sh`` builds the new tag while the chart still asks for the old one (or vice versa), and the pod
either runs the stale extension or fails to pull. So the pin is asserted across all
of them against the Dockerfile's ``ARG PGVECTOR_VERSION`` (the build's own SoT).

Red-when-reverted: putting any one file back on an older pgvector (or bumping only
the Dockerfile) fails ``test_every_image_reference_uses_the_dockerfile_version``;
dropping the bump altogether fails ``test_the_pin_is_at_least_the_verified_release``.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DOCKERFILE = REPO / "infra" / "postgres" / "pgvector.Dockerfile"

#: Every file that names the image tag or the pgvector version.
REFERENCES = (
    "infra/helm/bootstrap/install-all.sh",
    "infra/helm/bootstrap/values/postgres.values.yaml",
    "infra/helm/postgres/pgvector.base.values.yaml",
    "infra/helm/postgres/README.md",
)

#: Latest stable pgvector verified on 2026-10-20 (`git ls-remote --tags
#: https://github.com/pgvector/pgvector.git` → v0.8.7; 0.8.3–0.8.7 are bug-fix only,
#: incl. an HNSW-vacuum index-corruption fix in 0.8.3).
VERIFIED_RELEASE = (0, 8, 7)

_VERSION = r"(\d+\.\d+\.\d+)"


def _dockerfile_version() -> str:
    m = re.search(r"^ARG PGVECTOR_VERSION=v" + _VERSION + r"\s*$",
                  DOCKERFILE.read_text(encoding="utf-8"), re.M)
    assert m, "pgvector.Dockerfile must pin `ARG PGVECTOR_VERSION=v<x.y.z>`"
    return m.group(1)


def test_the_pin_is_at_least_the_verified_release() -> None:
    version = tuple(int(p) for p in _dockerfile_version().split("."))
    assert version >= VERIFIED_RELEASE, f"pgvector pin {version} is older than {VERIFIED_RELEASE}"


def test_every_image_reference_uses_the_dockerfile_version() -> None:
    want = _dockerfile_version()
    for rel in REFERENCES:
        text = (REPO / rel).read_text(encoding="utf-8")
        found = set(re.findall(r"pgvector[ _-]?v?" + _VERSION, text, re.I))
        found |= set(re.findall(r'PGVECTOR_VERSION="' + _VERSION + '"', text))
        assert found, f"{rel} no longer names a pgvector version — update REFERENCES"
        assert found == {want}, f"{rel} names pgvector {sorted(found)}, Dockerfile pins {want}"
