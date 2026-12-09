"""T-2 — scoring the FAQ-generation golden (spec kb-faq-admin-restore R-1).

Pinned here, on a synthetic golden (no HR text, no model, no network):

* a run that reproduces the v2 reference passes every gate (exit 0);
* ANY gated threshold miss exits ≠ 0 — a heading-only answer, a question that lost
  its "level" qualifier, a same-document near-duplicate, an ungrounded span, the
  negative document producing FAQ, and an unmeasured ``max_tokens`` count
  (NOT_CHECKABLE is never a pass);
* scoring the same run dir twice gives a byte-identical ``scores.json``;
* a row the gate HELD as a duplicate (R-4) is not counted as served;
* heading-only / self-contained use the PRODUCTION detectors, so a real gate verdict
  and the golden cannot disagree;
* report + ``--compare`` render.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.runtime.ai.eval import kb_faq_golden_data as gd
from services.runtime.ai.eval import kb_faq_golden_report as report
from services.runtime.ai.eval import kb_faq_golden_score as score

_POLICY = ("Điều 1. Chế độ hỗ trợ cho CBNV level 2 và level 4\n"
           "1. Đối với CBNV level 2:\n"
           "CBNV có thâm niên từ 5 năm trở lên được hưởng chế độ hỗ trợ.\n\n"
           "Điều 2. Hiệu lực\n"
           "Quy định có hiệu lực kể từ ngày ký và áp dụng cho toàn công ty.")
_SPAN_1 = "CBNV có thâm niên từ 5 năm trở lên được hưởng chế độ hỗ trợ."
_SPAN_2 = "Quy định có hiệu lực kể từ ngày ký và áp dụng cho toàn công ty."


class BagEmbedder:
    """Deterministic test double: token-hash bag of words (identical text ⇒ cosine 1)."""

    model_id = "test-bag-v1"

    def embed(self, texts: list[str], kind: str) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * 64
            for token in gd.norm_text(text).split():
                vec[int(hashlib.sha256(token.encode()).hexdigest(), 16) % 64] += 1.0
            out.append(vec)
        return out


def _faq(fid: int, question: str, span: str, ord_: int, path: str,
         status: str = "candidate") -> dict:
    return {"id": fid, "question": question, "answer": span, "answer_spans": [span],
            "section_ord": ord_, "section_path": path, "status": status}


GOOD = [_faq(1, "Điều kiện thâm niên để CBNV level 2 được hưởng chế độ hỗ trợ là gì?",
             _SPAN_1, 1, "Điều 1 › Khoản 1"),
        _faq(2, "Quy định có hiệu lực từ khi nào?", _SPAN_2, 2, "Điều 2")]


@pytest.fixture()
def golden(tmp_path: Path) -> dict:
    """A 2-document golden (one positive + the negative) in a temp data dir."""
    data_dir, run_dir = tmp_path / "data", tmp_path / "run-a"
    sections = gd.sections_from_content("doc-001", _POLICY)
    gd.write_json(data_dir / gd.rel_sections("doc-001"), sections)
    gd.write_json(data_dir / gd.rel_sections("doc-009"), [])
    refs = [{**f, "section": sections[f["section_ord"]]["id"], "edited": False,
             "status": "published"} for f in GOOD]
    gd.write_json(data_dir / gd.rel_references("doc-001"),
                  {"v2_sonnet": refs, "v2_gemma": [], "v3_gemma": []})
    gd.write_json(data_dir / gd.rel_references("doc-009"),
                  {"v2_sonnet": [], "v2_gemma": [], "v3_gemma": []})
    manifest = {
        "documents": [
            {"key": "doc-001", "kind": "pdf", "role": "positive", "v3_id": 1,
             "sections": len(sections), "sonnet_reference_from": "doc-001",
             "sonnet_reference_mode": "own"},
            {"key": "doc-009", "kind": "url-stub", "role": "negative", "v3_id": 9,
             "sections": 0, "sonnet_reference_from": None, "sonnet_reference_mode": None}],
        "pairs": [], "version": 1}
    manifest_path = tmp_path / "manifest.json"
    gd.write_json(manifest_path, manifest)
    heldout_path = tmp_path / "heldout.json"
    gd.write_json(heldout_path, {"aspects": {
        sections[0]["id"]: [],
        sections[1]["id"]: ["điều kiện thâm niên CBNV level được hưởng chế độ hỗ trợ"],
        sections[2]["id"]: ["quy định có hiệu lực từ khi nào"]}})
    return {"data": data_dir, "run": run_dir, "manifest": manifest_path,
            "heldout": heldout_path, "sections": sections}


def _write_run(g: dict, faqs: list[dict], *, hits: int | None = 0,
               negative: dict | None = None, gate_log: list[dict] | None = None) -> None:
    run = g["run"]
    run.mkdir(parents=True, exist_ok=True)
    rows = [{"key": "doc-001", "job_status": "ready", "document_status": "ready",
             "faqs": faqs, "gate_log": gate_log or [],
             "sections": [{"ord": s["ord"], "section_path": s["path"], "text": s["text"]}
                          for s in g["sections"]]},
            {"key": "doc-009", "job_status": "failed", "document_status": "failed",
             "faqs": [], "sections": [], **(negative or {})}]
    (run / "results.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    gd.write_json(run / "run.json", {"max_tokens_hits": hits})
    gd.write_json(run / "variant.json", {"kb_settings": {
        "kb.faq.near_dup_tau": {"value": 0.9, "source": "default"},
        "kb.faq.answer_min_words": {"value": 2, "source": "default"}}})


def _score(g: dict, *extra: str) -> int:
    return score.main(["--run", str(g["run"]), "--manifest", str(g["manifest"]),
                       "--data-dir", str(g["data"]), "--heldout", str(g["heldout"]), *extra],
                      embedder=BagEmbedder())


def _gates(g: dict) -> dict:
    return {r["metric"]: r["status"]
            for r in gd.read_json(g["run"] / "scores.json")["gates"]}


def test_a_run_reproducing_v2_passes_every_gate(golden):
    _write_run(golden, GOOD)
    assert _score(golden) == 0
    scores = gd.read_json(golden["run"] / "scores.json")
    assert scores["overall"]["v2_coverage"] == 1.0
    assert scores["overall"]["self_contained_rate"] == 1.0
    assert scores["overall"]["negative_rejected"] == 1.0
    assert scores["embedding_model"] == "test-bag-v1"
    assert all(f["status"] == "PASS" for f in scores["floors_vs_sonnet"])


def test_scoring_twice_is_byte_identical(golden):
    _write_run(golden, GOOD)
    _score(golden)
    first = (golden["run"] / "scores.json").read_bytes()
    _score(golden)
    assert (golden["run"] / "scores.json").read_bytes() == first


@pytest.mark.parametrize("faqs, metric", [
    # RCA FAQ 3998: the answer is only the lead-in line
    ([*GOOD, _faq(3, "Chế độ này áp dụng cho đối tượng nào?", "1. Đối với CBNV level 2:",
                  1, "Điều 1 › Khoản 1")], "heading_only_rate"),
    # RCA FAQ 3999: the question dropped "level 2"
    ([_faq(1, "Điều kiện để được hưởng chế độ hỗ trợ là gì?", _SPAN_1, 1, "Điều 1 › Khoản 1"),
      GOOD[1]], "self_contained_rate"),
    # same-document near-duplicate, both served
    ([*GOOD, _faq(4, "Quy định có hiệu lực từ khi nào?", _SPAN_2, 2, "Điều 2")],
     "intra_doc_duplicate_rate"),
    # a span that is not in the source
    ([*GOOD, _faq(5, "Ai ký quyết định này?", "Tổng giám đốc ký.", 2, "Điều 2")],
     "grounded_rate"),
    # v2 coverage: the run lost both reference questions
    ([_faq(6, "Quy định áp dụng cho ai?", _SPAN_2, 2, "Điều 2")], "v2_coverage"),
])
def test_any_threshold_miss_exits_non_zero(golden, faqs, metric):
    _write_run(golden, faqs)
    assert _score(golden) == 1
    assert _gates(golden)[metric] == "FAIL"


def test_negative_document_with_faq_fails(golden):
    _write_run(golden, GOOD, negative={"job_status": "ready", "document_status": "ready",
                                       "faqs": [GOOD[0]]})
    assert _score(golden) == 1
    assert _gates(golden)["negative_rejected"] == "FAIL"


def test_unmeasured_max_tokens_is_not_checkable_and_fails(golden):
    _write_run(golden, GOOD, hits=None)
    assert _score(golden) == 1
    assert _gates(golden)["max_tokens_hits"] == "NOT_CHECKABLE"


def test_only_new_document_preserves_previous_run_truncations(golden, monkeypatch):
    from services.runtime.ai.eval import kb_faq_golden_run as run

    _write_run(golden, GOOD, hits=3)
    data = golden["data"]
    gd.write_json(data / gd.rel_meta(), {})
    out = golden["run"]
    results = out / "results.jsonl"
    first, _ = results.read_text(encoding="utf-8").splitlines()
    results.write_text(first + "\n", encoding="utf-8")
    monkeypatch.setattr(run, "ensure_isolation", AsyncMock(return_value={}))
    monkeypatch.setattr(run, "scrape", AsyncMock(side_effect=[100, 102, None, None]))
    document = AsyncMock(return_value={"key": "doc-009", "job_status": "ready", "elapsed_s": 0})
    monkeypatch.setattr(run, "run_document", document)
    args = SimpleNamespace(
        manifest=golden["manifest"], data_dir=data, out=out, only=["doc-009"], limit=None,
        base_url="http://localhost", user="test", http_timeout=1, worker_metrics_url=None,
        doc_timeout_s=1, poll_s=0, settle_s=0, zero_wait_s=0, keep=False,
    )
    assert asyncio.run(run.execute(args, "test"))["max_tokens_hits"] == 5
    assert asyncio.run(run.execute(args, "test"))["max_tokens_hits"] == 5
    assert document.await_count == 1


@pytest.mark.parametrize("settle", ["timeout", "truncated"])
def test_incomplete_derive_blocks_the_release_gate(golden, settle):
    from services.runtime.ai.eval.kb_release_check_faq import grade

    _write_run(golden, GOOD, negative={"settle": settle})
    assert _score(golden) == 1
    scores = gd.read_json(golden["run"] / "scores.json")
    assert scores["overall"]["settle"] == {settle: 1}
    assert any(row["metric"] == "incomplete_derives" and row["status"] == "NOT_CHECKABLE"
               for row in grade(scores, {}))


def test_max_tokens_hit_fails(golden):
    _write_run(golden, GOOD, hits=1)
    assert _score(golden) == 1
    assert _gates(golden)["max_tokens_hits"] == "FAIL"


def test_duplicate_held_by_the_gate_is_not_served(golden):
    dup = _faq(4, "Quy định có hiệu lực từ khi nào?", _SPAN_2, 2, "Điều 2")
    _write_run(golden, [*GOOD, dup], gate_log=[
        {"id": 1, "subject_kind": "faq", "subject_id": 4, "reason_code": "duplicate"}])
    assert _score(golden) == 0
    assert gd.read_json(golden["run"] / "scores.json")["overall"]["served_total"] == 2


def test_missing_document_is_not_checkable_unless_partial(golden):
    _write_run(golden, GOOD)
    lines = (golden["run"] / "results.jsonl").read_text(encoding="utf-8").splitlines()
    (golden["run"] / "results.jsonl").write_text(lines[0] + "\n", encoding="utf-8")
    assert _score(golden) == 1  # the negative case was not run
    assert _score(golden, "--allow-partial") == 1  # …and its gate is then unmeasured
    assert _gates(golden)["negative_rejected"] == "NOT_CHECKABLE"


def test_no_embedding_makes_coverage_not_checkable(golden):
    _write_run(golden, GOOD)
    report_ = score.score_run(
        golden["run"], manifest=gd.read_json(golden["manifest"]), data_dir=golden["data"],
        heldout=gd.read_json(golden["heldout"]), config=score.gm.load_config(),
        embedder=None)
    status = {r["metric"]: r["status"] for r in report_["gates"]}
    assert status["v2_coverage"] == "NOT_CHECKABLE"
    assert report_["verdict"] == "FAIL"


def test_no_results_is_exit_two(tmp_path):
    assert score.main(["--run", str(tmp_path)], embedder=BagEmbedder()) == 2


def test_report_and_compare_render(golden, tmp_path):
    _write_run(golden, GOOD)
    _score(golden)
    out = tmp_path / "r.html"
    assert report.main(["--run", str(golden["run"]), "--out", str(out),
                        "--manifest", str(golden["manifest"]),
                        "--data-dir", str(golden["data"])]) == 0
    assert "PASS" in out.read_text(encoding="utf-8")
    second = tmp_path / "run-b"
    second.mkdir()
    (second / "scores.json").write_bytes((golden["run"] / "scores.json").read_bytes())
    cmp_out = tmp_path / "c.html"
    assert report.main(["--compare", str(golden["run"]), str(second),
                        "--out", str(cmp_out)]) == 0
    assert "v2-Sonnet" in cmp_out.read_text(encoding="utf-8")


def test_runner_reads_the_max_tokens_counter_or_reports_unknown():
    from services.runtime.ai.eval.kb_faq_golden_run import parse_metric

    text = ("# HELP agentos_kb_derive_max_tokens_hit_total x\n"
            "agentos_kb_derive_max_tokens_hit_total{feature=\"kb_derive\"} 2.0\n"
            "agentos_kb_derive_max_tokens_hit_total_created 1.7e9\n")
    assert parse_metric(text) == 2.0
    # a worker without the series is UNKNOWN (→ NOT_CHECKABLE), never 0
    assert parse_metric("other_metric 1\n") is None


def test_missing_live_similarity_cutoff_is_not_checkable(golden):
    """R-26: the cut-off is a KB setting, never a thresholds.yaml fallback — a run that
    did not record it cannot grade same-document duplicates."""
    _write_run(golden, GOOD)
    gd.write_json(golden["run"] / "variant.json", {"kb_settings": {}})
    assert _score(golden) == 1
    assert _gates(golden)["intra_doc_duplicate_rate"] == "NOT_CHECKABLE"


class _FakeEval:
    """``EvalClient`` double: one ``(faq_total, gate_entries, status)`` per poll."""

    user = "admin.platform"

    def __init__(self, states):
        self.states, self.i = list(states), -1

    async def json(self, method, path, **_kw):
        if path.startswith("/kb/documents/"):
            self.i = min(self.i + 1, len(self.states) - 1)
            faqs, _, status = self.states[self.i]
            return {"status": status, "processing": {"faq_total": faqs}}
        _, gates, _ = self.states[self.i]
        own = [{"document_id": 7, "id": 0, "actor": self.user}]  # the runner's category PATCH
        return {"entries": own + [{"document_id": 7, "id": n + 1, "actor": "system"}
                                  for n in range(gates)]}


def _settle(states, hits=None, **kw):
    import asyncio

    from services.runtime.ai.eval import kb_faq_golden_run as run

    t = {"now": 0.0}

    async def sleep(s):
        t["now"] += s

    counter = None
    if hits is not None:
        seq = iter(hits)

        async def counter():
            return next(seq, hits[-1])

    args = {"deadline": 10_000.0, "poll_s": 10.0, "settle_s": 30.0, "zero_wait_s": 300.0,
            **kw}
    return asyncio.run(run._settle(_FakeEval(states), 7, args["deadline"], args["poll_s"],
                                   args["settle_s"], args["zero_wait_s"],
                                   clock=lambda: t["now"], sleep=sleep, hits=counter))


def test_settle_waits_through_a_long_silent_derive():
    """kb_derive publishes at the END: 0 FAQ for minutes must NOT read as done."""
    states = [(0, 0, "ready")] * 20 + [(5, 6, "ready")]
    out = _settle(states)
    assert out == {"settle": "yielded", "derive_s": 200.0, "truncations": None}


def test_never_yielding_document_is_recorded_as_zero_yield_not_a_pass():
    assert _settle([(0, 0, "ready")])["settle"] == "zero_yield"
    assert _settle([(0, 0, "ready")], deadline=50.0)["settle"] == "timeout"
    assert _settle([(0, 0, "incomplete")])["settle"] == "document_not_ready"


def test_scorer_and_r4_gate_agree_on_which_pairs_are_duplicates():
    """The scorer's duplicate count IS ``faq_derived.select_batch_holds`` on the same
    pairs: a rank-qualified family ("level 2/3/4") is NOT a duplicate, a reworded twin is."""
    from services.runtime.ai.eval import kb_faq_golden_metrics as gm
    from services.runtime.knowledge.faq_derived import select_batch_holds

    faqs = [
        {"id": 1, "question": "Điều kiện để CBNV level 2 được hưởng FPT Care là gì?",
         "answer": "Thâm niên từ 5 năm trở lên."},
        {"id": 2, "question": "Điều kiện để CBNV level 3 được hưởng FPT Care là gì?",
         "answer": "Thâm niên từ 2 năm trở lên."},
        {"id": 3, "question": "Quy định có hiệu lực từ khi nào?",
         "answer": "Kể từ ngày ký."},
        {"id": 4, "question": "quy định có hiệu lực từ khi nào?",  # same words, re-cased
         "answer": "Kể từ ngày ký."}]
    cache = gm.VectorCache(BagEmbedder())
    out = gm.near_duplicates(faqs, cache, tau=0.9)
    vecs = cache.vectors(f["question"] for f in faqs)
    pairs = [{"a": a["id"], "b": b["id"],
              "sim": gm.cosine(vecs[a["question"]], vecs[b["question"]])}
             for i, a in enumerate(faqs) for b in faqs[i + 1:]]
    gate = select_batch_holds(faqs, pairs, 0.9)
    assert out["near_dup_ids"] == sorted(str(i) for i in gate)
    assert len(out["near_dup_ids"]) == 1 and out["near_dup_ids"][0] in {"3", "4"}
    sim_levels = gm.cosine(vecs[faqs[0]["question"]], vecs[faqs[1]["question"]])
    assert sim_levels >= 0.9  # alike enough to be held — kept only by the qualifier rule


def test_truncation_ends_the_zero_yield_wait_early_and_is_recorded():
    """The worker's max_tokens-hit counter rose while the document produced nothing:
    recorded as ``truncated`` after ``settle_s`` — detection, never a passing 0."""
    out = _settle([(0, 0, "ready")], hits=[3.0, 3.0, 4.0, 5.0])
    assert out["settle"] == "truncated" and out["truncations"] == 2


def test_a_truncated_section_does_not_cut_a_document_that_still_yields():
    states = [(0, 0, "ready")] * 3 + [(4, 5, "ready")]
    out = _settle(states, hits=[0.0, 1.0])
    assert out["settle"] == "yielded" and out["truncations"] == 1
