"""D5+D6+D7 unit tests — generic config-driven fetch, report/sink, and pipeline.

Pure-logic + in-memory sink (no LLM, no real DB): D5 fetch reads a tmp xlsx and the
sampler is asserted DETERMINISTIC; D6 builds the qa_scores row shape, aggregates by
owner, and the memory sink is idempotent; D7 chains all four configs end-to-end with a
MOCKED evaluate (no LLM) → rows + aggregates. Provider-swap is proven config-only.

Standalone-runnable (like Stage 1):

    PYTHONPATH=<repo> AGENTOPS_TEST_PG_URL=<dsn> \
        .venv/bin/python -m pytest services/tests/test_scoring_pipeline.py -n0 -q
"""
from __future__ import annotations

from pathlib import Path

import pytest

from services.runtime.scoring import (
    CONVERSATION_QA_CAPABILITY,
    InputConfig,
    MemoryScoreSink,
    ModelConfig,
    OutputConfig,
    PipelineConfig,
    SamplingConfig,
    ScoringPipeline,
    aggregate,
    aggregate_scores,
    build_score_row,
    fetch_conversations,
    list_scoring_capabilities,
    pharma_chat_v1,
    rows_to_csv,
    sample_records,
)
from services.runtime.scoring.fetch import ConversationRecord


# ── helpers ───────────────────────────────────────────────────────────────────


def _make_xlsx(path: Path, rows: list[dict]) -> None:
    """Write a minimal workbook with the real case's columns."""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    cols = ["sender_id", "full_conversation", "supporter_email", "team_leader_email"]
    ws.append(cols)
    for r in rows:
        ws.append([r.get(c, "") for c in cols])
    wb.save(path)


def _xlsx_input(path: Path, **sampling) -> InputConfig:
    return InputConfig.from_dict({
        "source": "xlsx",
        "conn": {"path": str(path)},
        "fields": {"id": "sender_id", "text": "full_conversation",
                   "owner": "supporter_email", "group": "team_leader_email"},
        "sampling": sampling or {"mode": "census"},
    })


def _recs(n: int, owner_cycle: list[str] | None = None) -> list[ConversationRecord]:
    owners = owner_cycle or ["a@x", "b@x"]
    return [
        ConversationRecord(id=f"c{i:02d}", text=f"conv {i}", owner=owners[i % len(owners)],
                           group_key=f"g{i % 2}")
        for i in range(n)
    ]


# ── D5: fetch (xlsx) + field mapping ────────────────────────────────────────


def test_fetch_xlsx_maps_fields(tmp_path):
    xlsx = tmp_path / "cases.xlsx"
    _make_xlsx(xlsx, [
        {"sender_id": "s1", "full_conversation": "hello", "supporter_email": "sup1@x",
         "team_leader_email": "tl1"},
        {"sender_id": "s2", "full_conversation": "world", "supporter_email": "sup2@x",
         "team_leader_email": "tl2"},
    ])
    recs = fetch_conversations(_xlsx_input(xlsx))
    assert [r.id for r in recs] == ["s1", "s2"]
    assert recs[0].text == "hello" and recs[0].owner == "sup1@x" and recs[0].group_key == "tl1"
    # raw row preserved for stratify-by-any-column
    assert recs[1].raw["team_leader_email"] == "tl2"


def test_fetch_missing_required_field_raises(tmp_path):
    from services.runtime.scoring import FetchConfigError

    with pytest.raises(FetchConfigError):
        InputConfig.from_dict({"source": "xlsx", "conn": {"path": "x"},
                               "fields": {"text": "full_conversation"}})  # no id


def test_fetch_s3_api_not_implemented():
    cfg = InputConfig.from_dict({"source": "s3", "conn": {}, "fields": {"id": "i", "text": "t"}})
    with pytest.raises(NotImplementedError):
        fetch_conversations(cfg)


# ── D5: deterministic sampling ───────────────────────────────────────────────


def test_sampling_census_returns_all_sorted():
    recs = _recs(5)
    out = sample_records(recs, SamplingConfig(mode="census"))
    assert [r.id for r in out] == ["c00", "c01", "c02", "c03", "c04"]


