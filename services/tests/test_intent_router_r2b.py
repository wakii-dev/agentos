"""Stage R2b — the R2 failure groups fixed at the generic tier (spec
capability-registry-orchestrator T-10/T-12; handoff stage-r2b). Pure, no DB.

1. Eval harness: the golden seeding embeds exactly as the gateway embeds a turn.
2. OQ-R2-3: a topic-free meta-turn is smalltalk — never the KB cascade, never a run.
3. Clarify chips: a family cap never drops the family's nearest-evidence candidate.
4. Mood: an indefinite "có … gì/nào" / hortative "xem nào" inside a REQUEST is the
   request's object, and a procedure/document noun after a request verb is its object.

The turns are the held-out / golden turns that regressed (fixture rows quoted by id);
the scores in (3) are the measured Stage-A numbers of heldout h-0073 / h-0078.
"""
from __future__ import annotations

import pytest

from services.runtime.intent import mood, stage_a
from services.runtime.intent import stage_a_decide as sad
from services.runtime.intent.config import IntentSettings

S = IntentSettings()


def _sc(label, score, best=None):
    return stage_a.Scored(label, score, stage_a.family_of(label),
                          score if best is None else best, score)


def _ranked(*rows):
    return tuple(sorted((_sc(*r) for r in rows), key=lambda c: (-c.score, c.label)))


# ── 1. the golden seeding uses the gateway's embedding mode ──────────────────

def test_the_golden_corpus_is_embedded_with_the_gateways_query_mode(monkeypatch):
    """RED with the old ``kind='passage'`` seeding (R2 debt): corpus and turn must share
    the e5 instruction prefix or every golden number is prefix noise."""
    from services.runtime.ai.eval import intent_golden_run
    from services.runtime.intent import router
    from services.runtime.knowledge import ingest

    kinds: list[str] = []

    def record(texts, provider=None, *, kind="passage"):
        kinds.append(kind)
        return [[0.0] for _ in texts]

    monkeypatch.setattr(ingest, "_embed_batch", record)
    intent_golden_run._embed_batch(["đối soát MBBank hôm nay"])
    assert kinds == [router.EMBED_KIND] == ["query"]


def test_the_batch_embedder_is_the_single_turn_embedder(monkeypatch):
    from services.runtime.intent import router
    from services.runtime.knowledge import ingest

    seen: list[tuple[list[str], str]] = []
    monkeypatch.setattr(ingest, "_embed_batch",
                        lambda texts, provider=None, *, kind="passage":
                        seen.append((list(texts), kind)) or [[1.0] for _ in texts])
    assert router.embed_many(["a", "b"]) == [[1.0], [1.0]]
    assert seen == [(["a", "b"], "query")]


# ── 2. topic-free meta-turns (OQ-R2-3) ───────────────────────────────────────

@pytest.mark.parametrize("text", [
    "anh ơi cho em hỏi chút được ko ạ",                         # g-0294
    "cho em hỏi xíu về cái này với",                            # g-0300
    "anh ơi em hỏi cái này tí được ko",                         # g-0303
    "anh ơi cái này là sao ạ",                                  # g-0308
    "oke em nhé",                                               # g-0298 (was a RUN)
    "Chào anh ạ, cái này là sao vậy ạ?",                        # h-0118
    "Em chào sếp, cho em hỏi tí về vụ này được không?",         # h-0120
    "Dạ em chào mọi người, cho em hỏi chút xíu được ko ạ?",     # h-0122
    "Chào chị, chị giải thích giúp em cái này với?",            # h-0124
    "Em chào anh, cái này có cần lưu ý gì không anh?",          # h-0126
])
def test_meta_turns_without_a_topic_are_topic_free(text):
    assert mood.topic_free(text)


@pytest.mark.parametrize("text", [
    "cho em hỏi về lương tháng 13",            # a topic word
    "Ai biết về vụ quy định mới không",        # "quy định mới" is a topic
    "anh ơi sao rồi",                          # status mood marker
    "dạy em với",                              # teach mood marker
    "chỉ việc cho bạn kia hộ mình cái",        # a request (teach seed row)
    "xong chưa ạ",
    "",
])
def test_a_turn_with_a_topic_or_a_mood_marker_is_not(text):
    assert not mood.topic_free(text)


