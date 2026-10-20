"""TD-0280: api AND worker images bake the SAME pinned spaCy model (no runtime download)."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DOCKER = ROOT / "infra/docker"
PIN = re.compile(r"^ARG SPACY_MODEL_URL=(\S+)$", re.M)


def _pin(name: str) -> str:
    text = (DOCKER / name).read_text(encoding="utf-8")
    found = PIN.findall(text)
    assert len(found) == 1, f"{name}: exactly one pinned SPACY_MODEL_URL"
    assert 'RUN pip install "$SPACY_MODEL_URL"' in text
    assert "spacy download" not in text, f"{name}: unpinned `spacy download` is back"
    return found[0]


def test_api_and_worker_pin_the_same_model() -> None:
    assert _pin("api.Dockerfile") == _pin("worker.Dockerfile")


def test_the_pin_is_an_exact_en_core_web_sm_wheel() -> None:
    url = _pin("worker.Dockerfile")
    m = re.fullmatch(
        r"https://github\.com/explosion/spacy-models/releases/download/"
        r"en_core_web_sm-(\d+\.\d+\.\d+)/en_core_web_sm-\1-py3-none-any\.whl",
        url,
    )
    assert m, url
