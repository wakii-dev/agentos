"""Spec ``kb-role-clarify-conflict-precision`` Rev 3 — the kind E2E 2026-10-29 groups.

B's rule: when the sources differ by employee case and the question names none, the
turn asks back (≥ 2 clean options) OR lists every case; answering ONE case silently
is the defect. A named case cites only that case.

* G1 (U1) — the T1 FAQ tier answered a role-free question from one role's FAQ;
* G2 (U6/U7) — retrieval returned one role's document, so no rival existed (R-9);
* G3 — a listing answer is acceptable; the bench grades it with ``cites_all``;
* G4 (TD-2272) — ask-back labels "Nhân bán hàng", "kho kho Đối tượng áp dụng",
  one document offered twice;
* G6 (N6) — narrowing to the named document dropped its own "Điều kiện" section,
  and the refusal quoted "thuật viên …" (the leading "Kỹ" cut).

Documents are the E2E shapes, invented (no real figure, no PII).
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer, kb_answer_stages
from services.runtime.ai import kb_branch as branch
from services.runtime.ai import kb_branch_family as family
from services.runtime.ai import kb_clarify as clarify
from services.runtime.ai.eval import kb_golden_synth as synth
from services.runtime.ai.kb_clarify_terms import topic_phrase
from services.tests.test_kb_answer_cascade import (  # noqa: F401 - autouse fixtures
    GROUPS, ROLES, TENANT, ForbiddenLLM, ScriptedLLM, _chunk_with, _conversation, _done, _faq,
    _ingest, _no_ambient_mock, _no_rewrite, _scope, _turn,
)

REF = "Thưởng giới thiệu ứng viên - {}"
SPLIT = "Phụ cấp ca gãy - {}"
ROLES_REF = (("A1", "Nhân viên bán hàng", "1.130.000", "45"),
             ("A2", "Kỹ thuật viên", "1.740.000", "60"),
             ("A3", "Cửa hàng trưởng", "2.960.000", "90"))


def _doc_md(title: str, role: str, amount: str, days: str) -> str:
    return (f"# {title}\n\n## 1. Đối tượng áp dụng\nVăn bản này áp dụng cho {role.lower()}.\n\n"
            f"## 2. Mức thưởng\n{role} được hưởng thưởng {amount} đồng cho mỗi ứng viên "
            f"giới thiệu thành công.\n\n## 3. Điều kiện\nỨng viên được giới thiệu phải làm "
            f"việc đủ {days} ngày.\n\n## 4. Thời điểm chi trả\nChi cùng kỳ lương tháng kế tiếp.\n")


def _referral_kb(conn, **audience) -> dict[str, dict]:
    scope_id = _scope(conn, TENANT, label="Long Châu")
    out = {}
    for key, role, amount, days in ROLES_REF:
        title = REF.format(role)
        out[key] = _ingest(conn, TENANT, _doc_md(title, role, amount, days), title=title,
                           scope_ids=[scope_id], doc_code=f"QD-FAM-{key}",
                           **({"audience": audience[key]} if key in audience else {}))
        out[key]["scope_id"] = scope_id
    return out


# ── family definition (pure) ─────────────────────────────────────────────────


@pytest.mark.parametrize("a,b", [
    (REF.format("Nhân viên bán hàng"), REF.format("Kỹ thuật viên")),
    (SPLIT.format("Nhân viên thu ngân"), SPLIT.format("Nhân viên kho")),
    ("Thưởng FriendSell nhân viên bán thuốc", "Thưởng FriendSell tư vấn dịch vụ khách hàng"),
    ("Nhân viên kho - Phụ cấp ca gãy", "Kỹ thuật viên - Phụ cấp ca gãy"),   # trailing stem
])
def test_titles_of_one_rule_split_by_case_are_a_family(a, b):
    assert family.same_family(a, b)


@pytest.mark.parametrize("a,b", [
    ("Quy định chung về đồng phục", "Quy định chung về công tác phí"),  # structure-only stem
    ("Chính sách nghỉ phép 2025", "Chính sách nghỉ phép 2026"),          # a version, not a case
    (REF.format("Kỹ thuật viên"), REF.format("Kỹ thuật viên")),         # the same title
])
def test_unrelated_or_versioned_titles_are_not_a_family(a, b):
    assert not family.same_family(a, b)


def test_two_rules_sharing_only_the_case_are_not_a_family_for_the_question():
    from services.runtime.ai.kb_clarify_terms import topic_terms

    topic = topic_terms("Thưởng giới thiệu ứng viên là bao nhiêu?")
    assert not family.same_family(REF.format("Kỹ thuật viên"), SPLIT.format("Kỹ thuật viên"),
                                  topic=topic)
    assert family.same_family(REF.format("Kỹ thuật viên"), REF.format("Cửa hàng trưởng"),
                              topic=topic)


def test_the_question_names_a_member_by_its_own_words_only():
    titles = {1: REF.format("Nhân viên bán hàng"), 2: REF.format("Kỹ thuật viên"),
              3: REF.format("Cửa hàng trưởng")}
    assert family.named_member("ky thuat vien gioi thieu ung vien", titles) == 2
    assert family.named_member("cửa hàng trưởng được thưởng bao nhiêu", titles) == 3
    assert family.named_member("nhân viên bán hàng thưởng bao nhiêu", titles) == 1
    assert family.named_member("Thưởng giới thiệu ứng viên là bao nhiêu?", titles) is None
    # "nhận" folds onto "Nhân" (viên) — typed with marks it names nothing (U6/U7)
    assert family.named_member("Giới thiệu được một ứng viên vào làm thì nhận bao nhiêu "
                               "tiền thưởng?", titles) is None


# ── G4 (TD-2272): one clean option per document ─────────────────────────────


def _hit(section_id, document_id, title, path, text, score=0.03):
    return {"section_id": section_id, "document_id": document_id, "title": title,
            "section_path": path, "text": text, "score": score, "chunk_id": section_id}


def _split_hits() -> list[dict]:
    """The U4 shape: B2 contributes TWO sections, so it was offered twice."""
    cashier, store = SPLIT.format("Nhân viên thu ngân"), SPLIT.format("Nhân viên kho")
    return [
        _hit(11, 1, cashier, "2. Mức phụ cấp", "2. Mức phụ cấp\nNhân viên thu ngân được "
             "hưởng phụ cấp ca gãy 47.000 đồng mỗi ca."),
        _hit(21, 2, store, "2. Mức phụ cấp", "2. Mức phụ cấp\nNhân viên kho được hưởng phụ "
             "cấp ca gãy 68.000 đồng mỗi ca.", 0.0299),
        _hit(22, 2, store, "1. Đối tượng áp dụng", "1. Đối tượng áp dụng\nPhụ cấp ca gãy "
             "áp dụng cho nhân viên kho.", 0.0298),
    ]


def test_ask_back_offers_each_document_once_with_its_case_phrase_intact():
    options = [o for o in clarify.detect(_split_hits(), question="Phụ cấp ca gãy là bao nhiêu "
               "một ca?") if not clarify.is_escape(o.section_id)]
    assert [o.label for o in options] == ["Nhân viên thu ngân", "Nhân viên kho"]
    assert len({o.document_title for o in options}) == len(options)


def test_title_labels_keep_a_shared_word_inside_the_case_phrase():
    sections = [branch.Section(i, i, 1.0, "2. Mức thưởng", REF.format(role), "x", i, "")
                for i, (_k, role, _a, _d) in enumerate(ROLES_REF)]
    assert branch.option_labels(sections) == [r for _k, r, _a, _d in ROLES_REF]


# ── #2982: one document's section labels keep compound words whole ──────────


def _one_doc(*headings: str) -> list:
    return [branch.Section(i, i, 1.0, h, "Chính sách hỗ trợ sinh con", "x", i, "")
            for i, h in enumerate(headings)]


@pytest.mark.parametrize("headings, labels", [
    # was "đích" / "Tổ chức thực hiện": "mục" dropped as a structure word
    (("Điều 1. Mục đích", "Điều 5. Tổ chức thực hiện"),
     ["Mục đích", "Tổ chức thực hiện"]),
    # was "nghĩa" / "cấp …": "định" and "phụ" dropped from inside the compounds
    (("Điều 2. Định nghĩa", "Điều 3. Phụ cấp sinh con"), ["Định nghĩa", "Phụ cấp sinh con"]),
    # the shared phrase still goes, so the case words are what is offered (R-3)
    (("Điều 4. Phụ cấp trực cuối tuần cho nhân sự chính thức",
      "Điều 8. Phụ cấp trực cuối tuần cho cộng tác viên thời vụ"),
     ["nhân sự chính thức", "cộng tác viên thời vụ"]),
    (("III. Nội dung", "a) Đối tượng áp dụng"), ["Nội dung", "Đối tượng áp dụng"]),
])
def test_one_document_labels_are_whole_phrases(headings, labels):
    assert branch.option_labels(_one_doc(*headings)) == labels


def test_headings_nothing_tells_apart_keep_the_word_wise_rule():
    sections = _one_doc("1. Mức", "2. Mức")
    shared = set.intersection(*(set(branch.tokens(s.heading)) for s in sections))
    assert branch.option_labels(sections) == [
        branch.distinguishing_label(s.heading, shared) or s.heading for s in sections]


# ── G6 (N6): the named document keeps all of its sections ───────────────────


def _referral_hits() -> list[dict]:
    hits = []
    for doc, (key, role, amount, days) in enumerate(ROLES_REF, start=1):
        title = REF.format(role)
        hits.append(_hit(doc * 10 + 2, doc, title, "2. Mức thưởng",
                         f"2. Mức thưởng\n{role} được thưởng {amount} đồng cho mỗi ứng viên "
                         "giới thiệu thành công.", 0.03 - doc * 0.001))
        if key != "A2":
            hits.append(_hit(doc * 10 + 3, doc, title, "3. Điều kiện",
                             f"3. Điều kiện\nỨng viên được giới thiệu phải làm việc đủ {days} "
                             "ngày.", 0.02))
    # the named document's condition section is worded differently, so it is not a
    # "case" by itself — only the document rule keeps it (the rivals' "Điều kiện"
    # headings make "kiện" a competing term)
    hits.append(_hit(23, 2, REF.format("Kỹ thuật viên"), "3. Điều kiện",
                     "3. Điều kiện\nNgười được giới thiệu cần làm đủ 60 ngày.", 0.001))
    return hits


def test_narrowing_to_a_named_document_keeps_its_condition_and_drops_the_rivals():
    question = "Kỹ thuật viên giới thiệu ứng viên phải làm đủ bao nhiêu ngày mới được thưởng?"
    kept = clarify.decide(_referral_hits(), question=question).narrowed
    assert kept is not None
    assert {h["document_id"] for h in kept} == {2}
    assert any("60 ngày" in h["text"] for h in kept)


def test_refusal_topic_keeps_the_short_leading_syllable():
    assert topic_phrase("Kỹ thuật viên giới thiệu ứng viên phải làm đủ bao nhiêu ngày") == \
        "kỹ thuật viên giới thiệu ứng viên"
    assert topic_phrase("Nghỉ phép năm được mấy ngày?") == "nghỉ phép năm"


# ── G3: the bench grades "ask back OR list every case" ──────────────────────


def test_bench_cites_all_accepts_a_full_listing_and_rejects_one_case():
    seeded = SimpleNamespace(document_ids={"a": 1, "b": 2, "c": 3})
    turn = SimpleNamespace(expect={"verdict_any": ["needs_clarify", "answered"],
                                   "cites_all": ["a", "b", "c"]})

    def check(verdict, docs):
        done = {"verdict": verdict, "citations": [{"document_id": d} for d in docs]}
        return synth._check_turn(turn, done, seeded=seeded, reason=None, prompt="")[0]

    assert check("answered", [1, 2, 3]) == []
    assert check("needs_clarify", []) == []
    assert check("answered", [1]) == ["answer omits case(s) ['b', 'c']"]


# ── G2 (U6/U7, R-9): siblings the retrieval missed are pulled (PG) ──────────


def _turn_like(conn, question):
    return SimpleNamespace(conn=conn, tenant_id=TENANT, groups=GROUPS, roles=ROLES,
                           search_question=question, turn_id="t-family")


def _only(hits_doc_id):
    """A retrieval that found ONE member (the E2E U6/U7 shape)."""
    real = kb_answer_stages.retrieve

    def retrieve(turn, requested, *, top_n):
        return [h for h in real(turn, requested, top_n=top_n)
                if int(h["document_id"]) == hits_doc_id]
    return retrieve


UNNAMED = "Giới thiệu được một ứng viên vào làm thì nhận bao nhiêu tiền thưởng?"


def test_with_siblings_pulls_the_missing_members_through_the_acl(pg_conn):
    docs = _referral_kb(pg_conn, A3=[{"kind": "role", "value": "hr.only"}])
    a1, a2, a3 = (docs[k]["document_id"] for k in ("A1", "A2", "A3"))
    chunk = _chunk_with(pg_conn, a1, "1.130.000")
    seed = [{"chunk_id": chunk, "document_id": a1, "section_id": None, "score": 0.03,
             "title": REF.format("Nhân viên bán hàng"), "section_path": "2. Mức thưởng",
             "text": "Nhân viên bán hàng được hưởng thưởng 1.130.000 đồng cho mỗi ứng viên "
                     "giới thiệu thành công."}]
    pool = family.with_siblings(_turn_like(pg_conn, UNNAMED), seed, requested=None,
                                resolution=SimpleNamespace(basis=None, scope=None))
    pulled = {h["document_id"] for h in pool[1:]}
    assert pulled == {a2}, "A3 is visible only to role hr.only — never pulled"
    assert pool[0] is seed[0] and all(h["score"] == 0.03 for h in pool[1:])


def test_unnamed_question_with_one_retrieved_member_asks_back(pg_conn, monkeypatch):
    docs = _referral_kb(pg_conn)
    monkeypatch.setattr(kb_answer.stages, "retrieve", _only(docs["A1"]["document_id"]))
    ForbiddenLLM().install(monkeypatch)
    data = _done(_turn(pg_conn, UNNAMED, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] == kb_answer.VERDICT_NEEDS_CLARIFY, data
    labels = [o["label"] for o in data["clarify_options"]
              if not clarify.is_escape(o["section_id"])]
    assert sorted(labels) == sorted(r for _k, r, _a, _d in ROLES_REF)


def test_named_question_answers_from_a_member_retrieval_missed(pg_conn, monkeypatch):
    docs = _referral_kb(pg_conn)
    monkeypatch.setattr(kb_answer.stages, "retrieve", _only(docs["A1"]["document_id"]))
    a2 = docs["A2"]["document_id"]
    chunk = _chunk_with(pg_conn, a2, "60 ngày")
    llm = ScriptedLLM([f"Ứng viên được giới thiệu phải làm việc đủ 60 ngày [c:{chunk}]."]
                      ).install(monkeypatch)
    data = _done(_turn(pg_conn, "Kỹ thuật viên giới thiệu ứng viên phải làm đủ bao nhiêu "
                       "ngày mới được thưởng?", conversation_id=_conversation(pg_conn)))
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED, data
    assert {c["document_id"] for c in data["citations"]} == {a2}
    prompt = json.dumps(llm.calls, ensure_ascii=False, default=str)
    assert "60 ngày" in prompt and "45 ngày" not in prompt and "1.130.000" not in prompt


# ── G1 (U1, R-8): the T1 FAQ tier respects the family ───────────────────────

ROLE_FREE_FAQ = "Mức thưởng cho mỗi ứng viên giới thiệu thành công là bao nhiêu?"


def test_role_free_faq_of_one_member_does_not_answer_verbatim(pg_conn, monkeypatch):
    docs = _referral_kb(pg_conn)
    _faq(pg_conn, TENANT, question=ROLE_FREE_FAQ,
         spans=["Kỹ thuật viên được hưởng thưởng 1.740.000 đồng."],
         document_id=docs["A2"]["document_id"], scope_ids=[docs["A2"]["scope_id"]])
    ForbiddenLLM().install(monkeypatch)
    data = _done(_turn(pg_conn, ROLE_FREE_FAQ, conversation_id=_conversation(pg_conn)))
    assert data["tier"] != kb_answer.TIER_FAQ, data
    assert data["verdict"] == kb_answer.VERDICT_NEEDS_CLARIFY, data
    assert "1.740.000" not in data["reply"]


def test_faq_naming_its_own_member_still_answers_verbatim(pg_conn, monkeypatch):
    docs = _referral_kb(pg_conn)
    question = "Kỹ thuật viên giới thiệu ứng viên thành công được thưởng bao nhiêu?"
    _faq(pg_conn, TENANT, question=question,
         spans=["Kỹ thuật viên được hưởng thưởng 1.740.000 đồng."],
         document_id=docs["A2"]["document_id"], scope_ids=[docs["A2"]["scope_id"]])
    ForbiddenLLM().install(monkeypatch)
    data = _done(_turn(pg_conn, question, conversation_id=_conversation(pg_conn)))
    assert data["tier"] == kb_answer.TIER_FAQ, data


def test_faq_of_another_member_than_the_named_one_is_skipped(pg_conn):
    docs = _referral_kb(pg_conn)
    faq = SimpleNamespace(id=1, document_id=docs["A2"]["document_id"],
                          title=REF.format("Kỹ thuật viên"))
    turn = _turn_like(pg_conn, "cửa hàng trưởng giới thiệu ứng viên được thưởng bao nhiêu")
    assert family.faq_case_ok(turn, faq, scope_ids=None) is False
    turn.search_question = "kỹ thuật viên giới thiệu ứng viên được thưởng bao nhiêu"
    assert family.faq_case_ok(turn, faq, scope_ids=None) is True



def test_a_listing_of_every_case_passes_the_verifier():
    """G3: an unnamed question answered by LISTING every case is acceptable — the
    subject rule only runs when the question names a case."""
    from services.runtime.ai import kb_answer_verify as verify
    from services.tests.test_kb_branch import UNNAMED_Q, _cross_doc_hits
    from services.tests.test_kb_verify_subject import RIGHT, WRONG

    assert verify.verify_answer(f"{RIGHT}\n{WRONG}", _cross_doc_hits(), question=UNNAMED_Q).ok


# ── G7 (kind E2E 2026-10-29): a pick after a no-diacritics question ─────────

NO_MARKS = "chinh sach thuong gioi thieu ung vien quy dinh muc thuong ra sao"


def _pick_turn(conn, question, *, conversation_id, section_id):
    from services.runtime.ai.kb_answer import run_kb_turn
    from services.tests.test_kb_answer_cascade import USER

    return list(run_kb_turn(
        conn, tenant_id=TENANT, user_sub=USER, conversation_id=conversation_id,
        question=question, groups=list(GROUPS), roles=list(ROLES), department_codes=[],
        chosen_scope_id=None, section_id=section_id))


def _section_of(conn, document_id, heading):
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT section_id FROM kb_chunk WHERE document_id=%s "
                    "AND section_path LIKE %s", (document_id, f"%{heading}%"))
        return int(cur.fetchone()["section_id"])


def _pick(pg_conn, monkeypatch, question, *, docs, section_id):
    cid = _conversation(pg_conn)
    a2 = docs["A2"]["document_id"]
    chunk = _chunk_with(pg_conn, a2, "1.740.000")
    llm = ScriptedLLM([f"Kỹ thuật viên được hưởng thưởng 1.740.000 đồng [c:{chunk}]."]
                      ).install(monkeypatch)
    data = _done(_pick_turn(pg_conn, question, conversation_id=cid, section_id=section_id))
    return data, json.dumps(llm.calls, ensure_ascii=False, default=str)


@pytest.mark.parametrize("question", [NO_MARKS, "Thưởng giới thiệu ứng viên là bao nhiêu?"])
def test_picking_a_case_answers_from_that_case_whatever_the_marks(pg_conn, monkeypatch,
                                                                   question):
    """G7: turn 1 asks back; the option of a family member points at ONE of its
    sections — when every section ties on the title's words that can be "Đối tượng
    áp dụng", so keeping that section alone answered nothing (composer_no_answer)."""
    docs = _referral_kb(pg_conn)
    ForbiddenLLM().install(monkeypatch)
    asked = _done(_turn(pg_conn, question, conversation_id=_conversation(pg_conn)))
    assert asked["verdict"] == kb_answer.VERDICT_NEEDS_CLARIFY, asked
    assert any(o["label"] == "Kỹ thuật viên" for o in asked["clarify_options"])
    a2 = docs["A2"]["document_id"]
    pointer = _section_of(pg_conn, a2, "Đối tượng áp dụng")   # the worst pointer
    data, prompt = _pick(pg_conn, monkeypatch, question, docs=docs, section_id=pointer)
    assert "1.740.000" in prompt and "1.130.000" not in prompt and "2.960.000" not in prompt
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED, data
    assert {c["document_id"] for c in data["citations"]} == {a2}


