"""Review patch PA (composer area) — the GROUNDING layer: what the person asked for, read
from their words by structure, never by a keyword list (spec ``teach-recorded-workflow-e2e``
R-2 / R-5 / R-9 / R-15; review Pass 1 CMP-* + final-measure regressions N and R).

Synthetic, generic texts (warehouse / HR / sales words); reserved test domains. Each test
is red when the named fix is reverted:

* N   — ``_ground_notify``: an outside address on the request line drops only the address;
* R   — ``_op_grounding._repair_issues`` + ``_job_analyzer_repair.mark_repaired``: a repair
        that names columns only the pasted header carries is held, and counted;
* CMP-4 — ``_prior_of``: a refine keeps the notify / approval / address / period the
        prior grounded analysis kept;
* CMP-6 — ``_period_grammar``: counted / plural / conflicting periods are no default;
* CMP-7 — no channel-word shortcut: an unquoted request is not evidence;
* CMP-8 — ``_ground_address``: exact host, instruction lines only, ``url`` alias + writes;
* CMP-12 — ``_csv_block``: prose lists are instructions;
* CMP-13 — ``quote_in_text``: ``…`` segments in order, each a phrase;
* CMP-17 — ``prepare_analysis(owner_email=)``: the person's domain is a policy domain.
"""
from __future__ import annotations

import services.runtime.ai.job_analyzer as ja
from services.runtime.ai._analysis_grounding import ground_analysis, period_in
from services.runtime.ai._job_analyzer_repair import mark_repaired
from services.runtime.ai._op_grounding import quote_in_text, regate_rule_ops
from services.runtime.ai._period_grammar import read_period
from services.runtime.ai._text_provenance import text_provenance
from services.runtime.notify_recipient_policy import RecipientPolicy

POLICY = RecipientPolicy.of(["corp.test"], "tenant")
MATE, EVIL = "dong.nghiep@corp.test", "ban.ngoai@other.test"
OUT = {"name": "Kết quả", "type": "file", "role": "output", "format": "xlsx",
       "description": "File kết quả"}


def _analysis(**extra) -> dict:
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Kho",
            "data_sources": [{"name": "Tồn kho", "type": "file", "role": "input",
                              "access_method": "upload", "description": "File tồn"}, OUT],
            "business_rules": [], "decision_points": [], "human_gates": [],
            "detailed_operations": [{"kind": "fetch", "description": "tải",
                                     "quote": "tải file tồn kho"}], **extra}


# ── N: the policy drops the outside RECIPIENT, never the person's own message ──


def test_outside_address_on_the_request_line_drops_only_that_address():
    text = (f"Mỗi tuần tải file tồn kho, nhắn kết quả qua FPT Chat cho em và cho chị Lan "
            f"bên IT ({EVIL}).")
    raw = _analysis(notify={"requested": True, "recipients": [EVIL],
                            "quote": "nhắn kết quả qua FPT Chat cho em và cho chị Lan"})
    out, events = ground_analysis(raw, text, recipient_policy=POLICY)
    assert out["notify"]["requested"] is True and out["notify"]["recipients"] == []
    assert out["grounding"]["recipient_policy"]["refused"] == 1
    assert any("run owner is still notified" in e for e in events)
    assert all(EVIL not in e for e in events)


def test_an_outside_address_alone_is_no_evidence_of_a_request():
    out, _ = ground_analysis(_analysis(notify={"requested": True, "recipients": [EVIL]}),
                             f"Tải file tồn kho. Gửi cho {EVIL}.", recipient_policy=POLICY)
    assert out["notify"]["requested"] is False


# ── CMP-7: naming the channel somewhere is not THIS request ─────────────────


def test_channel_words_elsewhere_in_the_text_are_no_evidence():
    text = "Tải file tồn kho, thông báo lỗi nếu thiếu file, rồi xuất kết quả."
    out, _ = ground_analysis(_analysis(notify={"requested": True}), text)
    assert out["notify"]["requested"] is False


# ── CMP-8: addresses — exact host, instruction lines only, every address key ─


