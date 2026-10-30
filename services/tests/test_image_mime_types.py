"""#1575 — the api/worker/test images must ship the OS MIME table (/etc/mime.types).

``python:3.12-slim`` has no /etc/mime.types, so stdlib ``mimetypes`` falls back to its
small built-in map and every Office upload/download (``.xlsx`` …) was typed
``application/octet-stream``. The callers (artifact_binary, routes_runs_views,
workflow_golden_files) all use stdlib ``mimetypes``; the fix lives in the images
(Debian ``media-types``), so these tests guard both the Dockerfiles and the runtime.
"""
from __future__ import annotations

import mimetypes
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILES = ("api.Dockerfile", "worker.Dockerfile", "test.Dockerfile")


def _apt_packages(dockerfile: str) -> set[str]:
    """Packages of every ``apt-get install`` (line continuations joined)."""
    text = (ROOT / "infra/docker" / dockerfile).read_text().replace("\\\n", " ")
    pkgs: set[str] = set()
    for line in text.splitlines():
        if "apt-get install" not in line:
            continue
        tail = line.split("apt-get install", 1)[1].split("&&", 1)[0]
        pkgs.update(t for t in tail.split() if not t.startswith("-"))
    return pkgs


@pytest.mark.parametrize("dockerfile", DOCKERFILES)
def test_image_installs_the_os_mime_table(dockerfile):
    assert "media-types" in _apt_packages(dockerfile)


@pytest.mark.parametrize("name, expected", [
    ("a.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ("a.xlsm", "application/vnd.ms-excel.sheet.macroenabled.12"),
    ("a.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ("a.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
])
def test_runtime_resolves_office_types(name, expected):
    """Red on an image without /etc/mime.types (the #1575 regression)."""
    guessed = mimetypes.guess_type(name, strict=True)[0]
    assert guessed is not None and guessed.lower() == expected