def test_the_pick_is_what_the_transcript_shows_for_the_user(pg_conn, monkeypatch):
    """#2966 B02: after a pick the user bubble read as the PREVIOUS question. The user
    row keeps the question (the cascade and the rewrite read ``content``) and carries
    the picked option, taken from the conversation's own ask-back."""
    docs = _referral_kb(pg_conn)
    ForbiddenLLM().install(monkeypatch)
    cid, question = _conversation(pg_conn), "Thưởng giới thiệu ứng viên là bao nhiêu?"
    asked = _done(_turn(pg_conn, question, conversation_id=cid))
    option = next(o for o in asked["clarify_options"] if o["label"] == "Kỹ thuật viên")
    chunk = _chunk_with(pg_conn, docs["A2"]["document_id"], "1.740.000")
    ScriptedLLM([f"Kỹ thuật viên được hưởng thưởng 1.740.000 đồng [c:{chunk}]."]
                ).install(monkeypatch)
    _done(_pick_turn(pg_conn, question, conversation_id=cid, section_id=option["section_id"]))
    users = [r for r in kb_answer.store.list_messages(pg_conn, TENANT, cid)
             if r["role"] == "user"]
    assert [u["content"] for u in users] == [question, question]
    assert not users[0]["clarify_options"]
    assert users[1]["clarify_options"] == [option]


