"""Evidence-gate bake-off harness — labelled set, metrics, report (spec T-12).

Every candidate is injected, so the whole scoring + report path runs with local
fakes: **no paid API is ever called from a test**, and the one candidate that
would reach a network (``decision``) is asserted to report itself UNAVAILABLE in
the state the platform ships in (``LLM_DECISION_ENABLED`` unset — spec T-13).

The cost join runs against the REAL ``ai_invocations`` table on the PG lane,
because the thing that can break there is the SQL, not the arithmetic.

    bash tmp/pgtest.sh services/tests/test_kb_bakeoff.py -q -p no:cacheprovider
"""
from __future__ import annotations

import json
import math

import pytest

from services.runtime.ai.eval import kb_bakeoff as bakeoff
from services.runtime.ai.eval import kb_bakeoff_data as data
from services.runtime.ai.eval import kb_bakeoff_report as report_mod


def _item(item_id: str, *, sufficient: bool, text: str = "nội dung quy định đủ dài để tính là một đoạn bằng chứng") -> data.GateItem:
    return data.GateItem(
        id=item_id, question="câu hỏi?",
        passages=(data.passage(text, 1),), sufficient=sufficient)


def _fixed(name: str, scores: dict[str, float | None], *,
           threshold: float = 0.5, **kwargs) -> bakeoff.Candidate:
    """A candidate that replays pre-set scores — the test seam for the harness."""
    return bakeoff.Candidate(
        name=name, score=lambda item: scores.get(item.id), threshold=threshold,
        **kwargs)


# ── labelled set: the tracked synthetic pack ────────────────────────────────


def test_pack_items_carry_both_classes_with_real_passages():
    items = data.load_pack_items()
    positives = [i for i in items if i.sufficient]
    negatives = [i for i in items if not i.sufficient]
    assert len(positives) >= 10, "retrieval golden should yield the positives"
    assert len(negatives) >= 4, "the pack's negative cases should yield negatives"
    assert all(i.passages for i in items), "no item may have an empty pool"
    assert all(i.question.strip() for i in items)
    # Negatives are paired with PLAUSIBLE context, not an empty list — a gate
    # that only refuses "no hits" has learned nothing.
    assert all(any(p["text"].strip() for p in i.passages) for i in negatives)
    assert all(i.source == "synth" for i in items)


def test_positive_passage_actually_contains_the_gold_marker():
    """A positive is only a positive if the answer is in the passage."""
    from services.runtime.ai.eval.kb_golden_synth_pack import load_pack

    pack = load_pack()
    by_key = {doc.key: doc for doc in pack.documents}
    items = {i.id: i for i in data.load_pack_items()}
    checked = 0
    for spec in pack.retrieval:
        item = items.get(f"pos:{spec.id}")
        if item is None or spec.gold_document not in by_key:
            continue
        assert spec.gold_contains in item.passages[0]["text"]
        checked += 1
    assert checked >= 10


def test_paragraph_helpers_skip_headings_and_rules():
    markdown = "# Tiêu đề\n\n| a | b |\n\n" + "x" * 80
    blocks = data.paragraphs(markdown)
    assert blocks == ["x" * 80]
    assert data.paragraph_with(markdown, "x" * 10) == "x" * 80
    assert data.paragraph_with(markdown, "không có") == ""
    assert data.paragraph_with(markdown, "") == ""


# ── labelled set: local JSONL export ───────────────────────────────────────


def test_jsonl_loader_accepts_both_passage_shapes_and_skips_junk(tmp_path):
    path = tmp_path / "gate.jsonl"
    path.write_text("\n".join([
        json.dumps({"id": "a", "question": "q1",
                    "passages": ["đoạn một"], "sufficient": True}),
        json.dumps({"question": "q2",
                    "passages": [{"text": "đoạn hai", "doc_code": "QD-9"}],
                    "sufficient": False}),
        "{ not json",
        json.dumps({"question": "q3"}),          # missing label
        json.dumps({"sufficient": True}),        # missing question
        json.dumps(["not", "an", "object"]),
        "",
    ]), encoding="utf-8")
    items = data.load_jsonl_items(path)
    assert [i.id for i in items] == ["a", "gate.jsonl:2"]
    assert items[0].passages[0]["text"] == "đoạn một"
    assert items[1].passages[0]["doc_code"] == "QD-9"
    assert items[1].passages[0]["chunk_id"] == 1
    assert items[1].sufficient is False
    assert all(i.source == "jsonl" for i in items)