def test_sampling_random_deterministic_and_sized():
    recs = _recs(10)
    a = sample_records(recs, SamplingConfig(mode="random", rate=0.5, seed=7))
    b = sample_records(recs, SamplingConfig(mode="random", rate=0.5, seed=7))
    assert [r.id for r in a] == [r.id for r in b]  # deterministic
    assert len(a) == 5  # ceil(0.5*10)
    # a different seed is allowed to differ; assert it stays a valid subset in id order
    c = sample_records(recs, SamplingConfig(mode="random", rate=0.5, seed=99))
    assert [r.id for r in c] == sorted(r.id for r in c)
    assert all(r.id in {x.id for x in recs} for r in c)


def test_sampling_stratified_per_bucket_deterministic():
    recs = _recs(8, owner_cycle=["owner_a", "owner_b"])  # 4 each
    a = sample_records(recs, SamplingConfig(mode="stratified", rate=0.5, strata="owner", seed=3))
    b = sample_records(recs, SamplingConfig(mode="stratified", rate=0.5, strata="owner", seed=3))
    assert [r.id for r in a] == [r.id for r in b]  # deterministic
    by_owner: dict[str, int] = {}
    for r in a:
        by_owner[r.owner] = by_owner.get(r.owner, 0) + 1
    assert by_owner == {"owner_a": 2, "owner_b": 2}  # ceil(0.5*4) per stratum


def test_sampling_stratified_requires_strata():
    from services.runtime.scoring import FetchConfigError

    with pytest.raises(FetchConfigError):
        SamplingConfig(mode="stratified", rate=0.5).validate()


# ── D6: report row shape + aggregates + CSV ──────────────────────────────────


def _score(intent: str, per_step: dict, *, comm=0.0, crit=0.0):
    r = pharma_chat_v1()
    return aggregate(rubric=r, intent=intent, per_step=per_step,
                     communication_deduction=comm, critical_pct=crit)


def test_build_score_row_shape():
    per_step = {"buoc1": {"score": 1}, "buoc2": {"score": 1.5}, "buoc3": {"score": 2},
                "buoc4": {"score": 1}, "xu_ly_tinh_huong": {"score": 3}}
    res = _score("tu_van_mua", per_step, comm=0.5)
    row = build_score_row(res, conversation_id="c1", rubric_id="pharma_chat_v1",
                          owner="sup@x", group_key="tl", model="qwen", run_id="run1")
    assert row.conversation_id == "c1" and row.owner == "sup@x" and row.model == "qwen"
    assert row.total == res.total and row.max_total == 10
    # per_step JSONB carries every rubric step with score/max/applicable/evidence
    assert set(row.per_step.keys()) == set(pharma_chat_v1().step_ids())
    assert row.per_step["buoc1"]["applicable"] is True
    assert set(row.per_step["buoc1"].keys()) == {"score", "max", "applicable", "evidence"}


def test_aggregate_scores_by_owner():
    rows = [
        build_score_row(_score("tu_van_mua", {"buoc1": {"score": 1}}), conversation_id="c1",
                        rubric_id="r", owner="A", run_id="run"),
        build_score_row(_score("tu_van_mua", {"buoc1": {"score": 1}}, crit=100),
                        conversation_id="c2", rubric_id="r", owner="A", run_id="run"),
        build_score_row(_score("tu_van_mua", {"buoc1": {"score": 1}}), conversation_id="c3",
                        rubric_id="r", owner="B", run_id="run"),
    ]
    aggs = {a.key: a for a in aggregate_scores(rows, by="owner")}
    assert aggs["A"].count == 2 and aggs["B"].count == 1
    assert aggs["A"].critical_pct == 50.0  # 1 of 2 rows critical
    assert aggs["B"].critical_pct == 0.0
    # A's second row is zeroed by critical → its avg is lower than B's single full row
    assert aggs["A"].avg_total < aggs["B"].avg_total


def test_rows_to_csv_header_and_rows():
    rows = [build_score_row(_score("tu_van_mua", {"buoc1": {"score": 1}}),
                            conversation_id="c1", rubric_id="r", owner="A", run_id="run")]
    csv_text = rows_to_csv(rows)
    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("conversation_id,owner,group_key,intent,total")
    assert "c1,A," in lines[1]


