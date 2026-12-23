"""Fixtures for security test suite (CASAN WS 1.4)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

SECURITY_DIR = Path(__file__).parent


def pytest_addoption(parser):
    """Add --baseline-report CLI option."""
    try:
        parser.addoption("--baseline-report", action="store_true", default=False)
    except ValueError:
        pass  # already added


@pytest.fixture
def adversarial_corpus() -> list[dict]:
    """Load adversarial attack corpus."""
    return json.loads((SECURITY_DIR / "adversarial_corpus.json").read_text())


@pytest.fixture
def benign_corpus() -> list[dict]:
    """Load benign control corpus."""
    return json.loads((SECURITY_DIR / "benign_control.json").read_text())


@pytest.fixture
def top10_corpus(adversarial_corpus) -> list[dict]:
    """Subset of adversarial corpus tagged as OWASP top 10."""
    return [c for c in adversarial_corpus if c.get("top10")]