# ── metrics ─────────────────────────────────────────────────────────────────


def test_accuracy_and_refuse_precision_recall():
    items = [_item("p1", sufficient=True), _item("p2", sufficient=True),
             _item("n1", sufficient=False), _item("n2", sufficient=False)]
    # p1 ✓, p2 ✗ (refused an answerable one), n1 ✓, n2 ✗ (passed an unanswerable one)
    candidate = _fixed("fake", {"p1": 0.9, "p2": 0.1, "n1": 0.2, "n2": 0.8})
    summary = bakeoff.run_candidate(candidate, items)
    assert summary["accuracy"] == 0.5
    assert summary["judged"] == 4 and summary["skipped"] == 0
    # predicted refuse = {p2, n1}; of those 1 is truly unanswerable.
    assert summary["refuse_precision"] == 0.5
    # gold refuse = {n1, n2}; caught 1.
    assert summary["refuse_recall"] == 0.5


def test_unscored_items_are_skipped_not_counted_wrong():
    items = [_item("a", sufficient=True), _item("b", sufficient=False)]
    summary = bakeoff.run_candidate(_fixed("partial", {"a": 0.9}), items)
    assert summary["judged"] == 1 and summary["skipped"] == 1
    assert summary["accuracy"] == 1.0


def test_an_exploding_candidate_does_not_void_the_run():
    def boom(item):
        if item.id == "b":
            raise RuntimeError("model fell over")
        return 0.9

    items = [_item("a", sufficient=True), _item("b", sufficient=True)]
    summary = bakeoff.run_candidate(
        bakeoff.Candidate(name="flaky", score=boom), items)
    assert summary["errors"] == 1
    assert summary["judged"] == 1
    assert "RuntimeError" in summary["rows"][1]["error"]


def test_perfectly_calibrated_scores_have_near_zero_ece():
    rows = []
    # Bin 0.9-1.0: 10 items, 9 positive → observed 0.9, mean score 0.95-ish.
    for index in range(10):
        rows.append(bakeoff.Scored(
            item_id=f"hi{index}", gold=index < 9, score=0.9,
            predicted=True, latency_s=0.0))
    # Bin 0.1-0.2: 10 items, 1 positive → observed 0.1.
    for index in range(10):
        rows.append(bakeoff.Scored(
            item_id=f"lo{index}", gold=index < 1, score=0.1,
            predicted=False, latency_s=0.0))
    assert bakeoff.expected_calibration_error(rows) == pytest.approx(0.0, abs=0.01)


def test_a_binary_classifier_is_punished_by_ece():
    """1.0/0.0 with real-world error rates cannot be well calibrated — the whole
    argument for a logprobs-capable tier (ADR-0049 §5)."""
    rows = [bakeoff.Scored(item_id=f"a{i}", gold=i < 7, score=1.0,
                           predicted=True, latency_s=0.0) for i in range(10)]
    ece = bakeoff.expected_calibration_error(rows)
    assert ece is not None and ece > 0.25


def test_ece_is_none_when_nothing_was_scored():
    rows = [bakeoff.Scored(item_id="a", gold=True, score=None,
                           predicted=None, latency_s=0.0)]
    assert bakeoff.expected_calibration_error(rows) is None
    summary = bakeoff.summarise(bakeoff.Candidate(name="x", score=lambda i: None),
                                rows)
    assert summary["ece"] is None and summary["accuracy"] is None


def test_reliability_bins_cover_the_unit_interval_and_count_every_score():
    rows = [bakeoff.Scored(item_id=f"a{i}", gold=True, score=i / 10,
                           predicted=True, latency_s=0.0) for i in range(11)]
    bins = bakeoff.reliability_bins(rows)
    assert len(bins) == bakeoff.BINS
    assert bins[0]["lo"] == 0.0 and bins[-1]["hi"] == 1.0
    assert sum(b["count"] for b in bins) == 11
    assert bins[-1]["count"] == 2, "1.0 must land in the last bin, not overflow"


def test_scores_are_clamped_into_the_unit_interval():
    items = [_item("a", sufficient=True), _item("b", sufficient=False)]
    summary = bakeoff.run_candidate(_fixed("wild", {"a": 7.5, "b": -3.0}), items)
    assert summary["rows"][0]["score"] == 1.0
    assert summary["rows"][1]["score"] == 0.0


