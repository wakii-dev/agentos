"""KB chat intent access — spec ``docs/specs/kb-chat-intent-access.html`` (#2965). Pure, no DB.

* R-4 (B04): a POLICY question ("quy định / chính sách / chế độ …") whose top Stage-A
  label is a run goes to the KB, not to a "which work?" card or the decision tier;
  imperatives ("tạo đơn nghỉ phép giúp em", "xin nghỉ phép") still reach the run.
* R-5 (B05): the router embeds ONE surface form — case and whitespace do not change
  the vector the corpus is compared with.
* R-6 (B06): a clarify option never shows a tool's machine identifier.

Scores are the Stage-A numbers measured on CI (``intent_event.t0_top``, long_chau,
2026-12-09). The PG halves (R-1..R-3) live in ``test_tb_perm_membership`` and
``test_tb_perm_intent_door``.
"""
from __future__ import annotations

import pytest

from services.runtime.intent import mood, router, stage_a
from services.runtime.intent import stage_a_decide as sad
from services.runtime.intent.config import IntentSettings
from services.runtime.intent import context as ctx
from services.runtime.intent.context import AllowedLabels

S = IntentSettings()

LEAVE_TYPES = "action:mcp:lc-leave.getLeaveTypes"
LEAVE_CREATE = "action:mcp:lc-leave-request.createLeaveRequest"
WF_LEAVE = "workflow:wf_leave_request"
WF_UNPAID = "workflow:wf_hr_12f.example"


def _sc(label, score):
    return stage_a.Scored(label, score, stage_a.family_of(label), score, score)


def _ranked(*rows):
    return tuple(sorted((_sc(*r) for r in rows), key=lambda c: (-c.score, c.label)))


#: "tôi muốn hỏi quy định chế độ nghỉ phép" (B04, decision was clarify).
B04 = _ranked((LEAVE_TYPES, 0.9328), (WF_LEAVE, 0.9318), (LEAVE_CREATE, 0.9277),
              ("status:wf_leave_request", 0.9250), ("kb:default", 0.9010))
#: "chính sách nghỉ không lương" (B05, decision was clarify).
B05 = _ranked((WF_UNPAID, 0.9034), ("kb:default", 0.9020), (WF_LEAVE, 0.8913))


# ── R-4: a policy question goes to the KB ────────────────────────────────────

@pytest.mark.parametrize("question", [
    "tôi muốn hỏi quy định chế độ nghỉ phép", "chính sách nghỉ phép",
    "chính sách nghỉ phép cho cán bộ quản lí", "chính sách nghỉ không lương",
    "Chính sách nghỉ không lương", "hãy tìm thông tin về quy định dữ liệu", "chế độ nghỉ",
])
def test_a_policy_turn_is_read_as_a_policy_question(question):
    assert mood.asks_about_policy(question)


@pytest.mark.parametrize("question", [
    "tạo đơn nghỉ phép giúp em", "xin nghỉ phép", "Tôi muốn nghỉ phép",
    "xin nghỉ phép thứ 3 tuần sau, lý do việc gia đình", "xin nghỉ theo chế độ thai sản",
    "đăng ký chế độ thai sản", "chạy quy trình chế độ thai sản", "Nghỉ phép không lương",
])
def test_work_under_a_policy_is_not_a_policy_question(question):
    assert not mood.asks_about_policy(question)


@pytest.mark.parametrize("tier", [False, True])
@pytest.mark.parametrize("question, scored", [
    ("tôi muốn hỏi quy định chế độ nghỉ phép", B04),
    ("chính sách nghỉ không lương", B05),
    ("Chính sách nghỉ không lương", B05),
])
def test_stage_a_sends_a_policy_question_to_the_kb(question, scored, tier):
    """RED without the R-4 rule: B04 became a clarify card with raw tool chips."""
    res = sad.resolve(scored, S, question=question, tier_enabled=tier)
    assert (res.decision, res.label, res.reason) == (
        sad.DECISION_ROUTE, "kb:default", "policy_question")


@pytest.mark.parametrize("question", ["tạo đơn nghỉ phép giúp em", "xin nghỉ phép"])
def test_an_imperative_on_the_same_scores_still_reaches_the_work(question):
    res = sad.resolve(B04, S, question=question)
    assert res.reason != "policy_question"
    assert not res.label.startswith("kb:")


def test_no_kb_label_means_no_kb_route():
    """The caller has no KB label to go to: the rule does not invent one."""
    scored = tuple(c for c in B04 if not c.label.startswith("kb:"))
    assert sad.resolve(scored, S, question="chính sách nghỉ phép").reason != "policy_question"