def test_picking_a_member_retrieval_missed_fetches_its_document(pg_conn, monkeypatch):
    """The option came from a pulled sibling (R-9); turn 2's retrieval misses it too."""
    docs = _referral_kb(pg_conn)
    monkeypatch.setattr(kb_answer.stages, "retrieve", _only(docs["A1"]["document_id"]))
    pointer = _section_of(pg_conn, docs["A2"]["document_id"], "Đối tượng áp dụng")
    data, prompt = _pick(pg_conn, monkeypatch, NO_MARKS, docs=docs, section_id=pointer)
    assert "1.740.000" in prompt and "1.130.000" not in prompt
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED, data


def test_picking_a_section_of_a_lone_document_keeps_that_section_only(pg_conn):
    """No family ⇒ the pre-G7 rule: the section IS the case."""
    docs = _referral_kb(pg_conn)
    lone = _ingest(pg_conn, TENANT, _doc_md("Chính sách đồng phục", "Mọi nhân sự", "500.000",
                                            "30"), title="Chính sách đồng phục",
                   scope_ids=[docs["A1"]["scope_id"]], doc_code="QD-LONE")
    sec = _section_of(pg_conn, lone["document_id"], "Mức thưởng")
    hits = [{"chunk_id": 1, "document_id": lone["document_id"], "section_id": sec,
             "score": 0.03, "title": "Chính sách đồng phục"},
            {"chunk_id": 2, "document_id": lone["document_id"], "section_id": sec + 1,
             "score": 0.02, "title": "Chính sách đồng phục"}]
    kept = family.pick_evidence(_turn_like(pg_conn, "đồng phục"), hits, sec, requested=None)
    assert [h["chunk_id"] for h in kept] == [1]