def test_latency_percentiles_are_reported():
    items = [_item(f"a{i}", sufficient=True) for i in range(5)]
    summary = bakeoff.run_candidate(
        _fixed("fast", {f"a{i}": 0.9 for i in range(5)}), items)
    assert summary["latency_p50"] >= 0.0
    assert summary["latency_p95"] >= summary["latency_p50"]


# ── run orchestration ───────────────────────────────────────────────────────


def test_run_scores_every_candidate_and_counts_the_classes():
    items = [_item("p", sufficient=True), _item("n", sufficient=False)]
    result = bakeoff.run(items, [
        _fixed("a", {"p": 0.9, "n": 0.1}),
        _fixed("b", {"p": 0.1, "n": 0.9}),
    ])
    assert result["items"] == 2
    assert result["positives"] == 1 and result["negatives"] == 1
    assert [c["candidate"] for c in result["candidates"]] == ["a", "b"]
    assert result["candidates"][0]["accuracy"] == 1.0
    assert result["candidates"][1]["accuracy"] == 0.0
    assert result["costs"] == {}, "no DB connection ⇒ no cost section"
    assert result["started"]


def test_decision_candidate_reports_itself_unavailable_in_degrade_mode(monkeypatch):
    """The shipped state (spec T-13): the bake-off runs and SAYS the decision
    model is missing, instead of silently reporting zeros for it."""
    monkeypatch.delenv("LLM_DECISION_ENABLED", raising=False)
    candidate = bakeoff.decision_candidate()
    assert candidate.name == "decision"
    assert "LLM_DECISION_ENABLED" in candidate.unavailable
    summary = bakeoff.run_candidate(candidate, [_item("p", sufficient=True)])
    assert summary["unavailable"]
    assert summary["accuracy"] is None and summary["skipped"] == 1


def test_default_candidate_set_is_the_three_from_the_adr(monkeypatch):
    monkeypatch.delenv("LLM_DECISION_ENABLED", raising=False)
    names = [c.name.split(":")[0] for c in bakeoff.default_candidates()]
    assert names == ["e5_knn", "decision", "light_llm"]


def test_e5_knn_baseline_scores_through_the_configured_provider():
    """Needs no decision model and no network: the embedding provider is the
    platform's own (mock backend in CI), so the baseline always runs."""
    candidate = bakeoff.e5_knn_candidate()
    summary = bakeoff.run_candidate(candidate, [
        _item("a", sufficient=True), _item("b", sufficient=False)])
    assert summary["judged"] == 2
    assert all(0.0 <= row["score"] <= 1.0 for row in summary["rows"])


def test_e5_knn_skips_an_item_with_no_passage_text():
    item = data.GateItem(id="empty", question="q",
                         passages=(data.passage("", 1),), sufficient=True)
    summary = bakeoff.run_candidate(bakeoff.e5_knn_candidate(), [item])
    assert summary["skipped"] == 1 and summary["errors"] == 0


# ── cost join (real ai_invocations) ─────────────────────────────────────────


def test_cost_is_summed_from_ai_invocations(pg_conn):
    from services.time_utils import utc_now_iso

    since = utc_now_iso()
    with pg_conn.cursor() as cur:
        for index, (feature, cost) in enumerate((
                ("decision.evidence_gate", 0.000012),
                ("decision.evidence_gate", 0.000008),
                ("kb_gate_classify", 0.004),
                ("some.other.feature", 9.99))):
            cur.execute(
                "INSERT INTO ai_invocations (invocation_id, tenant_id, feature, "
                "model, model_tier, input_tokens, output_tokens, latency_ms, "
                "status, cost_usd, created_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (f"ai_bake_{index}", "synthetic", feature, "m", "decision",
                 100, 1, 42, "success", cost, since))
    pg_conn.commit()

    gate_cost = bakeoff.cost_for_features(
        pg_conn, ("decision.evidence_gate",), since_iso=since)
    assert gate_cost["calls"] == 2
    assert gate_cost["cost_usd"] == pytest.approx(0.00002, abs=1e-9)
    assert gate_cost["tokens_in"] == 200 and gate_cost["tokens_out"] == 2
    # The other feature's spend must not leak into the candidate's number.
    assert bakeoff.cost_for_features(
        pg_conn, ("kb_gate_classify",), since_iso=since)["cost_usd"] == 0.004
    assert bakeoff.cost_for_features(pg_conn, (), since_iso=since)["calls"] == 0


