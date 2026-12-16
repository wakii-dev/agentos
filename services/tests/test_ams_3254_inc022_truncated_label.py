"""#3254 (spec ams-inc-02-2-aegis; E2E CI FADS-54049, run_72804d1071f44aa4) — wf_ams_inc_02_2 1.7.3.

The real claim model answered ``claim_1_label = «lượng Ram»`` (it lost the word «Dung») with the verbatim quote
«Mục Dung lượng Ram bị trống»: ``s00i_claims.g3`` found no whole parameter name in the label, so the requester's words
were dropped silently and the ticket ended ``spec_match``. The label is now resolved from the quote clause when exactly one
non-generic parameter name contains it; an ambiguous label is still dropped (fail-safe).

The payload is the one read from the CI run: the cut label and the quote (``CLAIMS_022`` now answers like the real model) and the
REAL PIM label «Dung lượng RAM» (the shared mock template names the parameter plain «RAM», a bare name that resolves any cut
label by accident: that is why the golden never caught it; the tests below rewrite the template label to the real one). Offline, no DB.
"""
from __future__ import annotations

import pytest

from services.tests import test_ams_3227_inc022_display as t22
from services.tests._golden_fake_engine import GoldenMocks

CUT = "Mục Dung lượng Ram bị trống"   # the sentence of FADS-54049; the model answers the label «lượng Ram»
WEAK = ("web-ram-trong-the.png",)       # the system value sits in a card/title: weak proof, never vetoes the words


def _real_template_labels(monkeypatch) -> None:
    """The mock PIM template says «RAM»; the real one says «Dung lượng RAM» (run_72804d1071f44aa4): rewrite the label."""
    real = GoldenMocks.run

    def rename(o):
        if isinstance(o, dict):
            return {k: ("Dung lượng RAM" if k == "label" and v == "RAM" else rename(v)) for k, v in o.items()}
        return [rename(x) for x in o] if isinstance(o, list) else o

    def run(self, server, tool, arguments, **kw):
        out = real(self, server, tool, arguments, **kw)
        return rename(out) if tool == "getSpecTemplate" else out

    monkeypatch.setattr(GoldenMocks, "run", run)


def _verdicts(description: str, pictures: tuple[str, ...], key: str) -> dict[str, dict]:
    case = t22._case("c", description + ".", pictures, key=key)
    return {"on": t22._run([case], t22._pack(True))["c"], "off": t22._run([case], t22._pack(False))["c"]}


def test_a_label_the_model_cut_still_resolves_to_its_parameter_and_the_words_conclude(monkeypatch):
    _real_template_labels(monkeypatch)
    got = _verdicts(CUT, WEAK, "FADS-97960")
    assert got["off"]["check_id"] == "spec_match"          # OFF: nothing is read
    assert got["on"]["check_id"] == "web_display_mismatch"  # before #3254: spec_match (the claim was dropped)
    claims = got["on"]["outputs"]["s00i_claims"]["rows_derived"]
    claims = claims["records"] if isinstance(claims, dict) else claims
    assert [c["tgt"] for c in claims[0]["g3"]] == ["ram"]


def test_the_whole_label_still_resolves_as_before(monkeypatch):
    _real_template_labels(monkeypatch)
    got = _verdicts("ô Dung lượng RAM bị trống", WEAK, "FADS-97961")
    assert got["on"]["check_id"] == "web_display_mismatch"


def test_a_cut_label_with_no_picture_that_can_help_still_concludes_from_the_words(monkeypatch):
    _real_template_labels(monkeypatch)
    got = _verdicts(CUT, ("anh-chat-khac.png",), "FADS-97962")
    assert got["on"]["check_id"] == "web_display_mismatch"
    assert "Chưa xác nhận bằng ảnh" in t22._derived(got["on"], "s03d_ticket_note")["ticket_note"]


@pytest.mark.parametrize("sentence", ["Dung lượng Ram: trống", "Dung lượng Ram, bị trống", "Mục «Dung lượng Ram» bị trống"])
def test_a_cut_label_resolves_when_the_name_sits_next_to_punctuation_in_the_quote(monkeypatch, sentence):
    """Review P2-1: the quote clause is normalised like the label and the PIM names (punctuation, «» → spaces)."""
    _real_template_labels(monkeypatch)
    got = _verdicts(sentence, WEAK, "FADS-9797" + str(len(sentence) % 10))
    assert got["on"]["check_id"] == "web_display_mismatch"
    claims = got["on"]["outputs"]["s00i_claims"]["rows_derived"]
    claims = claims["records"] if isinstance(claims, dict) else claims
    assert [c["tgt"] for c in claims[0]["g3"]] == ["ram"]