def test_a_topic_free_turn_is_smalltalk_not_the_kb():
    """RED without the rule: kb:default is nearest (g-0300 shape) and would be routed."""
    res = sad.resolve(_ranked(("kb:default", 0.949), ("smalltalk", 0.930),
                              ("kb:hr", 0.928), ("teach", 0.907)),
                      S, question="cho em hỏi xíu về cái này với")
    assert (res.decision, res.label, res.reason) == ("route", "smalltalk", "topic_free")


def test_a_topic_free_turn_never_starts_a_run():
    """g-0298 "oke em nhé" was routed to skill:fetch (effectful) on the fixed harness."""
    res = sad.resolve(_ranked(("smalltalk", 0.953), ("skill:fetch", 0.952),
                              ("action:knowledge.search", 0.904)), S, question="oke em nhé")
    assert (res.decision, res.label) == ("route", "smalltalk")


def test_without_a_smalltalk_label_a_topic_free_turn_is_asked():
    res = sad.resolve(_ranked(("kb:default", 0.95), ("skill:fetch", 0.94)), S,
                      question="anh ơi cái này là sao ạ")
    assert res.decision == "clarify" and res.reason == "topic_free"
    assert res.chips[-1] == "kb:default"


# ── 3. clarify chips keep the family's nearest evidence ──────────────────────

#: heldout h-0073 "kéo file từ bên kia về cho tui với" (measured Stage-A numbers).
H0073 = (("skill:extractor", 0.895, 0.890), ("skill:report", 0.888, 0.894),
         ("teach", 0.885, 0.875), ("workflow:wf_leave_request", 0.876, 0.867),
         ("skill:fetch", 0.870, 0.939), ("brain", 0.861, 0.850),
         ("kb:default", 0.84, 0.84))


def test_the_family_cap_keeps_the_label_with_the_nearest_example():
    """RED when the cap keeps the top-n by score only: skill:fetch has the closest
    paraphrase (0.939) but is 4th of its family by balanced score."""
    kept = stage_a.family_top(_ranked(*H0073), "task", 3)
    assert [c.label for c in kept] == ["skill:extractor", "skill:report", "skill:fetch"]


def test_the_family_top_is_plain_score_order_when_the_nearest_is_already_in():
    rows = _ranked(("skill:a", 0.9, 0.95), ("skill:b", 0.89), ("skill:c", 0.88),
                   ("skill:d", 0.87, 0.90))
    assert [c.label for c in stage_a.family_top(rows, "task", 3)] == [
        "skill:a", "skill:b", "skill:c"]


def test_the_clarify_card_offers_the_nearest_candidate():
    res = sad.resolve(_ranked(*H0073), S, question="kéo file từ bên kia về cho tui với")
    assert res.decision == "clarify" and res.reason == "ambiguous"
    assert "skill:fetch" in res.chips[:3] and res.chips[-1] == "kb:default"


def test_the_shortlist_keeps_the_nearest_candidate_too():
    """Stage B is offered the same candidate the clarify card shows."""
    labels = [c.label for c in stage_a.shortlist(_ranked(*H0073))]
    assert "skill:fetch" in labels and "kb:default" in labels
    assert sum(lab.startswith(("skill:", "workflow:")) for lab in labels) <= 3


# ── 4. a request's object is not a question ──────────────────────────────────

@pytest.mark.parametrize("text", [
    "Check sao kê MBBank xem có lỗi gì ko",                     # g-0013
    "kiểm tra giúp em hóa đơn tháng 9 xem có lỗi gì ko ạ",      # g-0060
    "rà lại hóa đơn tháng 9 xem có sai sót gì về mst ko",       # g-0059
    "soát lại đống hóa đơn điện tử tháng 9 đi xem có thiếu sót gì ko",  # h-0023
    "keo du lieu ve xem nao",                                   # g-0188
    "check xem co van ban nao ve thay doi gia cung khong",      # g-0240
    "tim ho tui document ve quy trinh xu ly hang loi",          # g-0236
])
def test_a_request_with_an_embedded_check_is_work_not_a_question(text):
    """RED without ``request_object`` / the request-head topic rule: every one of these
    went to the KB (kb_misroute 9/176 on golden with the fixed harness)."""
    assert sad.asks_for_work(text) and not sad.asks_about(text)