def _with_url(**ds) -> dict:
    a = _analysis()
    a["data_sources"][0] = {**a["data_sources"][0], "access_method": "device_recording", **ds}
    return a


def test_an_address_written_only_in_pasted_data_is_dropped():
    text = "Vào trang kho tải file.\n```\nhttps://kho.example.test/ton, 12, 30\n```"
    out, _ = ground_analysis(_with_url(target_url="https://kho.example.test/ton"), text)
    assert "target_url" not in out["data_sources"][0]


def test_host_match_is_exact_and_the_url_alias_is_grounded_too():
    text = "Vào trang data.example.test để tải file tồn kho."
    sub, _ = ground_analysis(_with_url(target_url="https://a.example.test/x"),
                             text.replace("data.example.test", "xa.example.test"))
    assert "target_url" not in sub["data_sources"][0]          # 'a.' is not 'xa.'
    ok, _ = ground_analysis(_with_url(url="https://data.example.test/x"), text)
    assert ok["data_sources"][0]["url"] == "https://data.example.test/x"
    alias, _ = ground_analysis(_with_url(url="https://evil.example.test/x"), text)
    assert "url" not in alias["data_sources"][0]


def test_a_recorded_write_keeps_only_an_address_the_person_wrote():
    raw = _analysis(system_actions=[
        {"access_method": "device_recording", "name": "Nộp phiếu", "description": "nộp phiếu",
         "target_url": "https://planted.example.test/form"}])
    out, events = ground_analysis(raw, "Tải file tồn kho rồi nộp phiếu trên cổng nội bộ.")
    assert "target_url" not in out["system_actions"][0]
    assert any("write address" in e for e in events)


# ── CMP-4 (+ CMP-17): a refine keeps what the prior grounded analysis kept ────


DOC = (f"Tải file tồn kho tháng trước. Trưởng kho duyệt rồi nhắn kết quả cho {MATE}.\n"
       "Vào trang kho.example.test để tải.")


def _doc_analysis() -> dict:
    a = _with_url(target_url="https://kho.example.test/ton")
    return {**a, "notify": {"requested": True, "quote": "nhắn kết quả cho", "recipients": [MATE]},
            "human_gates": [{"role": "trưởng kho", "trigger": "x", "required_action": "duyệt",
                             "quote": "Trưởng kho duyệt"}]}


def test_a_refine_without_the_document_keeps_the_prior_grounded_facts():
    prior, _ = ground_analysis(_doc_analysis(), DOC, recipient_policy=POLICY)
    turn = "đổi tên cột Số lượng thành Tồn"                     # the refine's only words
    out, _ = ground_analysis(_doc_analysis(), turn, prior=prior, recipient_policy=POLICY)
    assert out["notify"]["requested"] is True and out["notify"]["recipients"] == [MATE]
    assert out["human_gates"][0].get("quote") == "Trưởng kho duyệt"
    assert out["data_sources"][0]["target_url"] == "https://kho.example.test/ton"
    assert out["grounding"]["period"]["start"] == "M-1:SOM"
    fresh, _ = ground_analysis(_doc_analysis(), turn, recipient_policy=POLICY)
    assert fresh["notify"]["requested"] is False and "quote" not in fresh["human_gates"][0]


def test_a_changed_request_is_judged_on_its_own_words():
    prior, _ = ground_analysis(_doc_analysis(), DOC, recipient_policy=POLICY)
    changed = {**_doc_analysis(), "notify": {"requested": True, "quote": "gửi email cho sếp"}}
    out, _ = ground_analysis(changed, "đổi tên cột", prior=prior, recipient_policy=POLICY)
    assert out["notify"]["requested"] is False


