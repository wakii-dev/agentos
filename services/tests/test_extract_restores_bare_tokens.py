"""A model that echoes a redaction token WITHOUT its guillemets still gets the real value
back (GitLab #1831, TADS-66326: the W1-01 confirmer came back as ``NAME_1``, so the
"quote is in the confirmer's own comment" check never matched and the requester was
asked for a confirmation that was already on the ticket).

``Redactor.unredact`` restores a bare ``NAME_1`` ONLY when ``«NAME_1»`` is a token THIS
map issued — any other upper-case word stays as written.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.redactor import Redactor, TokenMap

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def token_map():
    tm = TokenMap(tenant_id="t")
    tm._map["«NAME_1»"] = "Nhân Viên Mẫu"  # noqa: SLF001 - one issued token
    return tm


@pytest.mark.parametrize("text, want", [
    ("NAME_1", "Nhân Viên Mẫu"),
    ("«NAME_1»", "Nhân Viên Mẫu"),
    ("[NAME_1] confirm", "[Nhân Viên Mẫu] confirm"),
    ("NAME_2", "NAME_2"),            # not issued by this map
    ("SR_10 NAME_1x API_V2_1", "SR_10 NAME_1x API_V2_1"),  # never a token of this map
])
def test_bare_tokens_of_this_map_are_restored_only(token_map, text, want):
    assert Redactor().unredact(text, token_map) == want


def test_restore_reaches_the_extraction_result(token_map):
    from services.runtime.operations.extract import _restore_and_derive_provenance

    result = {"data": {"confirmer": "NAME_1", "confirmation_quote": "confirm"},
              "evidence": {"confirmer": {"source_span": {"quote": "NAME_1"}}}}
    out = _restore_and_derive_provenance(result, redactor=Redactor(), token_map=token_map,
                                         source_text="[Nhân Viên Mẫu] confirm")
    assert out["data"]["confirmer"] == "Nhân Viên Mẫu"
    assert out["evidence"]["confirmer"]["source_span"]["start"] == 1


def test_w1_01_unknown_use_case_means_no_route():
    pack = json.loads((ROOT / "services/runtime/workforce_seed/packs/"
                       "ams-w1-ticket-coordination.json").read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w.get("id") == "wf_ams_w1_01")
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    check = next(c for c in steps["s03_evaluator"]["params"]["checks"]
                 if c["id"] == "use_case_unknown")
    # the keyword route already knows the use case when the ticket names no code; a route blanked
    # because its workflow cannot run (route_cause set, #2559) is use_case_unavailable, not unknown
    assert check["conditions"] == [{"column": "route_workflow", "op": "==", "value": ""},
                                   {"column": "route_cause", "op": "==", "value": ""}]