@pytest.mark.parametrize("text", [
    "tổng hợp đơn nghỉ phép thì cần chuẩn bị file nào ạ",       # chat cr-004 (WH "nào")
    "doi soat sao ke lam nhu the nao",                           # chat cr-006
    "làm thêm giờ ngày chủ nhật tính lương thế nào",             # chat cr-023
    "hướng dẫn em cách xin nghỉ phép",
    "quy dinh xin nghi phep phai bao truoc bao nhieu ngay",
    "Xuất data chuỗi vaccine có dữ liệu cá nhân thì cần cấp nào duyệt?",
])
def test_a_real_question_keeps_its_question_reading(text):
    """Guards against over-reach: a WH "nào" that ends a question, a "how" phrase, a
    "hướng dẫn" that OPENS the turn are still questions (no false run)."""
    assert sad.asks_about(text)


def test_request_object_drops_only_indefinite_and_hortative_frames():
    assert mood.request_object("check sao kê xem có lỗi gì ko") == "check sao ke xem   ko"
    assert mood.request_object("kéo dữ liệu về xem nào") == "keo du lieu ve"
    assert mood.request_object("cần chuẩn bị file nào ạ") == "can chuan bi file nao a"


# ── 5. a run must beat the best non-run reading (orchestrator decision on OQ-R2b-1) ──

#: measured Stage-A rows (label, score, best) of golden g-0221 / g-0222 / g-0224.
EFFECTFUL_TIES = {
    "tìm cho tui cái quyết định về thưởng tết với": (
        ("workflow:wf_leave_request", 0.892, 0.883), ("kb:hr", 0.891, 0.884),
        ("kb:default", 0.878, 0.864), ("teach", 0.871, 0.866)),
    "check hộ cái văn bản quy định nghỉ phép mới nhất nha": (
        ("workflow:wf_leave_request", 0.908, 0.924), ("kb:hr", 0.893, 0.888),
        ("workflow:wf_einvoice_check", 0.882, 0.884), ("kb:default", 0.876, 0.873)),
    "lấy hộ tui cái quyết định bổ nhiệm nhân sự mới": (
        ("workflow:wf_leave_request", 0.893, 0.896), ("kb:hr", 0.877, 0.876),
        ("teach", 0.872, 0.876), ("kb:default", 0.871, 0.859)),
}


@pytest.mark.parametrize("text", sorted(EFFECTFUL_TIES))
def test_a_run_close_to_a_non_run_reading_is_asked_never_started(text):
    """RED without the effectful-margin rule: all three STARTED wf_leave_request."""
    res = sad.resolve(_ranked(*EFFECTFUL_TIES[text]), S, question=text)
    assert res.decision == "clarify" and res.reason == "effectful_margin"
    assert res.chips[0] == "workflow:wf_leave_request" and "kb:hr" in res.chips
    assert res.chips[-1] == "kb:default"


def test_a_run_well_ahead_of_every_non_run_reading_routes():
    res = sad.resolve(_ranked(("workflow:wf_a", 0.95), ("kb:hr", 0.90), ("teach", 0.85)),
                      S, question="chạy việc a giúp em")
    assert (res.decision, res.label) == ("route", "workflow:wf_a")


def test_the_effectful_margin_is_the_tenant_threshold_and_the_tier_arbitrates():
    rows = _ranked(("workflow:wf_a", 0.95), ("kb:hr", 0.90))
    wide = IntentSettings(effectful_margin=0.06)
    assert sad.resolve(rows, wide, question="chạy việc a").decision == "clarify"
    tier = sad.resolve(rows, wide, question="chạy việc a", tier_enabled=True)
    assert (tier.decision, tier.reason) == ("t1", "effectful_margin")


def test_the_effectful_margin_is_a_documented_tenant_setting(monkeypatch):
    from services.runtime.intent import config

    assert config.KEY_EFFECTFUL_MARGIN == "intent.effectful_margin"
    assert config.DEFAULT_EFFECTFUL_MARGIN == config.DEFAULT_MARGIN_CLARIFY
    readers = config._readers()
    monkeypatch.setattr(config, "_readers", lambda: (
        lambda key, tenant, default: 0.05 if key == config.KEY_EFFECTFUL_MARGIN else default,
        readers[1], lambda key, tenant: None))
    assert config.load("t").effectful_margin == 0.05