def test_a_large_unrelated_document_does_not_starve_the_sibling_lookup(pg_conn):
    """The title anchors are substrings ("gioi" of "giới hạn", "thuong" of "bất
    thường"): a big low-id decoy used to fill the one 120-row query (review Pass 3)."""
    decoy = "Giới hạn bất thường tồn kho"
    body = "".join(f"## {i}. Mục {i}\nGiới hạn tồn kho bất thường số {i}.\n\n"
                   for i in range(1, 140))
    _ingest(pg_conn, TENANT, f"# {decoy}\n\n{body}", title=decoy, doc_code="QD-DECOY",
            scope_ids=[_scope(pg_conn, TENANT, label="Kho tổng")])
    docs = _referral_kb(pg_conn)
    a1, a2, a3 = (docs[k]["document_id"] for k in ("A1", "A2", "A3"))
    seed = [{"chunk_id": _chunk_with(pg_conn, a1, "1.130.000"), "document_id": a1,
             "section_id": None, "score": 0.03, "title": REF.format("Nhân viên bán hàng"),
             "section_path": "2. Mức thưởng",
             "text": "Nhân viên bán hàng được hưởng thưởng 1.130.000 đồng."}]
    pool = family.with_siblings(_turn_like(pg_conn, UNNAMED), seed, requested=None,
                                resolution=SimpleNamespace(basis=None, scope=None))
    assert {h["document_id"] for h in pool[1:]} == {a2, a3}