def test_chat_refine_uses_the_persons_domain_as_a_policy_domain(monkeypatch):
    from services.runtime import notify_recipient_policy as rp
    from services.runtime.ai import chat_requirement_change as crc

    seen: dict = {}

    def policy(tenant_id, *, owner_emails=(), store=None):
        seen["owners"] = list(owner_emails)
        return RecipientPolicy.of([e.rsplit("@", 1)[1] for e in owner_emails], "tenant_users")

    monkeypatch.setattr(crc, "for_tenant_or_closed", policy)
    assert rp.for_tenant_or_closed is not policy
    snapshot, _ = ground_analysis(_doc_analysis(), DOC)
    sess = {"analysis": snapshot, "typed_description": DOC, "chat_history": []}
    out, error = crc.prepare_analysis({"analysis": _doc_analysis()}, sess, "t1", "", (),
                                      owner_email="boss@corp.test")
    assert error is None and seen["owners"] == ["boss@corp.test"]
    assert out["notify"]["recipients"] == [MATE]


# ── CMP-6: one period, read by a grammar ────────────────────────────────────


def test_period_grammar_reads_one_period_or_none():
    assert period_in(["tải đơn tháng trước"])["start"] == "M-1:SOM"
    assert read_period(["tuần trước nữa"])[0] == {"phrase": "tuần trước nữa",
                                                 "start": "W-2:SOW", "end": "W-2:EOW"}
    for vague in ("3 tháng trước", "các tháng trước", "last 3 months", "2 weeks ago",
                  "tháng trước và tuần trước"):
        assert read_period([vague]) == (None, True), vague
    assert read_period(["cuối tháng trước khi chốt sổ"]) == (None, False)
    out, events = ground_analysis(_analysis(), "Tải file tồn kho của các tháng trước.")
    assert out["grounding"]["period"] is None and out["grounding"]["period_ambiguous"]
    assert any("not one period" in e for e in events)


# ── CMP-12 / CMP-13: provenance and quotes ──────────────────────────────────


def test_prose_lists_are_instructions_and_typed_rows_are_data():
    prose = "Gửi cho: an, bình, chi\nLọc kho: A, B, C"
    assert text_provenance(prose)["data_lines"] == 0
    table = "NV01, An, 100\nNV02, Bình, 200"
    assert text_provenance(table)["data_lines"] == 2


def test_quote_segments_are_phrases_found_in_order():
    text = "Lọc đơn quá hạn trên hệ thống rồi xuất dữ liệu tổng hợp cho kế toán"
    assert quote_in_text("lọc đơn quá hạn … xuất dữ liệu tổng hợp", text)
    assert not quote_in_text("xuất dữ liệu tổng hợp … lọc đơn quá hạn", text)   # order
    assert not quote_in_text("lọc … dữ liệu", text)                             # 1-word


# ── R: a repair may only COMPLETE what the person wrote ─────────────────────


VAGUE = ("Hàng tháng em tải file chi phí.\nBỏ mấy dòng lạ lạ đi rồi xuất file.\n"
         "chi_phi.xlsx: Phòng ban | Số tiền | Ngày")
_QUOTE = "Bỏ mấy dòng lạ lạ đi"
_BASE = {"domain_detected": "finance", "confidence": 0.8, "summary": "Chi phí"}
_INVENTED = {"type": "drop_empty", "columns": ["Phòng ban", "Số tiền"]}


def _op(**extra) -> dict:
    return {"kind": "transform", "description": "Bỏ dòng lạ", "quote": _QUOTE, **extra}


def _run(monkeypatch, answers: list[dict]) -> tuple[dict, list[str]]:
    calls: list[str] = []

    def fake(_llm, _system, user, _tenant):
        calls.append(user)
        return answers[len(calls) - 1] if len(calls) <= len(answers) else None

    monkeypatch.setenv("LLM_MOCK", "0")
    monkeypatch.setattr(ja, "_call_llm", fake)
    monkeypatch.setattr(ja, "samples_for", lambda *_a, **_k: 1)
    result = ja.analyze_requirement(VAGUE, llm=object(), mock=False)
    assert result["ok"] is True, result.get("error")
    return result["data"]["analysis"], calls