def test_run_attaches_cost_only_for_candidates_that_declare_features(pg_conn):
    result = bakeoff.run(
        [_item("p", sufficient=True)],
        [_fixed("free", {"p": 0.9}),
         _fixed("paid", {"p": 0.9}, cost_features=("decision.evidence_gate",))],
        conn=pg_conn)
    assert "free" not in result["costs"]
    assert result["costs"]["paid"]["calls"] >= 0


# ── report ──────────────────────────────────────────────────────────────────


@pytest.fixture
def rendered(monkeypatch) -> str:
    monkeypatch.delenv("LLM_DECISION_ENABLED", raising=False)
    items = [_item("p1", sufficient=True), _item("p2", sufficient=True),
             _item("n1", sufficient=False), _item("n2", sufficient=False)]
    result = bakeoff.run(items, [
        _fixed("e5_knn", {"p1": 0.95, "p2": 0.6, "n1": 0.1, "n2": 0.2}),
        _fixed("light_llm", {"p1": 1.0, "p2": 0.0, "n1": 0.0, "n2": 1.0}),
        bakeoff.decision_candidate(),
    ])
    return report_mod.render(result)


def test_report_is_self_contained_with_no_external_dependency(rendered):
    assert rendered.startswith("<!DOCTYPE html>")
    for forbidden in ("http://", "https://", "mermaid", "<script"):
        assert forbidden not in rendered, f"report must not reference {forbidden}"


def test_report_supports_light_and_dark_through_css_variables(rendered):
    assert "prefers-color-scheme:dark" in rendered
    assert "--bg:" in rendered and "var(--ink)" in rendered


def test_report_draws_reliability_bars_as_inline_svg(rendered):
    assert "<svg" in rendered and "</svg>" in rendered
    assert "<rect" in rendered
    assert "Reliability diagram" in rendered


def test_report_states_a_skipped_candidate_instead_of_showing_zeros(rendered):
    assert "SKIPPED" in rendered
    assert "LLM_DECISION_ENABLED" in rendered


def test_report_shows_every_candidate_and_the_disagreements(rendered):
    assert "e5_knn" in rendered and "light_llm" in rendered
    assert "Điểm bất đồng" in rendered
    # n2: e5_knn refuses (0.2) while light_llm passes it (1.0).
    assert "n2" in rendered


def test_report_handles_a_run_where_nothing_could_be_scored(monkeypatch):
    monkeypatch.delenv("LLM_DECISION_ENABLED", raising=False)
    result = bakeoff.run([_item("p", sufficient=True)],
                         [bakeoff.decision_candidate()])
    html = report_mod.render(result)
    assert "No candidate produced a score." in html
    assert "nothing to diff" in html


def test_reliability_svg_marks_empty_bins_without_drawing_a_bar():
    bins = bakeoff.reliability_bins([
        bakeoff.Scored(item_id="a", gold=True, score=0.95, predicted=True,
                       latency_s=0.0)])
    svg = report_mod._reliability_svg(bins)
    assert svg.count("<rect") == 1
    assert svg.count("<line") >= bakeoff.BINS - 1


# ── CLI ─────────────────────────────────────────────────────────────────────


def test_cli_writes_json_and_html_without_touching_a_database(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_DECISION_ENABLED", raising=False)
    out = tmp_path / "run"
    code = bakeoff.main(["--out", str(out), "--no-cost", "--candidates", "e5_knn"])
    assert code == 0
    payload = json.loads((out / "bakeoff.json").read_text(encoding="utf-8"))
    assert payload["items"] > 0
    assert [c["candidate"] for c in payload["candidates"]] == ["e5_knn"]
    assert (out / "bakeoff.html").read_text(encoding="utf-8").startswith("<!DOCTYPE")


def test_cli_reports_an_empty_labelled_set_instead_of_a_green_run(tmp_path):
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    assert bakeoff.main(["--jsonl", str(empty), "--no-cost",
                         "--out", str(tmp_path / "x")]) == 2


def test_percentile_edges():
    assert bakeoff._percentile([], 50) == 0.0
    assert bakeoff._percentile([1.5], 95) == 1.5
    assert bakeoff._percentile([1.0, 2.0, 3.0, 4.0], 50) == pytest.approx(
        3.0, abs=1.0)
    assert not math.isnan(bakeoff._percentile([0.1, 0.2], 95))