def test_router_decide_follows_the_same_rule():
    top = tuple(router.Candidate(c.label, c.score) for c in B04)
    out = router.decide(top, S, question="tôi muốn hỏi quy định chế độ nghỉ phép")
    assert (out.decision, out.reason) == (router.DECISION_FALLBACK, "policy_question")
    assert router.decide(top, S, question="tạo đơn nghỉ phép giúp em").reason \
        != "policy_question"


# ── R-5: one surface form for the embedder ───────────────────────────────────

def test_both_casings_normalise_to_the_same_text():
    assert router.normalize_text("Chính sách  nghỉ không lương ") == \
        router.normalize_text("chính sách nghỉ không lương") == "chính sách nghỉ không lương"


def test_the_turn_embedder_sees_the_normalised_text(monkeypatch):
    """RED when ``router.embed`` passes the raw turn (B05: 0.9113 vs 0.9055)."""
    from services.runtime.ai import kb_answer_router

    seen: list[str] = []
    monkeypatch.setattr(kb_answer_router, "embed_question",
                        lambda text: seen.append(text) or [1.0])
    router.embed("Chính sách nghỉ không lương")
    router.embed("chính sách   nghỉ không lương")
    assert seen == ["chính sách nghỉ không lương"] * 2


def test_the_corpus_embedder_sees_the_normalised_text(monkeypatch):
    from services.runtime.knowledge import ingest

    seen: list[list[str]] = []
    monkeypatch.setattr(ingest, "_embed_batch", lambda texts, provider=None, *,
                        kind="passage": seen.append(list(texts)) or [[1.0] for _ in texts])
    router.embed_many(["Xin Nghỉ Phép", "xin nghỉ phép"])
    assert seen == [["xin nghỉ phép", "xin nghỉ phép"]]


class _Cur:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        if sql.lstrip().startswith("UPDATE"):
            self.db.updates.append(params)
        elif "SELECT id, text" in sql:
            self.db.rows_out = [{"id": 1, "text": "Xin Nghỉ"}, {"id": 2, "text": "kb"}]

    def fetchall(self):
        return self.db.rows_out


class _Conn:
    def __init__(self):
        self.updates: list = []
        self.rows_out: list = []
        self.commits = 0

    def cursor(self):
        return _Cur(self)

    def commit(self):
        self.commits += 1


def test_reembed_rewrites_every_row_only_on_apply():
    from services.runtime.intent import backfill

    conn = _Conn()
    dry = backfill.reembed_tenant(conn, tenant_id="t", apply=False,
                                  embed_many=lambda texts: [[0.5]] * len(texts))
    assert (dry["rows"], dry["reembedded"], conn.updates) == (2, 0, [])
    done = backfill.reembed_tenant(conn, tenant_id="t", apply=True, batch=1,
                                   embed_many=lambda texts: [[0.5]] * len(texts))
    assert done["reembedded"] == 2 and [p[1] for p in conn.updates] == [1, 2]


# ── R-6: clarify options never show a tool identifier ────────────────────────

def test_a_tool_title_is_vietnamese_or_empty():
    assert ctx._tool_title({"name": "mcp:lc-leave.getLeaveTypes",
                        "display_name": "lc-leave · getLeaveTypes",
                        "description": "Danh sách loại nghỉ phép."}) == "Danh sách loại nghỉ phép"
    assert ctx._tool_title({"name": "mcp:srv.getThing", "display_name": "srv · getThing",
                        "description": ""}) == ""
    assert ctx._tool_title({"name": "fetch_url", "display_name": "Tải dữ liệu từ URL"}) \
        == "Tải dữ liệu từ URL"


def test_a_clarify_option_without_a_human_title_is_omitted():
    """RED when ``_clarify_options`` falls back to the label / ``server · tool``."""
    from services.runtime.intent.gateway import _clarify_options

    allowed = AllowedLabels(labels=(LEAVE_TYPES, "action:mcp:srv.getThing", "kb:default"),
                            titles={LEAVE_TYPES: "Danh sách loại nghỉ phép",
                                    "action:mcp:srv.getThing": "",
                                    "kb:default": "Hỏi đáp quy trình/quy định"})
    opts = _clarify_options((), allowed, chips=(LEAVE_TYPES, "action:mcp:srv.getThing",
                                                "kb:default"))
    assert [o["title"] for o in opts] == ["Danh sách loại nghỉ phép",
                                          "Hỏi đáp quy trình/quy định"]
    assert allowed.title_of("action:mcp:srv.getThing") == "action:mcp:srv.getThing"