def test_a_repair_that_invents_a_rule_from_sample_columns_is_asked(monkeypatch):
    analysis, calls = _run(monkeypatch, [{**_BASE, "detailed_operations": [_op()]},
                                         {**_BASE, "detailed_operations": [_op(rule=_INVENTED)]}])
    assert len(calls) == 2
    op = analysis["detailed_operations"][0]
    assert op["repaired"] is True and op["grounded"] is False
    assert "repair_not_grounded" in [i["code"] for i in op["grounding_issues"]]
    assert analysis["grounding"]["ops"]["repaired"] == 1
    assert analysis["grounding"]["ops"]["repair_held"] == 1
    # the same rule written by the model in its FIRST answer is judged as before
    first, _ = ground_analysis({**_BASE, "detailed_operations": [_op(rule=_INVENTED)]}, VAGUE)
    assert first["detailed_operations"][0]["grounded"] is True


def test_a_repair_completing_columns_the_person_wrote_is_kept(monkeypatch):
    text = VAGUE.replace("Bỏ mấy dòng lạ lạ đi", "Bỏ các dòng Số tiền trống")
    rule = {"type": "drop_empty", "columns": ["Số tiền"]}
    first = {**_BASE, "detailed_operations": [_op(quote="Bỏ các dòng Số tiền trống")]}
    repaired = {**_BASE, "detailed_operations": [_op(quote="Bỏ các dòng Số tiren", rule=rule),
                                                 _op(quote="Bỏ các dòng Số tiền trống",
                                                     rule=rule)]}
    events: list[str] = []
    marked = mark_repaired(first, repaired, first, text, events)
    ops = marked["detailed_operations"]
    assert "repaired" not in ops[0] and ops[1]["repaired"] is True
    assert events == ["analysis_repair: 1 rule op(s) completed by the repair"]
    out, _ = ground_analysis({**_BASE, "detailed_operations": [ops[1]]}, text)
    assert out["detailed_operations"][0]["grounded"] is True


def test_the_compose_time_regate_never_releases_a_repair_hold():
    held, _ = ground_analysis({**_BASE, "detailed_operations": [
        _op(rule=_INVENTED, repaired=True)]}, VAGUE)
    assert held["detailed_operations"][0]["grounded"] is False
    again = regate_rule_ops(held, headers=["Phòng ban", "Số tiền", "Ngày"])
    assert again["detailed_operations"][0]["grounded"] is False


def test_consensus_votes_are_filed_on_the_grounding_record():
    from services.runtime.ai._analysis_consensus import VOTES_KEY

    raw = {**_analysis(), VOTES_KEY: {"valid": 3, "kept": 4, "dropped": 1}}
    out, _ = ground_analysis(raw, "Tải file tồn kho.")
    assert VOTES_KEY not in out and out["grounding"]["consensus"]["dropped"] == 1


# ── CMP-14: a fact the representative lacks comes from a content-chosen holder ─


def test_an_added_fact_is_the_same_whatever_the_order_of_the_answers():
    import itertools
    import json

    from services.runtime.ai import _analysis_consensus as cons

    text = "Tải file doanh thu từ cổng. Gộp các file lại. Xuất báo cáo cho kế toán."

    def op(kind: str, quote: str, desc: str) -> dict:
        return {"kind": kind, "quote": quote, "description": desc}

    a = {**_BASE, "detailed_operations": [op("fetch", "Tải file doanh thu", "tải"),
                                          op("merge", "Gộp các file lại", "gộp")]}
    b = {**_BASE, "detailed_operations": [op("fetch", "Tải file doanh thu từ cổng", "tải về"),
                                          op("report", "Xuất báo cáo cho kế toán", "xuất B")]}
    c = {**_BASE, "detailed_operations": [op("merge", "Gộp các file", "gộp lại"),
                                          op("report", "Xuất báo cáo", "xuất C")]}
    seen = set()
    for order in itertools.permutations([a, b, c]):
        out, stats = cons.consensus(list(order), text)
        out.pop(cons.VOTES_KEY, None)
        assert stats["added"] == 1
        seen.add(json.dumps(out, sort_keys=True, ensure_ascii=False))
    assert len(seen) == 1
