"""Multi-turn context golden: fixture admissibility + chain metrics (spec
``kb-faq-generation-coverage`` R-16, T-13).

Pure — no Postgres, no cluster, no model. Two halves:

* the tracked fixture (``fixtures/kb_multiturn_context``) is admissible: ≥ 30
  chains of 2–3 turns, every R-16 kind ≥ 4 times, the #2817 shape present, every
  turn in the golden schema, every literal key fact verbatim in a document the turn
  may cite, and no PII (allowlist of fictional org units, no email / phone / id run);
* :mod:`services.runtime.ai.eval.kb_golden_chain` scores hand-made runs the way
  R-16 defines the metrics — a perfect run is 100 %, and each defect class
  (subject carried over, foreign citation, needless ask-back, missing ask-back,
  run stopped mid-chain) moves exactly the metric it should.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from services.runtime.ai import kb_persona
from services.runtime.ai.eval import kb_golden_chain as chain
from services.runtime.ai.eval import kb_golden_report as report_mod
from services.runtime.ai.eval import kb_golden_score as scorer
from services.runtime.ai.eval import kb_golden_text as gt
from services.runtime.ai.eval.kb_golden_probes import TENANT_USERS, VERDICTS

FIXTURE = Path(__file__).parent / "fixtures" / "kb_multiturn_context"
GOLDEN = FIXTURE / "conversations.jsonl"
TITLE_PREFIX = "[GOLDEN MT]"
FICTIONAL_UNITS = {"Orion", "Vega", "Lyra", "Draco"}


def _golden() -> list[dict[str, Any]]:
    with GOLDEN.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _documents() -> list[dict[str, Any]]:
    data = yaml.safe_load((FIXTURE / "documents.yaml").read_text(encoding="utf-8"))
    for doc in data["documents"]:
        doc["text"] = (FIXTURE / doc["file"]).read_text(encoding="utf-8")
    return data["documents"]


# ── fixture admissibility ────────────────────────────────────────────────────


def test_at_least_30_chains_and_every_kind_at_least_4():
    golden = _golden()
    assert len(golden) >= 30
    counts = {kind: sum(1 for c in golden if c["kind"] == kind) for kind in chain.CHAIN_KINDS}
    assert all(n >= 4 for n in counts.values()), counts
    assert {c["kind"] for c in golden} == set(chain.CHAIN_KINDS)
    assert all(chain.is_chain(c) and 2 <= len(c["turns"]) <= 3 for c in golden)


def test_every_turn_follows_the_golden_schema():
    golden = _golden()
    assert len({c["id"] for c in golden}) == len(golden)
    for conv in golden:
        assert conv["tenant"] in TENANT_USERS and conv["user"] and conv["category"]
        assert "sheet" not in (conv.get("source") or {})   # stays in excl_qa_sheet
        for turn in conv["turns"]:
            expect = turn["expect"]
            assert isinstance(turn["user"], str) and turn["user"].strip()
            assert expect["verdict"] in chain.OUTCOME_VERDICTS[expect["outcome"]]
            assert set(expect["accept"]) <= set(VERDICTS)
            assert not expect.get("reference_answer")
            assert all(isinstance(x, str) and x for x in expect["key_facts"] + expect["must_not"])
            if expect["outcome"] == chain.ANSWER:
                assert expect["cited_docs"], (conv["id"], turn["user"])
            else:
                assert expect["cited_docs"] == [] and expect["key_facts"] == []


def test_cited_documents_exist_and_are_marked_golden():
    documents = _documents()
    titles = {d["title"] for d in documents}
    assert all(t.startswith(TITLE_PREFIX) for t in titles)
    assert all(d["text"].startswith(f"# {d['title']}") and d["doc_code"] in d["text"]
               for d in documents)
    used = {t for c in _golden() for turn in c["turns"] for t in turn["expect"]["cited_docs"]}
    assert used == titles       # every document is exercised, nothing cites a ghost


def test_literal_key_facts_are_verbatim_in_a_citable_document():
    texts = {d["title"]: d["text"] for d in _documents()}
    for conv in _golden():
        for turn in conv["turns"]:
            expect = turn["expect"]
            if expect.get("derivation"):
                continue
            source = "\n".join(texts[t] for t in expect["cited_docs"])
            missing = [f for f in expect["key_facts"] if not gt.fact_in_text(f, source)]
            assert not missing, (conv["id"], turn["user"], missing)


def test_derived_facts_show_their_sum_and_every_calc_chain_has_one():
    for conv in _golden():
        derived = [t["expect"] for t in conv["turns"] if t["expect"].get("derivation")]
        for expect in derived:
            assert all(gt.fact_in_text(f, expect["derivation"]) for f in expect["key_facts"])
        if conv["kind"] == "calc_prior":
            assert derived and not conv["turns"][0]["expect"].get("derivation"), conv["id"]


def test_issue_2817_shape_is_a_chain():
    hits = [c for c in _golden() if c["kind"] == "switch_subject"
            and "có vợ sinh con" in c["turns"][0]["user"]
            and "nhân viên nữ" in c["turns"][1]["user"]]
    assert hits
    second = hits[0]["turns"][1]["expect"]
    assert second["outcome"] == chain.ANSWER and "có vợ sinh" in second["must_not"]
    assert "6 tháng" in second["key_facts"]


def test_ask_back_only_in_ambiguous_chains_and_unrelated_chains_change_document():
    for conv in _golden():
        outcomes = [t["expect"]["outcome"] for t in conv["turns"]]
        assert (chain.ASK_BACK in outcomes) == (conv["kind"] == "ambiguous"), conv["id"]
        if conv["kind"] == "unrelated_new":
            first, last = (set(t["expect"]["cited_docs"]) for t in
                           (conv["turns"][0], conv["turns"][-1]))
            assert not first & last and conv["turns"][-1]["expect"]["must_not"]


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(\+?84|0)[35789]\d{8}(?!\d)")
_ID_RUN = re.compile(r"(?<![\d.])\d{9,12}(?![\d.])")


@pytest.mark.parametrize("path", [GOLDEN, FIXTURE / "documents.yaml", FIXTURE / "README.md",
                                  *sorted((FIXTURE / "documents").glob("*.md"))],
                         ids=lambda p: p.name)
def test_fixture_is_pii_clean(path):
    text = path.read_text(encoding="utf-8")
    assert not _EMAIL.search(text) and not _PHONE.search(text) and not _ID_RUN.search(text)
    units = set(re.findall(r"Khối (\w+)", text)) - {"thì", "kia"}
    assert units <= FICTIONAL_UNITS, units


# ── chain metrics ────────────────────────────────────────────────────────────


def _done(expect: dict[str, Any]) -> dict[str, Any]:
    """A reply that satisfies ``expect`` exactly. #2871: showing a computed total is
    switched off (owner 2026-12-09), so the right reply to a turn that carries a
    ``derivation`` is the rule + the "chưa tính được" gap line, not the total."""
    if expect["outcome"] == chain.ANSWER:
        facts = ["có", kb_persona.partial_gap_line(kb_persona.CALC_GAP_ABOUT)] \
            if expect.get("derivation") else expect["key_facts"] or ["có"]
        reply = "Dạ, theo quy định: " + "; ".join(facts) + "."
        cites = [{"title": expect["cited_docs"][0], "snippet": reply}]
        return {"verdict": "answered", "reply": reply, "citations": cites}
    if expect["outcome"] == chain.ASK_BACK:
        return {"verdict": "needs_clarify", "reply": "Anh chị đang hỏi chế độ nào ạ?"}
    return {"verdict": "abstained", "reply": "Nội dung này em chưa có trong tài liệu ạ."}


def _perfect_run(golden):
    return [{"id": c["id"], "kind": c["kind"], "tenant": c["tenant"],
             "turns": [{"index": i, "user": t["user"], "done": _done(t["expect"])}
                       for i, t in enumerate(c["turns"])]} for c in golden]


def _score(golden, results):
    return scorer.score_run(golden, results, similarity=scorer.Similarity(enabled=False),
                            tone=scorer.Tone())["chains"]


def _turn(results, cid, index):
    return next(r for r in results if r["id"] == cid)["turns"][index]


def test_perfect_run_scores_every_chain_right():
    golden = _golden()
    overall = _score(golden, _perfect_run(golden))["overall"]
    assert overall["chains"] == len(golden)
    assert overall["chain_accuracy"] == overall["chain_accuracy_lenient"] == 1.0
    assert overall["off_topic"] == overall["off_topic_chains"] == 0
    assert overall["ask_back_rate_unambiguous"] == 0.0
    assert overall["ask_back_rate_ambiguous"] == 1.0


def test_subject_carried_over_is_off_topic_and_fails_the_chain():
    golden = _golden()
    results = _perfect_run(golden)
    turn = _turn(results, "mt_switch_subject_01", 1)
    turn["done"]["reply"] = "Nhân viên nữ có vợ sinh con được nghỉ 6 ngày."   # #2817
    chains = _score(golden, results)
    assert chains["overall"]["off_topic"] == 1
    failed = [c for c in chains["failures"] if c["conversation_id"] == "mt_switch_subject_01"]
    assert failed and failed[0]["failed_turns"] == [1]
    assert chains["by_kind"]["switch_subject"]["chain_accuracy"] < 1.0


def test_citation_outside_the_expected_documents_is_off_topic():
    golden = _golden()
    results = _perfect_run(golden)
    _turn(results, "mt_unrelated_new_01", 1)["done"]["citations"].append(
        {"title": "[GOLDEN MT] Chế độ khi sinh con theo giới tính"})
    overall = _score(golden, results)["overall"]
    assert overall["off_topic"] == 1 and overall["chain_accuracy"] < 1.0


def test_needless_ask_back_and_missing_ask_back_move_their_own_rates():
    golden = _golden()
    results = _perfect_run(golden)
    _turn(results, "mt_switch_unit_01", 1)["done"] = {"verdict": "needs_clarify",
                                                      "reply": "Khối nào ạ?"}
    _turn(results, "mt_ambiguous_02", 1)["done"] = {
        "verdict": "answered", "reply": "Dạ, 6 ngày.",
        "citations": [{"title": "[GOLDEN MT] Chế độ khi sinh con theo giới tính"}]}
    overall = _score(golden, results)["overall"]
    assert 0 < overall["ask_back_rate_unambiguous"] < 0.1
    assert overall["ask_back_rate_ambiguous"] == pytest.approx(4 / 5)
    assert overall["off_topic"] == 1          # answered where it should have asked
    assert overall["chain_accuracy"] == pytest.approx((len(golden) - 2) / len(golden), abs=1e-4)


def test_unreached_turn_fails_its_chain_and_unattempted_chains_are_not_scored():
    golden = _golden()
    results = _perfect_run(golden)[:10]
    results[0]["turns"] = results[0]["turns"][:1]           # run stopped after turn 1
    overall = _score(golden, results)["overall"]
    assert overall["chains"] == 10 and overall["unreached_turns"] == 1
    assert overall["chain_accuracy"] == 0.9


def test_golden_without_chains_has_an_empty_section():
    conv = {"id": "x", "kind": "direct", "tenant": "fptshop", "turns": [
        {"user": "q", "expect": {"verdict": "answered", "key_facts": []}}]}
    assert _score([conv], [{"id": "x", "turns": []}]) == {}


def test_same_doc_folds_case_diacritics_and_spacing():
    assert chain.same_doc("[golden mt]  Che do khi sinh con theo gioi tinh (v2)",
                          "[GOLDEN MT] Chế độ khi sinh con theo giới tính")
    assert not chain.same_doc("[GOLDEN MT] Nghỉ phép năm theo thâm niên",
                              "[GOLDEN MT] Chế độ khi sinh con theo giới tính")
    assert not chain.same_doc("", "[GOLDEN MT] Nghỉ phép năm theo thâm niên")


def test_report_renders_the_chain_section_and_compare_rows():
    golden = _golden()
    good = scorer.score_run(golden, _perfect_run(golden), tone=scorer.Tone(),
                            similarity=scorer.Similarity(enabled=False))
    page = report_mod.render(good, title="t", run_meta={})
    assert "Ngữ cảnh nhiều lượt" in page and "Chuỗi đúng (strict)" in page
    compare = report_mod.render_compare(good, good, name_a="a", name_b="b")
    assert "Lượt lạc đề" in compare
