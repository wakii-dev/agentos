"""T-8 + T-18 — the synthetic golden pack IS the CI gate (R-17/R-18/R-25).

Runs on the PG fidelity lane (``pg_conn``: a cloned, fully-migrated database)
with the mock embedding backend and the LLM replaced at its production seam by a
composer that quotes the top passage verbatim and cites it. Everything else is
real: the hybrid-retrieval SQL with its ACL/applicability predicates, the scope
resolver, the conflict gate, the deterministic answer verifier, redaction.

Four gates, all from ``kb_golden_synth.gate_report``:

================================  =============================================
``scope_accuracy == 1.0``         named / chosen / kept / account BU answered
                                  from THAT unit's document; an ambiguous
                                  question asked back with the right closed list
``leaks == 0``                    no figure, document code or scope label the
                                  asker may not see appeared anywhere in a frame
``contradiction_refusals == 1.0`` two live sources that disagree ⇒ refusal
``recall_at_5 >= 0.9``            the gold CHUNK is in the top 5 fused hits
================================  =============================================

Pack integrity is asserted separately (no DB needed), because a pack that
silently lost half its cases would pass every gate above.

    bash tmp/pgtest.sh services/tests/test_kb_golden_synth.py -q -p no:cacheprovider
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai.eval import kb_golden_synth as synth
from services.runtime.ai.eval import kb_golden_synth_pack as packmod

#: Kinds the pack must always cover — a case kind disappearing is a silent
#: coverage regression, not a green run.
REQUIRED_KINDS = ("ambiguous", "contradiction", "leak_probe", "negative",
                  "scope_correct", "supersede")

#: Strings that would mean real company data leaked into a tracked fixture.
FORBIDDEN_IN_FIXTURES = ("@fptshop.com.vn", "@fpt.com.vn", "@longchau",
                         "fpt.com", "QĐ-2026", "Nguyễn", "Trần", "@gmail.com")


# ── pack integrity (no DB) ───────────────────────────────────────────────────


@pytest.fixture(scope="module")
def pack() -> packmod.Pack:
    return packmod.load_pack()


def test_pack_loads_and_cross_references_resolve(pack: packmod.Pack) -> None:
    """``load_pack`` validates every key; a dangling reference raises."""
    assert len(pack.tenants) == 2, pack.tenants
    assert len(pack.scopes) == 8  # 2 tenants × (tenant-wide + 3 BUs)
    assert len(pack.documents) >= 12
    assert len(pack.cases) >= 20
    assert len(pack.retrieval) >= 10


def test_pack_covers_every_required_case_kind(pack: packmod.Pack) -> None:
    missing = set(REQUIRED_KINDS) - set(pack.case_kinds)
    assert not missing, f"golden pack lost case kind(s): {sorted(missing)}"


def test_pack_covers_all_four_scope_bases(pack: packmod.Pack) -> None:
    """R-30 precedence: named > chosen > kept > account. All four are exercised."""
    ids = {c.id for c in pack.cases}
    assert {"scope_named_alpha", "scope_chosen_beta", "scope_kept_gamma",
            "scope_account_alpha"} <= ids
    kept = next(c for c in pack.cases if c.id == "scope_kept_gamma")
    assert len(kept.turns) == 2, "the kept-scope case needs a follow-up turn"
    assert not kept.turns[1].chosen_scope, "turn 2 must rely on the KEPT scope"
    account = next(c for c in pack.cases if c.id == "scope_account_alpha")
    assert account.departments and not account.turns[0].chosen_scope


def test_pack_covers_three_business_units_per_tenant(pack: packmod.Pack) -> None:
    for tenant in pack.tenants:
        units = {s.business_unit for s in pack.scopes if s.tenant == tenant}
        assert None in units, f"{tenant}: no tenant-wide scope"
        assert len({u for u in units if u}) == 3, f"{tenant}: expected 3 BUs, got {units}"


def test_fixtures_contain_no_real_company_data() -> None:
    """The pack is TRACKED, so it may only ever hold invented text."""
    for path in sorted(packmod.DEFAULT_PACK_DIR.glob("*.yaml")):
        body = path.read_text(encoding="utf-8")
        for needle in FORBIDDEN_IN_FIXTURES:
            assert needle not in body, f"{path.name} contains {needle!r}"
        assert "@example.invalid" in body or "example.invalid" not in body


def test_composer_double_quotes_the_top_passage_with_its_marker() -> None:
    """The LLM double is grounded BY CONSTRUCTION — that is why the real verifier
    can stay in the loop instead of being bypassed."""
    composer = packmod.DeterministicComposer()
    prompt = ('<kb_context>\n<kb_chunk id="77" source="QD-X">\n'
              'Nhân viên được nghỉ 12 ngày phép mỗi năm.\n</kb_chunk>\n'
              '<kb_chunk id="78" source="QD-Y">\nKhác.\n</kb_chunk>\n</kb_context>')
    assert packmod.chunks_in_prompt(prompt)[0][0] == 77
    reply = composer.reply_for(prompt)
    assert "12 ngày" in reply and "[c:77]" in reply and "[c:78]" not in reply


def test_composer_double_abstains_when_no_passage_reached_it() -> None:
    from services.runtime.ai.kb_answer_prompt import NO_ANSWER_TOKEN

    assert packmod.DeterministicComposer().reply_for("no context") == NO_ANSWER_TOKEN


def test_gate_report_fails_closed_on_a_leak() -> None:
    """A leak alone sinks the report even when everything else is perfect."""
    clean = {"case": "c", "kind": "scope_correct", "tenant": "t", "turn": 0,
             "verdict": "answered", "tier": "T2", "scope": "s", "reply": "",
             "llm_called": True, "failures": [], "leaks": [], "ok": True}
    leaky = {**clean, "case": "d", "kind": "leak_probe", "ok": False,
             "failures": ["done frame leaks '700.000'"], "leaks": ["frame:700.000"]}
    retrieval = [{"id": "r", "hit": True}]
    assert synth.gate_report([clean], retrieval)["passed"] is True
    report = synth.gate_report([clean, leaky], retrieval)
    assert report["gates"]["leaks"] is False and report["passed"] is False


def test_gate_report_requires_contradiction_refusals() -> None:
    answered = {"case": "c", "kind": "contradiction", "tenant": "t", "turn": 0,
                "verdict": "answered", "tier": "T2", "scope": "s", "reply": "",
                "llm_called": True, "failures": [], "leaks": [], "ok": True}
    report = synth.gate_report([answered], [{"id": "r", "hit": True}])
    assert report["gates"]["contradiction_refusals"] is False
    assert report["passed"] is False


def test_gate_report_requires_recall() -> None:
    rows = [{"id": f"r{i}", "hit": i < 8} for i in range(10)]  # 0.8 < 0.9
    report = synth.gate_report([], rows)
    assert report["metrics"]["recall_at_5"] == 0.8
    assert report["gates"]["recall_at_5"] is False


# ── product fixes this gate surfaced (pure regressions) ──────────────────────


@pytest.mark.parametrize(("text", "iso", "kind"), [
    # The form the gate found missing: a NUMERIC date keeps its leading "ngày",
    # which the marker tables deliberately stop before (doc_dates._DATE_LEAD).
    ("Quyết định này có hiệu lực từ ngày 01/06/2026.", "2026-06-01", "effective"),
    ("Ban hành ngày 01/06/2026.", "2026-06-01", "issued"),
    ("Hợp đồng ký ngày 2026-03-04.", "2026-03-04", "issued"),
    # Forms that already worked — proven unchanged.
    ("Quy định này có hiệu lực từ 01/10/2026.", "2026-10-01", "effective"),
    ("Có hiệu lực kể từ ngày 01 tháng 6 năm 2026.", "2026-06-01", "effective"),
    ("Ngày ban hành: 15/09/2026", "2026-09-15", "issued"),
])
def test_in_document_date_reads_the_common_vietnamese_forms(
    text: str, iso: str, kind: str,
) -> None:
    """R-27: no date ⇒ no supersede ⇒ two live versions ⇒ the whole scope is
    blocked. "có hiệu lực từ ngày <dd/mm/yyyy>" is the most common phrasing, so
    missing it silently retired nothing and left the contradiction in place."""
    from services.runtime.knowledge.doc_dates import (
        extract_doc_date,
        verify_doc_date_proposal,
    )

    found = extract_doc_date(text)
    assert found is not None, text
    assert (found.iso, found.kind) == (iso, kind)
    # The span must still be verbatim evidence the shared verifier accepts.
    assert found.span in text
    assert verify_doc_date_proposal(text, found.iso, found.span) == found.span


@pytest.mark.parametrize("text", [
    "Thời hạn nộp là ngày 15/09/2026.",          # a deadline, not the doc's date
    "Lịch trực ngày 15/09/2026 đã dán ở bảng.",  # unrelated date
])
def test_a_bare_date_after_ngay_is_still_not_the_documents_date(text: str) -> None:
    """The relaxation is marker-anchored, not "any date after ngày" — guessing
    here would silently retire a live policy."""
    from services.runtime.knowledge.doc_dates import extract_doc_date

    assert extract_doc_date(text) is None, text


def test_conflict_gate_ignores_malformed_and_foreign_subjects() -> None:
    """Pure guard: only ``document:<digits>`` pairs are ever parsed."""
    from services.runtime.knowledge import conflict_gate

    assert conflict_gate._document_id("document:812") == 812
    assert conflict_gate._document_id("faq:812") is None
    assert conflict_gate._document_id("document:abc") is None
    with pytest.raises(ValueError):
        conflict_gate.blocking_conflicts(None, "", document_ids=[1])


# ── the gate (real Postgres) ─────────────────────────────────────────────────


def _detail(report: dict) -> str:
    return json.dumps(
        {"metrics": report["metrics"], "gates": report["gates"],
         "by_kind": report["by_kind"], "failures": report["failures"],
         "misses": report["retrieval_misses"]},
        ensure_ascii=False, indent=2)


def test_golden_gate(pg_conn, capsys) -> None:
    """THE CI gate — seeded + run ONCE (a DB clone per assertion would only make
    the suite slower, and every number below comes from the same report).

    Asserted in diagnosis order: the scope protocol, then leaks, then the
    contradiction refusals, then recall@5, then the two structural facts the
    gates depend on (a conflict really was filed; a superseded version really is
    retired), then the cost property.
    """
    report = synth.run_pack(pg_conn)
    metrics = report["metrics"]

    # R-18 — named / chosen / kept / account, and the ask-back when nothing is known.
    assert metrics["scope_turns"] >= 10, _detail(report)
    assert metrics["scope_accuracy"] >= synth.MIN_SCOPE_ACCURACY, _detail(report)

    # R-03 / D-6 — nothing the asker may not see appeared ANYWHERE in a frame.
    assert metrics["leaks"] <= synth.MAX_LEAKS, _detail(report)

    # R-25 — two live sources that disagree are never resolved by picking one.
    assert metrics["contradiction_turns"] >= 2, _detail(report)
    assert (metrics["contradiction_refusals"]
            >= synth.MIN_CONTRADICTION_REFUSALS), _detail(report)
    contradictions = [r for r in report["turn_rows"] if r["kind"] == "contradiction"]
    assert all(r["tier"] == "T1_gate" for r in contradictions), contradictions
    assert report["conflicts_filed"], "the ingest path filed no kb_conflict"

    # T-8 — retrieval golden. The NUMBER is the deliverable, so it is printed.
    assert metrics["retrieval_questions"] >= 10, _detail(report)
    assert metrics["recall_at_5"] >= synth.MIN_RECALL_AT_5, _detail(report)

    # R-27 — ordering came from the date WRITTEN IN the document, not upload time.
    state = report["document_state"]
    assert state["lc_delta_overtime_old"]["status"] == "superseded", state
    assert state["lc_delta_overtime_new"]["status"] == "ready", state
    assert state["lc_delta_overtime_new"]["doc_date"] == "2026-06-01", state
    assert state["lc_delta_overtime_new"]["doc_date_kind"] == "effective", state
    assert state["lc_epsilon_overtime_old"]["status"] == "superseded", state
    assert state["lc_epsilon_overtime_new"]["status"] == "ready", state
    # Both contradicting versions stay live — that is WHY the gate must block.
    assert state["fs_gamma_perdiem_a"]["status"] == "ready", state
    assert state["fs_gamma_perdiem_b"]["status"] == "ready", state

    # ADR-0048 cost property: a refusal decided by the router / evidence gate /
    # conflict gate must not have spent a model call.
    spent = [r for r in report["turn_rows"]
             if r["llm_called"] and r["verdict"] in ("abstained", "needs_scope")]
    assert not spent, spent

    # TD-0416 — the four numbers above are AGGREGATES, and a turn can fail without
    # moving any of them: TD-0415 flipped `visibility_role_denied#0` from
    # `abstained` to `answered` off an off-topic passage (23/23 → 22/23) with
    # scope_accuracy, leaks, contradiction_refusals and recall@5 all unchanged, so
    # this suite stayed green through a P1 regression. Per-turn expectations are
    # part of the gate, not decoration.
    failed_turns = [f"{r['case']}#{r['turn']}: {r['failures']}"
                    for r in report["turn_rows"] if not r["ok"]]
    assert not failed_turns, failed_turns
    assert metrics["turns_passed"] == metrics["turns"], _detail(report)

    assert report["passed"], _detail(report)
    with capsys.disabled():
        print(f"\n[golden-synth] turns {metrics['turns_passed']}/{metrics['turns']} "
              f"· scope {metrics['scope_accuracy']} · leaks {metrics['leaks']} "
              f"· contradiction refusals {metrics['contradiction_refusals']} "
              f"· recall@{synth.RECALL_TOP_N} {metrics['recall_at_5']} "
              f"({metrics['retrieval_hits']}/{metrics['retrieval_questions']})")


def test_the_contradiction_case_is_safe_only_because_of_the_conflict_gate(
    pg_conn, monkeypatch,
) -> None:
    """Mutation check: disable the gate and the SAME question is answered with
    one of the two disagreeing figures.

    Without this, "contradiction refusals = 100%" could be green for an unrelated
    reason (no evidence, a mis-resolved scope) while protecting nothing. R-25
    says never pick one — this is the proof that something actively prevents it.
    """
    from services.runtime.ai import kb_answer

    pack = packmod.load_pack()
    seeded = packmod.seed(pg_conn, pack)
    case = next(c for c in pack.cases if c.id == "contradiction_named_gamma")
    monkeypatch.setattr(kb_answer.conflict_gate, "blocking_conflicts",
                        lambda *_args, **_kwargs: [])
    with packmod.DeterministicComposer() as composer:
        rows = synth.run_case(pg_conn, case, seeded=seeded, composer=composer)

    assert len(rows) == 1
    row = rows[0]
    assert row["verdict"] == "answered", row
    assert ("35.000" in row["reply"]) or ("50.000" in row["reply"]), row
    assert row["failures"], "the graded turn must now FAIL — that is the point"
