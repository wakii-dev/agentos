from __future__ import annotations

import json
from pathlib import Path

from services.runtime.specs.expr_engine import EXPRESSION_LANGUAGE_ARTIFACT, SAFE_FUNCTION_DOCS, SAFE_FUNCTIONS


ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = ROOT / "services" / "ui" / "src" / "generated" / "exprVocabulary.json"


def test_runtime_metadata_is_complete():
    assert set(SAFE_FUNCTION_DOCS) == set(SAFE_FUNCTIONS)
    assert all(entry.call_shapes for entry in SAFE_FUNCTION_DOCS.values())


def test_committed_fe_artifact_matches_full_language_contract():
    assert json.loads(ARTIFACT.read_text(encoding="utf-8")) == EXPRESSION_LANGUAGE_ARTIFACT
