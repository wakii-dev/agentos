"""Pure tests for the deterministic relational / multi_hop labeler (R-8, T-8).

No network, no DB, no LLM: every fixture string is invented (no real HR text).
The labeler is a pure function of the question, so these assertions pin the
exact rules — the false-friend exclusions especially, since a naive substring
("thuộc", "nếu … thì", "áp dụng") would wildly over-count the share that gates
the Apache AGE decision (OQ-5).

    bash tmp/pgtest.sh services/tests/test_kb_golden_relational.py -q -p no:cacheprovider
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai.eval import kb_golden_relational as rel


# ── per-predicate detection (true positives) ─────────────────────────────────

@pytest.mark.parametrize(
    "question, predicate",
    [
        ("Chức danh Dược sĩ thuộc đơn vị nào?", "belongs_to"),
        ("Trung tâm tiêm chủng trực thuộc khối nào?", "belongs_to"),
        ("Chế độ học sinh giỏi áp dụng cho các bạn tiểu học không?", "applies_to"),
        ("Bảo lãnh viện phí áp dụng với những trường hợp nào?", "applies_to"),
        ("FPT Care áp dụng ở những cơ sở y tế nào?", "applies_to"),
        ("Giấy tờ gì thay thế bằng cấp khi chưa có bằng?", "supersedes"),
        ("Quy định này sửa đổi điều khoản nào của văn bản cũ?", "amends"),
        ("Quy định nghỉ phép do ai ban hành?", "issued_by"),
        ("Quyết định lương mới có hiệu lực từ ngày nào?", "effective_from"),
        ("Phòng kế toán có những chức danh nào?", "has_title"),
        ("FPT Care khác với Bảo hiểm Y tế Nhà nước ở điểm nào?", "comparison"),
        ("So sánh phụ cấp của nhân viên chính thức và cộng tác viên?", "comparison"),
    ],
)
def test_predicate_is_detected(question: str, predicate: str) -> None:
    label = rel.label_question(question)
    assert label.relational is True
    assert predicate in label.predicates


# ── false friends MUST NOT be labelled relational (precision guards) ──────────

@pytest.mark.parametrize(
    "question",
    [
        # "phụ thuộc" = a tax dependent, NOT belongs_to.
        "Tôi muốn đăng ký giảm trừ gia cảnh cho người phụ thuộc thì làm gì?",
        "Ba mẹ tôi đủ tuổi là người phụ thuộc của tôi chưa?",
        # a lone conditional is ordinary how-to phrasing, not a chained condition.
        "Nếu tôi quên mật khẩu tài khoản VssID thì phải làm sao?",
        # "áp dụng … bao nhiêu lần" is a quantity, not applies_to.
        "Mỗi năm nhân viên được áp dụng ưu đãi mua hàng tối đa bao nhiêu lần?",
        "Các hình thức kỷ luật lao động hiện đang áp dụng là gì?",
        # "tuyển thay thế" is a hire, not a document supersession.
        "Tôi có nhu cầu tuyển thay thế nhân sự khối văn phòng thì liên hệ ai?",
        # "giữa năm" = mid-year, not a "between X and Y" comparison.
        "Nghỉ việc giữa năm thì ai chịu trách nhiệm quyết toán thuế TNCN?",
        # a plain fact lookup with no relation between entities.
        "Nghỉ phép năm được mấy ngày?",
    ],
)
def test_false_friend_is_not_relational(question: str) -> None:
    label = rel.label_question(question)
    assert label.relational is False, label.predicates
    assert label.multi_hop is False


def test_no_diacritic_paraphrase_still_matches() -> None:
    """Rules fold diacritics, so the no-diacritic paraphrase labels the same."""
    assert rel.label_question("FPT Care ap dung o nhung co so y te nao?").relational
    assert rel.label_question("giay to gi thay the bang cap?").relational


# ── multi_hop ────────────────────────────────────────────────────────────────

def test_multi_hop_two_predicates() -> None:
    """A single question naming two relations is a 2-hop graph walk (R-7)."""
    q = "Chức danh Dược sĩ thuộc đơn vị nào và quy định đó áp dụng cho ai?"
    label = rel.label_question(q)
    assert label.relational is True
    assert label.multi_hop is True
    assert len(label.predicates) >= 2


def test_multi_hop_anaphora_second_hop() -> None:
    """One relation + anaphora ("đơn vị đó") implies the second hop."""
    q = "Dược sĩ thuộc đơn vị nào, đơn vị đó nằm ở khối nào?"
    label = rel.label_question(q)
    assert label.multi_hop is True


def test_single_relation_is_not_multi_hop() -> None:
    label = rel.label_question("FPT Care áp dụng cho những ai?")
    assert label.relational is True
    assert label.multi_hop is False


def test_multi_hop_implies_relational() -> None:
    for q in ("Dược sĩ thuộc đơn vị nào, đơn vị đó áp dụng quy định nào?",
              "FPT Care áp dụng cho ai?"):
        label = rel.label_question(q)
        if label.multi_hop:
            assert label.relational


# ── summary math ─────────────────────────────────────────────────────────────

def _turns() -> list[rel.LabeledTurn]:
    rows = [
        ("c1", "direct", "FPT Care áp dụng cho những ai?"),            # relational
        ("c1", "direct", "Nghỉ phép năm được mấy ngày?"),              # not
        ("c2", "paraphrase", "giay to gi thay the bang cap?"),         # relational
        ("c3", "multiturn", "Dược sĩ thuộc đơn vị nào, đơn vị đó áp dụng quy định nào?"),  # multi_hop
        ("c3", "multiturn", "Cảm ơn nha"),                            # not
    ]
    return [rel.LabeledTurn(cid, kind, i, q, rel.label_question(q))
            for i, (cid, kind, q) in enumerate(rows)]


def test_summarize_shares_and_by_kind() -> None:
    s = rel.summarize(_turns())
    assert s["turns"] == 5
    assert s["relational"] == 3
    assert s["multi_hop"] == 1
    assert s["relational_share"] == pytest.approx(3 / 5)
    assert s["by_kind"]["direct"] == {
        "total": 2, "relational": 1, "multi_hop": 0,
        "relational_share": 0.5, "multi_hop_share": 0.0,
    }
    assert s["by_predicate"]  # predicate tally is populated


def test_summarize_empty() -> None:
    s = rel.summarize([])
    assert s["turns"] == 0
    assert s["relational_share"] == 0.0
    assert s["multi_hop_share"] == 0.0


# ── AGE gate (OQ-5) ──────────────────────────────────────────────────────────

def test_age_gate_stays_pg_below_threshold() -> None:
    d = rel.age_decision(0.01, 0.0)
    assert d["decision"] == "stay_pg"
    assert "stay on plain Postgres" in d["reason"]


def test_age_gate_considers_above_threshold() -> None:
    d = rel.age_decision(0.20, 0.08)
    assert d["decision"] == "consider"
    assert d["threshold"] == rel.AGE_SHARE_THRESHOLD


def test_age_gate_boundary_is_inclusive() -> None:
    assert rel.age_decision(rel.AGE_SHARE_THRESHOLD, 0.0)["decision"] == "consider"


# ── sampling ─────────────────────────────────────────────────────────────────

def test_sample_is_deterministic_and_deduped() -> None:
    turns = _turns() + _turns()  # duplicate questions ⇒ dedup must collapse them
    a = rel.sample_examples(turns, n=10, seed=7)
    b = rel.sample_examples(turns, n=10, seed=7)
    assert a == b                       # deterministic
    questions = [e["question"] for e in a]
    assert len(questions) == len(set(questions))  # distinct only
    assert all(e["predicates"] for e in a)        # only relational turns sampled


def test_sample_caps_at_n() -> None:
    turns = _turns()
    assert len(rel.sample_examples(turns, n=1, seed=1)) == 1


# ── corpus iteration + CLI ───────────────────────────────────────────────────

def _write_golden(path) -> None:
    convs = [
        {"id": "g1", "kind": "direct", "turns": [
            {"user": "FPT Care áp dụng cho những ai?", "expect": {}},
            {"user": "Nghỉ phép năm được mấy ngày?", "expect": {}}]},
        {"id": "g2", "kind": "multiturn", "turns": [
            {"user": "Dược sĩ thuộc đơn vị nào, đơn vị đó áp dụng quy định nào?",
             "expect": {}}]},
    ]
    path.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in convs) + "\n",
                    encoding="utf-8")


def test_iter_labeled_reads_every_turn(tmp_path) -> None:
    golden = tmp_path / "conversations.jsonl"
    _write_golden(golden)
    turns = list(rel.iter_labeled(golden))
    assert len(turns) == 3
    assert turns[0].conversation_id == "g1"
    assert turns[0].kind == "direct"
    assert turns[2].label.multi_hop is True


def test_main_runs_and_writes_json(tmp_path) -> None:
    golden = tmp_path / "conversations.jsonl"
    _write_golden(golden)
    out = tmp_path / "report.json"
    code = rel.main(["--golden", str(golden), "--sample", "5", "--json", str(out)])
    assert code == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["summary"]["turns"] == 3
    assert report["summary"]["multi_hop"] == 1
    # 2/3 turns relational ⇒ above the 15% threshold ⇒ "consider" (the stay_pg
    # path is pinned by test_age_gate_stays_pg_below_threshold).
    assert report["age_gate"]["decision"] == "consider"
    assert report["sample"]  # at least one relational example


def test_main_missing_file_returns_2(tmp_path) -> None:
    assert rel.main(["--golden", str(tmp_path / "nope.jsonl")]) == 2
