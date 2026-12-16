"""Fixtures shared by the repo-mode tests (test_process_design*.py)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _repo  # noqa: E402
from _common import BRIEF, REPO  # noqa: E402


@pytest.fixture(scope="module")
def repo() -> _repo.Repo:
    return _repo.Repo.load(REPO)


@pytest.fixture
def brief() -> dict:
    return json.loads(BRIEF.read_text(encoding="utf-8"))
