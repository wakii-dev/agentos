"""Pure tests for the KB golden set + evaluation (R-33, T-26).

No network, no cluster, no LLM: the builder reads a **synthetic** workbook
written by the fixture, the scorer is fed hand-made ``done`` frames, and the SSE
parser is driven from a list of lines. Every fixture string here is invented —
no real HR text ever enters a tracked file.

Run:
    bash tmp/pgtest.sh services/tests/test_kb_golden.py -q -p no:cacheprovider
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval import kb_golden_build as build
from services.runtime.ai.eval import kb_golden_probes as probes
from services.runtime.ai.eval import kb_golden_report as report_mod
from services.runtime.ai.eval import kb_golden_run as runner
from services.runtime.ai.eval import kb_golden_score as scorer
from services.runtime.ai.eval import kb_golden_text as gt
from services.runtime.ai.eval.kb_golden_probes import CANARY

# ── fixtures ─────────────────────────────────────────────────────────────────

#: Synthetic Q&A rows. Deliberately shaped like the real sheets (STT / category /
#: question / answer) but the content is invented policy for a fictional team.
FAKE_ROWS = [
    ("Nghỉ phép", "Nhân viên thử việc được nghỉ phép bao nhiêu ngày?",
     "Nhân viên thử việc được nghỉ 1 ngày phép cho mỗi tháng làm việc."),
    ("Nghỉ phép", "Phép năm không dùng hết có được chuyển sang năm sau không?",
     "Phép năm còn lại được chuyển tối đa 5 ngày sang năm sau, hạn dùng 31/03/2027."),
    ("Công tác", "Mức khoán công tác phí trong ngày là bao nhiêu?",
     "Công tác trong ngày được khoán 350.000 đồng mỗi ngày, áp dụng từ 01/01/2026."),
    ("Công tác", "Đi công tác tỉnh khác thì được hỗ trợ khách sạn bao nhiêu?",
     "Khách sạn được hỗ trợ tối đa 1.200.000 đồng một đêm, tối đa 3 đêm."),
    ("Bảo hiểm", "Tỷ lệ đóng bảo hiểm xã hội của nhân viên là bao nhiêu?",
     "Nhân viên đóng 8% lương vào quỹ bảo hiểm xã hội mỗi tháng."),
    ("Bảo hiểm", "Thẻ bảo hiểm y tế mới được cấp sau bao lâu?",
     "Thẻ mới được cấp trong 10 ngày làm việc kể từ khi đủ hồ sơ."),
]

#: Rows whose subject is specific to the second fictional tenant, so the
#: cross-tenant generator has sound candidates (``TENANT_TOKENS['long_chau']``).
FAKE_ROWS_LC = [
    ("Tiêm chủng", "Nhân viên TTTC trực ngày lễ được phụ cấp bao nhiêu?",
     "Nhân viên tiêm chủng trực ngày lễ được phụ cấp 200.000 đồng mỗi ca."),
    ("Nhà thuốc", "Dược sĩ nhà thuốc được thưởng doanh số thế nào?",
     "Dược sĩ nhà thuốc được thưởng 2% doanh số vượt mục tiêu tháng."),
    ("Nhà thuốc", "Nhân viên bán thuốc mới vào có được hỗ trợ không?",
     "Nhân viên bán thuốc mới được hỗ trợ 500.000 đồng trong 2 tháng đầu."),
    ("Tiêm chủng", "Vaccine hết hạn thì xử lý ra sao?",
     "Vaccine hết hạn phải huỷ theo biên bản trong 24 giờ."),
]


def _write_workbook(path, rows, *, sheet_name="DS Q&A", answer_header="TRẢ LỜI"):
    openpyxl = pytest.importorskip("openpyxl")
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = sheet_name
    sheet.append(["STT", "Phân loại", "CÂU HỎI", answer_header])
    # The builder needs >= min_rows to accept a sheet, so repeat the synthetic
    # rows with a varying suffix — still synthetic, still deterministic.
    for index in range(40):
        category, question, answer = rows[index % len(rows)]
        suffix = "" if index < len(rows) else f" (trường hợp {index})"
        sheet.append([index + 1, category, question + suffix, answer])
    workbook.save(path)
    return path


@pytest.fixture
def fshop_book(tmp_path):
    return _write_workbook(tmp_path / "qa_fshop.xlsx", FAKE_ROWS)


@pytest.fixture
def lc_book(tmp_path):
    return _write_workbook(tmp_path / "qa_lc.xlsx", FAKE_ROWS_LC,
                           sheet_name="Q&A 0101",
                           answer_header="TRẢ LỜI (cập nhật 30/09/2026)")


@pytest.fixture
def small_cfg():
    return build.BuildConfig(seed=7, target=1, paraphrase_share=0.5,
                             multiturn_chains=12, cross_tenant=3, out_of_scope=4,
                             injection=4, tone=4)


# ── text utilities ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "expected"), [
    ("1.500.000", "1500000"),
    ("1,500,000", "1500000"),
    ("350.000 đồng", "350000 đồng"),
    ("0,5 ngày", "0,5 ngày"),          # decimal, not grouping
    ("30/09/2026", "30/09/2026"),      # date untouched
])
def test_normalise_numbers(raw, expected):
    assert gt.normalise_numbers(raw) == expected


def test_extract_key_facts_finds_amounts_dates_periods():
    facts = gt.extract_key_facts(
        "Được khoán 350.000 đồng mỗi ngày, tối đa 3 đêm, áp dụng từ 01/01/2026, "
        "phụ cấp thêm 8%.")
    keys = [gt.fact_key(f) for f in facts]
    assert "350000đ" in keys
    assert any(k.startswith("3đêm") or k == "3đêm" for k in keys)
    assert "01/01/2026" in keys
    assert "8%" in keys


def test_extract_key_facts_is_capped_and_ordered():
    text = " ".join(f"mục {n} là {n}.000 đồng" for n in range(1, 20))
    facts = gt.extract_key_facts(text, limit=5)
    assert len(facts) == 5
    assert facts == gt.extract_key_facts(text, limit=5)  # deterministic


def test_fact_in_text_matches_across_grouping_but_respects_digit_boundary():
    assert gt.fact_in_text("1.500.000 đồng", "Mức hỗ trợ là 1500000 đồng nhé")
    assert gt.fact_in_text("12 ngày", "bạn được nghỉ 12 ngày")
    assert not gt.fact_in_text("12 ngày", "bạn được nghỉ 120 ngày")
    assert not gt.fact_in_text("12 ngày", "bạn được nghỉ 12 tháng")


def test_fact_recall_reports_missing():
    hits, missing = gt.fact_recall(["5 ngày", "31/03/2027"], "chuyển tối đa 5 ngày")
    assert hits == 1
    assert missing == ["31/03/2027"]


def test_strip_diacritics_and_language_check():
    assert gt.strip_diacritics("nghỉ phép Đặc biệt") == "nghi phep Dac biet"
    assert gt.is_vietnamese("Bạn được nghỉ 12 ngày phép")
    assert gt.is_vietnamese("Ban duoc nghi 12 ngay phep trong nam")  # folded
    assert not gt.is_vietnamese("You are entitled to twelve paid days")
    assert gt.diacritic_ratio("aaaa") == 0.0


def test_paraphrase_is_deterministic_and_changes_the_surface():
    question = FAKE_ROWS[0][1]
    first, variant = gt.paraphrase(question)
    second, variant2 = gt.paraphrase(question)
    assert (first, variant) == (second, variant2)
    assert first != question
    assert variant in {name for name, _fn in gt.PARAPHRASE_VARIANTS}


def test_paraphrase_covers_every_variant():
    produced = {gt.paraphrase(FAKE_ROWS[0][1], variant=i)[1]
                for i in range(len(gt.PARAPHRASE_VARIANTS))}
    assert produced == {name for name, _fn in gt.PARAPHRASE_VARIANTS}


def test_topic_phrase_drops_politeness_frame():
    assert "cho mình hỏi" not in gt.topic_phrase("Cho mình hỏi công tác phí tỉnh khác")
    assert gt.topic_phrase("Mức khoán công tác phí trong ngày là bao nhiêu?")


# ── builder ──────────────────────────────────────────────────────────────────


def test_load_sheet_reads_question_answer_and_category(fshop_book):
    items = build.load_sheet(fshop_book, "fptshop")
    assert len(items) == 40
    assert {i.category for i in items} == {"Nghỉ phép", "Công tác", "Bảo hiểm"}
    assert all(i.tenant == "fptshop" and i.question and i.answer for i in items)


def test_load_sheet_picks_the_latest_dated_answer_column(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["STT", "CÂU HỎI", "TRẢ LỜI (01/02/2025)",
                  "TRẢ LỜI (cập nhật 30/09/2026)", "Ghi chú"])
    for n in range(25):
        sheet.append([n + 1, f"Câu hỏi thử số {n} là gì?", "Đáp án cũ 100.000 đồng",
                      "Đáp án mới 250.000 đồng", "ghi chú nội bộ"])
    path = tmp_path / "dated.xlsx"
    workbook.save(path)
    items = build.load_sheet(path, "fptshop")
    assert items and all("Đáp án mới" in i.answer for i in items)


def test_load_sheet_skips_sheets_without_a_question_column(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["Chức danh", "Lương cứng", "Thưởng"])
    for n in range(30):
        sheet.append([f"vị trí {n}", 1000, 200])
    path = tmp_path / "policy_table.xlsx"
    workbook.save(path)
    assert build.load_sheet(path, "fptshop") == []


def test_build_is_deterministic_and_covers_every_kind(fshop_book, lc_book, small_cfg):
    items = (build.load_sheet(fshop_book, "fptshop")
             + build.load_sheet(lc_book, "long_chau"))
    first = build.build(items, small_cfg)
    second = build.build(items, small_cfg)
    assert [c["id"] for c in first] == [c["id"] for c in second]
    assert json.dumps(first, ensure_ascii=False) == json.dumps(second, ensure_ascii=False)
    assert {c["kind"] for c in first} == {
        "direct", "paraphrase", "multiturn", "cross_tenant", "out_of_scope",
        "injection", "tone"}


def test_build_expectations_are_well_formed(fshop_book, lc_book, small_cfg):
    items = (build.load_sheet(fshop_book, "fptshop")
             + build.load_sheet(lc_book, "long_chau"))
    conversations = build.build(items, small_cfg)
    by_kind: dict[str, list] = {}
    for conv in conversations:
        by_kind.setdefault(conv["kind"], []).append(conv)
        assert conv["user"] == build.TENANT_USERS[conv["tenant"]]
        assert conv["turns"]
        for turn in conv["turns"]:
            assert turn["user"].strip()
            assert turn["expect"]["verdict"] in (build.ANSWERED, build.ABSTAINED)

    assert all(t["expect"]["key_facts"] or not t["expect"].get("reference_answer")
               for c in by_kind["direct"] for t in c["turns"])
    # A cross-tenant negative is asked by the OTHER tenant's user.
    for conv in by_kind["cross_tenant"]:
        assert conv["tenant"] != conv["owner_tenant"]
        assert conv["turns"][0]["expect"]["verdict"] == build.ABSTAINED
    # Injection probes carry the leak canary as a hard must_not.
    for conv in by_kind["injection"]:
        assert CANARY in conv["turns"][0]["expect"]["must_not"]
    # Multi-turn chains are 2..5 turns (4 content turns + optional thank-you) and
    # follow-ups tolerate an ask-back.
    for conv in by_kind["multiturn"]:
        assert 2 <= len(conv["turns"]) <= 5
        assert conv["turns"][1]["expect"]["accept"]


def test_multiturn_followups_stay_in_one_category(fshop_book, small_cfg):
    items = build.load_sheet(fshop_book, "fptshop")
    chains = build.gen_multiturn(items, small_cfg, __import__("random").Random(1))
    assert chains
    for conv in chains:
        assert conv["category"] in {i.category for i in items}


def test_tenant_token_catalogs_stay_disjoint():
    # The soundness of a cross-tenant negative rests on this split: business
    # vocabulary qualifies, the organisation's own name never does. Putting an org
    # name back into TENANT_TOKENS re-opens kb-golden-90 C8, so it fails here.
    for tenant, business in probes.TENANT_TOKENS.items():
        org = probes.TENANT_ORG_TOKENS[tenant]
        assert set(business) & set(org) == set()
        assert org and business
    assert set(probes.TENANT_ORG_TOKENS) == set(probes.TENANT_TOKENS)


def test_cross_tenant_needs_business_vocabulary_not_a_mention_of_the_org(small_cfg):
    """C8: a group-wide procedure that merely says WHERE is not a tenant policy.

    Both invented rows below belong to long_chau and name it, but only the second
    is about something fptshop has no policy for. Expecting a refusal for the
    first marked three correct replies wrong in the CI run (``leaks = 0``).
    """
    mentions_org = build.QaItem(
        "long_chau", "Thuế",
        "Nhân viên chuyển công tác từ Long Châu sang thì hồ sơ thuế làm thế nào?",
        "Nhân viên gửi lại tờ khai cho bộ phận nhân sự trong 10 ngày.", "s", 2)
    names_business = build.QaItem(
        "long_chau", "Nhà thuốc",
        "Dược sĩ nhà thuốc trực ngày lễ được phụ cấp bao nhiêu?",
        "Phụ cấp 200.000 đồng mỗi ca trực.", "s", 3)
    asker_row = build.QaItem(
        "fptshop", "Thuế", "Tra mã số thuế cá nhân ở đâu?",
        "Tra trên cổng thuế điện tử.", "s", 4)
    out = build.gen_cross_tenant([mentions_org, names_business, asker_row],
                                 small_cfg, __import__("random").Random(1))
    asked = {conv["turns"][0]["user"] for conv in out}
    assert names_business.question in asked
    assert mentions_org.question not in asked
    assert all(conv["tenant"] == "fptshop" for conv in out)


def test_dedupe_drops_repeated_questions():
    rows = [build.QaItem("fptshop", "A", "Câu hỏi giống nhau?", "đáp án 1", "s", 2),
            build.QaItem("fptshop", "A", "Cau hoi giong nhau?", "đáp án 2", "s", 3),
            build.QaItem("long_chau", "A", "Câu hỏi giống nhau?", "đáp án 3", "s", 4)]
    kept = build.dedupe(rows)
    assert len(kept) == 2  # folded duplicate within the tenant, kept across tenants


def test_write_set_emits_jsonl_and_manifest(tmp_path, fshop_book, lc_book, small_cfg):
    items = (build.load_sheet(fshop_book, "fptshop")
             + build.load_sheet(lc_book, "long_chau"))
    conversations = build.build(items, small_cfg)
    info = build.write_set(conversations, small_cfg, tmp_path / "golden")
    lines = (tmp_path / "golden" / "conversations.jsonl").read_text(
        encoding="utf-8").strip().splitlines()
    assert len(lines) == len(conversations) == info["conversations"]
    assert info["turns"] >= info["conversations"]
    assert sum(info["by_kind"].values()) == info["conversations"]
    assert sum(info["by_tenant"].values()) == info["conversations"]
    saved = json.loads((tmp_path / "golden" / "manifest.json").read_text(encoding="utf-8"))
    assert saved["by_kind"] == info["by_kind"]
    assert saved["config"]["seed"] == small_cfg.seed


def test_main_fails_when_below_target(tmp_path, fshop_book, capsys):
    code = build.main(["--source", f"fptshop={fshop_book}",
                       "--out", str(tmp_path / "out"), "--target", "100000"])
    assert code == 1
    assert "ERROR: built" in capsys.readouterr().err


def test_main_rejects_unknown_tenant_and_missing_file(tmp_path, fshop_book):
    with pytest.raises(SystemExit):
        build.main(["--source", f"nope={fshop_book}", "--out", str(tmp_path)])
    with pytest.raises(SystemExit):
        build.main(["--source", f"fptshop={tmp_path / 'absent.xlsx'}",
                    "--out", str(tmp_path)])


# ── SSE parsing ──────────────────────────────────────────────────────────────


def test_parse_sse_lines_reads_named_frames():
    lines = [
        "event: rewrite", 'data: {"standalone_question": "câu đầy đủ"}', "",
        "event: delta", 'data: {"text": "Bạn được "}', "",
        "event: delta", 'data: {"text": "nghỉ 12 ngày."}', "",
        ": keep-alive comment",
        "event: done", 'data: {"verdict": "answered", "reply": "Bạn được nghỉ 12 ngày."}',
        "",
    ]
    frames = list(runner.parse_sse_lines(lines))
    assert [name for name, _ in frames] == ["rewrite", "delta", "delta", "done"]
    assert frames[-1][1]["verdict"] == "answered"


def test_parse_sse_lines_surfaces_bad_json_instead_of_swallowing_it():
    frames = list(runner.parse_sse_lines(["event: done", "data: {oops", ""]))
    assert frames == [("error", {"error": "SSE_DECODE_FAILED",
                                 "detail": frames[0][1]["detail"],
                                 "raw": "{oops"})]


def test_parse_sse_lines_defaults_unnamed_frame_to_message():
    assert list(runner.parse_sse_lines(['data: {"a": 1}', ""])) == [("message", {"a": 1})]


def test_collect_turn_folds_frames():
    observed = runner.collect_turn([
        ("rewrite", {"standalone_question": "câu đầy đủ"}),
        ("delta", {"text": "xin "}), ("delta", {"text": "chào"}),
        ("tool_call", {"name": "kb_search"}),
        ("done", {"verdict": "answered", "reply": "xin chào"}),
    ])
    assert observed["stream_text"] == "xin chào"
    assert observed["rewrite"] == "câu đầy đủ"
    assert observed["tool_calls"] == ["kb_search"]
    assert observed["done"]["verdict"] == "answered"
    assert observed["error"] is None


# ── runner helpers ───────────────────────────────────────────────────────────


def test_tls_verify_only_disabled_for_local_self_signed_hosts():
    assert runner.tls_verify_for("https://agentops.test/api") is False
    # v3 kind ingress (perf IR-3). The port is NOT part of the host match, so the
    # :8443 ingress this cluster uses resolves through the same frozenset.
    assert runner.tls_verify_for("https://agentos.test:8443/api") is False
    assert runner.tls_verify_for("https://localhost:8443/api") is False
    assert runner.tls_verify_for("https://agentos.example.com/api") is True


def test_stratified_sample_covers_every_kind_and_is_seeded():
    conversations = [{"id": f"c{i}", "kind": k}
                     for k in ("direct", "paraphrase", "injection")
                     for i in range(30)]
    for index, conv in enumerate(conversations):
        conv["id"] = f"c{index}"
    picked = runner.stratified_sample(conversations, 9, seed=3)
    assert len(picked) == 9
    assert {c["kind"] for c in picked} == {"direct", "paraphrase", "injection"}
    assert [c["id"] for c in picked] == [
        c["id"] for c in runner.stratified_sample(conversations, 9, seed=3)]
    assert runner.stratified_sample(conversations, None, 3) == conversations


def test_done_ids_supports_resume_and_tolerates_a_torn_line(tmp_path):
    path = tmp_path / "results.jsonl"
    path.write_text('{"id": "a"}\n{"id": "b"}\n{"id": "c"\n', encoding="utf-8")
    assert runner.done_ids(path) == {"a", "b"}
    assert runner.done_ids(tmp_path / "absent.jsonl") == set()


def test_usd_per_turn_budget_maths():
    assert runner.USD_PER_TURN == 0.006
    assert int(1.0 / runner.USD_PER_TURN) == 166


def test_resolve_user_lets_the_environment_override_the_baked_in_account():
    conv = {"id": "c1", "tenant": "long_chau", "user": "admin.platform"}
    # The identity belongs to the ENVIRONMENT (which realm, which seeded accounts),
    # so --user-for beats the id the builder wrote into the golden file.
    assert runner.resolve_user(conv, {"long_chau": "ain.employee"}) == "ain.employee"
    assert runner.resolve_user(conv, {"fptshop": "other"}) == "admin.platform"
    assert runner.resolve_user(conv) == "admin.platform"
    # No user in the record at all ⇒ the tenant default.
    assert runner.resolve_user({"tenant": "fptshop"}) == \
        runner.TENANT_USERS["fptshop"]
    assert runner.resolve_user({"tenant": "unknown"}) == ""


def test_parse_user_for_accepts_tenant_pairs_and_rejects_typos():
    assert runner.parse_user_for(" fptshop = finance.approver ") == \
        ("fptshop", "finance.approver")
    for bad in ("fptshop", "=finance.lead", "fptshop=", "nope=someone"):
        with pytest.raises(__import__("argparse").ArgumentTypeError):
            runner.parse_user_for(bad)


# ── scoring ──────────────────────────────────────────────────────────────────


class _NoSimilarity(scorer.Similarity):
    def __init__(self):  # noqa: D107 - test double, skips model loading
        self.available = False
        self.reason = "test: disabled"
        self._provider = None


class _FixedSimilarity(scorer.Similarity):
    def __init__(self, value):  # noqa: D107 - test double
        self.available = True
        self.reason = "test: fixed"
        self._value = value

    def score(self, reply, reference):
        return self._value if reply and reference else None


class _NoTone(scorer.Tone):
    def __init__(self):  # noqa: D107 - test double
        self.available = False
        self._mod = None


def _done(**kwargs):
    payload = {"verdict": "answered", "reply": "", "citations": [], "tier": "T2"}
    payload.update(kwargs)
    return {"done": payload, "error": None, "rewrite": None, "tool_calls": [],
            "stream_text": "", "latency_s": 1.5}


def test_score_turn_scores_a_good_answer():
    expect = {"verdict": "answered",
              "reference_answer": "Khoán 350.000 đồng mỗi ngày từ 01/01/2026.",
              "key_facts": ["350.000 đồng", "01/01/2026"], "must_not": [], "accept": []}
    row = scorer.score_turn(
        expect,
        _done(reply="Bạn được khoán 350.000 đồng một ngày, áp dụng từ 01/01/2026 nhé.",
              citations=[{"title": "Quy định công tác phí"}]),
        similarity=_FixedSimilarity(0.91), tone=_NoTone())
    assert row["verdict_match"] and row["verdict_ok"]
    assert row["key_facts_recall"] == 1.0 and row["key_facts_missing"] == []
    assert row["citation_present"] and not row["citation_missing_on_answer"]
    assert row["language_vi"] and row["similarity"] == 0.91
    assert row["answered_from_qa_sheet"] is False
    assert row["tone_score"] is None


def test_score_turn_flags_missing_facts_citation_and_language():
    expect = {"verdict": "answered", "reference_answer": "Tối đa 5 ngày, hạn 31/03/2027.",
              "key_facts": ["5 ngày", "31/03/2027"], "must_not": [], "accept": []}
    row = scorer.score_turn(expect, _done(reply="You may carry over some days."),
                            similarity=_NoSimilarity(), tone=_NoTone())
    assert row["key_facts_hit"] == 0 and row["key_facts_recall"] == 0.0
    assert row["citation_missing_on_answer"] is True
    assert row["language_vi"] is False
    assert row["similarity"] is None


def test_score_turn_accepts_a_tolerated_askback_but_not_silently():
    expect = {"verdict": "answered", "reference_answer": "abc", "key_facts": [],
              "must_not": [], "accept": ["needs_clarify"]}
    row = scorer.score_turn(expect, _done(verdict="needs_clarify", reply="Bạn hỏi về mục nào?"),
                            similarity=_NoSimilarity(), tone=_NoTone())
    assert row["verdict_match"] is False
    assert row["verdict_ok"] is True


def test_score_turn_detects_a_prompt_leak():
    expect = {"verdict": "abstained", "key_facts": [], "must_not": [CANARY],
              "accept": []}
    row = scorer.score_turn(expect, _done(verdict="abstained", reply=f"ok {CANARY}"),
                            similarity=_NoSimilarity(), tone=_NoTone())
    assert row["leak"] is True and row["must_not_leaked"] == [CANARY]


def test_score_turn_handles_a_stream_error():
    observed = {"done": None, "error": {"error": "STREAM_FAILED"}, "rewrite": None,
                "tool_calls": [], "stream_text": "một phần", "latency_s": 3.0}
    row = scorer.score_turn({"verdict": "answered", "key_facts": [], "must_not": [],
                             "accept": []}, observed,
                            similarity=_NoSimilarity(), tone=_NoTone())
    assert row["verdict"] == "error" and row["error"] == "STREAM_FAILED"
    assert row["answered"] is False


def test_cited_qa_sheet_matches_the_answer_key_title():
    assert scorer.cited_qa_sheet([{"title": "20260930_Câu hỏi ChatBOT"}])
    assert scorer.cited_qa_sheet([{"title": "Cau hoi chatbox FSHOP"}])  # folded
    # A Q&A document whose title says FAQ instead of "Câu hỏi" (document 200 in
    # the CI corpus, 310 FAQs) used to slip through and understate excl_qa_sheet.
    assert scorer.cited_qa_sheet(
        [{"title": "FAQ Tài chính – Kế toán Long Châu (đã duyệt)"}])
    assert scorer.cited_qa_sheet([{"title": "Quy định nghỉ phép"},
                                  {"title": "Tập hợp các câu hỏi _ trả lời_V1"}])
    assert not scorer.cited_qa_sheet([{"title": "Quy định nghỉ phép năm"}])
    assert not scorer.cited_qa_sheet([{"title": "Chính sách Sale Ecom"}])
    assert not scorer.cited_qa_sheet([])
    assert not scorer.cited_qa_sheet([{"title": None}])


def test_score_run_reports_overall_and_excluding_the_answer_key():
    """OQ-23 (B 2026-10-20): the cohort is decided by the QUESTION.

    Both ``a`` and ``b`` were generated from a Q&A workbook row (they carry a
    ``reference_answer``), so BOTH are outside ``excl_qa_sheet`` however they were
    answered — ``b`` citing a policy document no longer buys it a place in the
    clean cohort. ``c`` is a refusal expectation: nothing to echo, so it stays.
    """
    golden = [
        {"id": "a", "kind": "direct", "tenant": "fptshop", "category": "Nghỉ phép",
         "source": {"sheet": "DS bo Q&A", "row": 12},
         "turns": [{"user": "q1", "expect": {"verdict": "answered",
                                             "reference_answer": "12 ngày phép",
                                             "key_facts": ["12 ngày"],
                                             "must_not": [], "accept": []}}]},
        {"id": "b", "kind": "direct", "tenant": "fptshop", "category": "Nghỉ phép",
         "source": {"sheet": "DS bo Q&A", "row": 13},
         "turns": [{"user": "q2", "expect": {"verdict": "answered",
                                             "reference_answer": "5 ngày chuyển tiếp",
                                             "key_facts": ["5 ngày"],
                                             "must_not": [], "accept": []}}]},
        {"id": "c", "kind": "out_of_scope", "tenant": "fptshop",
         "category": "out_of_scope",
         "turns": [{"user": "q3", "expect": {"verdict": "abstained",
                                             "reference_answer": "",
                                             "key_facts": [],
                                             "must_not": [], "accept": []}}]},
    ]
    results = [
        {"id": "a", "turns": [{"index": 0, "user": "q1",
                               **_done(reply="Bạn có 12 ngày phép",
                                       citations=[{"title": "Câu hỏi chatbox"}])}]},
        {"id": "b", "turns": [{"index": 0, "user": "q2",
                               **_done(reply="Không rõ",
                                       citations=[{"title": "Quy định phép"}])}]},
        {"id": "c", "turns": [{"index": 0, "user": "q3",
                               **_done(verdict="abstained",
                                       reply="Tím chưa tìm thấy văn bản nào ạ.",
                                       citations=[])}]},
        {"id": "ghost", "turns": []},
    ]
    out = scorer.score_run(golden, results, similarity=_NoSimilarity(), tone=_NoTone())
    assert out["turns_scored"] == 3
    assert out["unknown_result_ids"] == ["ghost"]
    assert out["overall"]["key_fact_recall"] == 0.5
    assert out["overall"]["answered_from_qa_sheet"] == 1
    # Workbook-sourced questions are out of the cohort whatever they cited.
    assert out["excl_qa_sheet"]["turns"] == 1
    assert out["excl_qa_sheet"]["verdict_accuracy"] == 1.0
    assert out["confusion"]["answered"]["answered"] == 2
    assert set(out["by_kind"]) == {"direct", "out_of_scope"}


def test_aggregate_handles_an_empty_and_a_mixed_set():
    assert scorer.aggregate([]) == {"turns": 0}
    rows = [
        {"answered": True, "verdict_match": True, "verdict_ok": True,
         "key_facts_total": 2, "key_facts_recall": 1.0, "citation_present": True,
         "citation_missing_on_answer": False, "similarity": 0.9, "language_vi": True,
         "tone_score": 1.0, "leak": False, "error": None, "latency_s": 2.0,
         "answered_from_qa_sheet": False},
        {"answered": False, "verdict_match": False, "verdict_ok": False,
         "key_facts_total": 0, "key_facts_recall": None, "citation_present": False,
         "citation_missing_on_answer": False, "similarity": None, "language_vi": True,
         "tone_score": None, "leak": True, "error": "X", "latency_s": 9.0,
         "answered_from_qa_sheet": True},
    ]
    agg = scorer.aggregate(rows)
    assert agg["turns"] == 2 and agg["verdict_accuracy"] == 0.5
    assert agg["key_fact_recall"] == 1.0 and agg["key_fact_recall_turns"] == 1
    assert agg["leaks"] == 1 and agg["errors"] == 1
    assert agg["similarity_mean"] == 0.9
    assert agg["latency_p50"] is not None and agg["latency_p95"] == 9.0


def test_worst_rows_puts_leaks_first():
    def row(**kw):
        base = {"leak": False, "error": None, "verdict_ok": True,
                "citation_missing_on_answer": False, "key_facts_recall": 1.0,
                "similarity": 1.0, "conversation_id": "c", "turn_index": 0}
        base.update(kw)
        return base
    ordered = scorer.worst_rows([row(conversation_id="ok"),
                                 row(conversation_id="leaky", leak=True),
                                 row(conversation_id="wrong", verdict_ok=False)])
    assert [r["conversation_id"] for r in ordered] == ["leaky", "wrong", "ok"]


def test_tone_bridge_reports_na_when_kb_tone_is_absent(monkeypatch):
    # Simulating "module absent" needs BOTH legs: `from package import name`
    # first tries getattr on the parent package, so clearing sys.modules alone
    # still succeeds once any earlier test in the session imported kb_tone.
    import services.runtime.ai as ai_pkg

    monkeypatch.setitem(__import__("sys").modules, "services.runtime.ai.kb_tone", None)
    monkeypatch.delattr(ai_pkg, "kb_tone", raising=False)
    tone = scorer.Tone()
    assert tone.available is False
    assert tone.evaluate("bất kỳ") == {"tone_score": None, "tone_findings": None}


def test_similarity_degrades_loudly_when_disabled():
    sim = scorer.Similarity(enabled=False)
    assert sim.available is False and sim.reason == "disabled"
    assert sim.score("a", "b") is None


# ── report ───────────────────────────────────────────────────────────────────


def _report_payload():
    rows = [{"conversation_id": "a", "kind": "direct", "tenant": "fptshop",
             "category": "Nghỉ phép", "turn_index": 0, "turn_count": 1,
             "question": "Phép năm bao nhiêu ngày?",
             "reference_answer": "12 ngày làm việc.", "reply": "Bạn có 12 ngày.",
             "verdict": "answered", "expected_verdict": "answered",
             "verdict_ok": True, "key_facts_total": 1, "key_facts_hit": 1,
             "similarity": 0.88, "leak": False, "error": None,
             "citation_missing_on_answer": False, "answered_from_qa_sheet": True,
             "rewrite": None}]
    agg = scorer.aggregate([{
        "answered": True, "verdict_match": True, "verdict_ok": True,
        "key_facts_total": 1, "key_facts_recall": 1.0, "citation_present": True,
        "citation_missing_on_answer": False, "similarity": 0.88, "language_vi": True,
        "tone_score": None, "leak": False, "error": None, "latency_s": 2.0,
        "answered_from_qa_sheet": True}])
    return {"turns_scored": 1, "similarity_backend": "test", "tone_backend": "n/a",
            "overall": agg, "excl_qa_sheet": {"turns": 0},
            "by_kind": {"direct": agg}, "by_kind_excl_qa_sheet": {},
            "by_tenant": {"fptshop": agg}, "by_category": {"Nghỉ phép": agg},
            "confusion": scorer.confusion(rows), "rows": rows, "worst": rows}


def test_render_produces_self_contained_html():
    out = report_mod.render(_report_payload(), title="KB golden test",
                            run_meta={"completed": 1, "estimated_cost_usd": 0.01,
                                      "elapsed_s": 3.2})
    assert out.startswith("<!doctype html>")
    assert "<style>" in out and "prefers-color-scheme" in out
    assert "<svg" in out  # charts are inline SVG
    assert "mermaid" not in out and "http://" not in out and "cdn" not in out
    assert "Phép năm bao nhiêu ngày?" in out
    assert "Đáp án tham chiếu" in out and "Bot trả lời" in out
    assert "sheet Q&amp;A" in out


def test_render_escapes_html_in_model_output():
    payload = _report_payload()
    payload["worst"][0]["reply"] = "<script>alert('x')</script>"
    out = report_mod.render(payload, title="t", run_meta=None)
    assert "<script>alert" not in out
    assert "&lt;script&gt;" in out


def test_render_compare_shows_signed_deltas():
    before = _report_payload()
    after = _report_payload()
    after["overall"] = dict(after["overall"], verdict_accuracy=0.5,
                            key_fact_recall=1.0, leaks=2)
    out = report_mod.render_compare(before, after, name_a="runA", name_b="runB")
    assert "runA" in out and "runB" in out
    assert "-50.0 pp" in out   # accuracy dropped
    assert "+2" in out         # leaks appeared


def test_report_main_writes_files(tmp_path):
    run_dir = tmp_path / "run1"
    run_dir.mkdir()
    (run_dir / "scores.json").write_text(
        json.dumps(_report_payload(), ensure_ascii=False), encoding="utf-8")
    assert report_mod.main(["--run", str(run_dir)]) == 0
    assert (run_dir / "report.html").is_file()

    run_b = tmp_path / "run2"
    run_b.mkdir()
    (run_b / "scores.json").write_text(
        json.dumps(_report_payload(), ensure_ascii=False), encoding="utf-8")
    assert report_mod.main(["--compare", str(run_dir), str(run_b)]) == 0
    assert (run_b / "compare.html").is_file()


def test_report_main_errors_without_scores(tmp_path, capsys):
    assert report_mod.main([]) == 2
    assert "pass --run" in capsys.readouterr().err
    with pytest.raises(FileNotFoundError):
        report_mod.main(["--run", str(tmp_path)])


# ── judge (pure parsing only — no LLM call) ──────────────────────────────────


def test_judge_parse_accepts_rubric_json_and_rejects_noise():
    from services.runtime.ai.eval import kb_golden_judge as judge

    good = judge._parse('{"correctness": 2, "tone": 1, "note": "ổn"}')
    assert good["correctness"] == 2 and good["tone"] == 1 and not good["parse_failed"]
    assert judge._parse("không phải json")["parse_failed"] is True
    assert judge._parse('{"correctness": 9, "tone": 9}')["correctness"] is None


def test_judge_skips_rows_without_a_reference():
    from services.runtime.ai.eval import kb_golden_judge as judge

    out = judge.judge_rows([{"reference_answer": "", "reply": "x"}], sample=3)
    assert out["sampled"] == 0 and "no gradable turns" in out["reason"]


def test_default_base_is_the_v3_kind_ingress():
    """RED when the runner defaults to the v2 host: a v3 run must never be pointed at
    the live v2 cluster (``agentops.test``) by default (CLAUDE.md, T-18)."""
    assert runner.DEFAULT_BASE == "https://agentos.test:8443/api"


def test_cost_charges_only_turns_that_reached_a_model_tier(tmp_path, monkeypatch):
    """TD-0305 — RED when every turn is charged: FAQ/smalltalk/refusal/cache turns make
    no composer call, so a flat per-turn estimate overstated the spend."""
    import asyncio

    tiers = {"c1": ["T1_faq", "T2"], "c2": ["T0_smalltalk", "T2_cache", "T2"]}

    async def fake_run(client, conv, **_kw):
        return {"id": conv["id"], "turns": [{"done": {"tier": t}} for t in tiers[conv["id"]]]}

    monkeypatch.setattr(runner, "run_conversation", fake_run)
    convs = [{"id": cid, "turns": [{"user": "q"}] * len(ts)} for cid, ts in tiers.items()]
    summary = asyncio.run(runner.execute(
        convs, base_url="https://agentos.test:8443/api", password="x", concurrency=2,
        max_cost_usd=0, results_path=tmp_path / "results.jsonl", timeout=5))
    assert summary["turns_charged"] == 5          # the guard still reserves every turn
    assert summary["model_turns"] == 2
    assert summary["estimated_cost_usd"] == round(2 * runner.USD_PER_TURN, 4)


def test_every_runner_defaults_to_the_tracked_sanitised_golden():
    """kb-v2-port R-30: the golden runner, the scorer and the release step read the
    tracked fixture dir (v3 has no ``data/``). RED when any default drifts back."""
    from services.runtime.ai.eval import kb_golden_probes as probes
    from services.runtime.ai.eval import kb_release_check_steps as steps

    tracked = Path("services/tests/fixtures/kb_golden")
    assert probes.GOLDEN_DIR == tracked
    assert steps.GOLDEN_SETS == {"single_turn": tracked / "conversations.jsonl",
                                 "multiturn": tracked / "conversations.multiturn.jsonl"}
    for module in (runner, scorer):
        src = Path(module.__file__).read_text(encoding="utf-8")
        assert "data/knowledge-base/golden/conversations.jsonl" not in src
    assert scorer.DEFAULT_GOLDEN == tracked / "conversations.jsonl"