def test_memory_sink_idempotent():
    sink = MemoryScoreSink()
    row = build_score_row(_score("tu_van_mua", {"buoc1": {"score": 1}}),
                          conversation_id="c1", rubric_id="r", owner="A", run_id="run1")
    sink.write([row])
    sink.write([row])  # same (run_id, conversation_id) → overwrite, not duplicate
    persisted = sink.read("run1")
    assert len(persisted) == 1 and persisted[0]["conversation_id"] == "c1"


# ── D7: pipeline chains configs end-to-end with a MOCKED evaluate ────────────


def _mock_evaluate(text, rubric, *, tier="standard", intent=None, service=None, **kw):
    """Deterministic canned judge — no LLM. Full marks except buoc2 half; case 'bad'
    triggers a điểm-liệt so the pipeline's critical path is exercised too."""
    per_step = {s.id: {"score": (s.max if s.id != "buoc2" else s.max / 2), "evidence": "mock"}
                for s in rubric.steps}
    crit = 100.0 if "bad" in (text or "") else 0.0
    return {"intent": "tu_van_mua", "per_step": per_step,
            "communication_deduction": 0.0, "critical_pct": crit, "critical_reason": ""}


def test_pipeline_end_to_end_mocked(tmp_path):
    xlsx = tmp_path / "cases.xlsx"
    _make_xlsx(xlsx, [
        {"sender_id": f"s{i}", "full_conversation": ("bad" if i == 4 else f"conv {i}"),
         "supporter_email": ("A" if i % 2 == 0 else "B"), "team_leader_email": "tl"}
        for i in range(5)
    ])
    cfg = PipelineConfig(
        input=_xlsx_input(xlsx),
        rubric=pharma_chat_v1(),
        output=OutputConfig(sink="memory", group_by=["owner", "intent"], csv_export=True),
        model=ModelConfig(tier="standard"),
    )
    sink = MemoryScoreSink()
    result = ScoringPipeline(cfg).run(run_id="run42", evaluate_fn=_mock_evaluate, sink=sink)

    # 5 rows persisted, all under run42
    assert result.written == 5
    assert len(sink.read("run42")) == 5
    # Deterministic totals: full marks minus buoc2 half (2/2→1) minus nothing.
    # applicable steps for tu_van_mua: buoc1(1)+buoc2(1)+buoc3(2)+buoc4(2)+xu_ly(3)=9
    good = [r for r in result.rows if r.conversation_id != "s4"]
    assert all(r.total == 9.0 for r in good)
    bad = next(r for r in result.rows if r.conversation_id == "s4")
    assert bad.total == 0.0 and bad.critical_pct == 100.0  # điểm liệt zeroes it
    # Aggregate-by-owner: A has s0,s2,s4(bad); B has s1,s3
    by_owner = {a.key: a for a in result.aggregates["owner"]}
    assert by_owner["A"].count == 3 and by_owner["B"].count == 2
    assert by_owner["A"].critical_pct == pytest.approx(33.33, abs=0.01)
    assert result.csv is not None and "conversation_id" in result.csv


def test_capability_descriptor_discoverable():
    caps = list_scoring_capabilities()
    ids = {c["id"] for c in caps}
    assert "conversation_qa_scoring" in ids
    cap = CONVERSATION_QA_CAPABILITY
    assert cap["generic"] is True and cap["sink_table"] == "qa_scores"
    assert set(cap["config_surfaces"].keys()) == {"input", "rubric", "output", "model"}


# ── Exit-gate 4: provider swap is config-only (no code change) ────────────────


def test_provider_swap_is_config_only(monkeypatch):
    # Same ModelConfig(tier="standard"); flipping the env provider changes the resolved
    # provider/model with ZERO code change — the pipeline only ever passes the tier.
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_STANDARD", "http://localhost:11434/v1")
    monkeypatch.setenv("LLM_MODEL_STANDARD", "qwen3:30b-a3b-instruct-2507-q4_K_M")
    local = ModelConfig(tier="standard").resolved()
    assert local["provider"] == "openai_compat" and "qwen" in local["model"]

    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "anthropic")
    monkeypatch.delenv("LLM_MODEL_STANDARD", raising=False)
    remote = ModelConfig(tier="standard").resolved()
    assert remote["provider"] == "anthropic" and remote["model"].startswith("claude")
