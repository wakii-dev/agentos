from __future__ import annotations

from services.runtime.specs.expr_engine import EXPRESSION_LANGUAGE_ARTIFACT, SAFE_FUNCTION_DOCS, SAFE_FUNCTIONS


def test_runtime_metadata_is_complete():
    assert set(SAFE_FUNCTION_DOCS) == set(SAFE_FUNCTIONS)
    assert all(entry.call_shapes for entry in SAFE_FUNCTION_DOCS.values())


# NOTE (TD-0407, 2026-10-15): the second check here pinned the COMMITTED FE artifact
# (`src/generated/exprVocabulary.json` in the legacy v2 FE app) byte-for-byte against
# EXPRESSION_LANGUAGE_ARTIFACT, so the editor's function vocabulary could not drift from
# the runtime's. That tree — and its generator scripts/gen-expr-vocabulary.py — were
# deleted; `services/ui-v2` has no generated/ dir and no expression editor (ADR: the v2
# experience layer has no op-chain surface). The check was REMOVED, NOT weakened: it must
# be restored together with the artifact when a v3 FE consumes the vocabulary (TD-0413).
