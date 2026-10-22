"""kb-faq-admin-restore T-9 (R-6, OQ-6): regenerate ONLY untouched machine FAQs that fail
the new gate; never write a human-touched one.

Each test is red when its piece is reverted:

* selection = ``origin='generated'`` + no edit + gate-stamped release + no human decision
  in ``kb_gate_log`` + failing R-3 (heading-only / missing qualifier) or R-4 (same-document
  near-duplicate). Machine FAQs that pass are untouched;
* human-approved, human-decided and human-edited FAQs are BYTE-identical after ``--apply``
  — including when the re-derivation re-proposes the very same question with another
  answer (the publish gate's protection, ``faq_regen.is_protected``);
* the superseded machine FAQ is archived (soft, journalled), and the regenerated one is a
  NEW row entering the approval chain;
* ``--dry-run`` writes nothing; a second ``--apply`` changes 0 rows; ``--tenant`` scopes.

The model is stubbed at the gateway seam (``ai.gateway.call_tool``), the same way the
``faq_gen`` tests do; the "workflow" is the derive activity body run inline (propose →
``faq_publish.publish_derived``), so the publish path under test is the production one.
Synthetic text modelled on v3 doc 308 (no HR content).
"""
from __future__ import annotations

import math

import pytest

from services.api._kb_db import kb_connection
from services.api.config import get_embedding_dim
from services.runtime.ai.gateway import ToolCallOutcome
from services.runtime.knowledge import faq_gate as gate
from services.runtime.knowledge import faq_gen, faq_publish, faq_regen, faq_regen_cli, faq_store
from services.runtime.knowledge.structure import split_sections
from services.tests._kb_doc_fixtures import TENANT, doc, scope

OTHER_TENANT = "long_chau"
BODY = """Điều 2. Đối tượng và điều kiện áp dụng
1. Đối với CBNV level 2:
- Có thâm niên làm việc tại công ty từ 5 năm trở lên.
2. Đối với CBNV level 4 trở lên:
- Có thâm niên làm việc tại công ty từ 3 năm trở lên.
Điều 3. Hiệu lực thi hành
Quyết định có hiệu lực kể từ ngày 01/06/2023.
"""
SPAN_L2 = "- Có thâm niên làm việc tại công ty từ 5 năm trở lên."
SPAN_L4 = "- Có thâm niên làm việc tại công ty từ 3 năm trở lên."
SPAN_EFF = "Quyết định có hiệu lực kể từ ngày 01/06/2023."
Q_NO_LEVEL = "Điều kiện để được hưởng chế độ FPT Care là gì?"          # FAQ 3999 shape
Q_HUMAN = "Cần thâm niên bao lâu để được hưởng FPT Care?"              # same flaw, but human-owned


def _vec(axis: int, cos: float = 1.0) -> list[float]:
    vec = [0.0] * get_embedding_dim()
    vec[axis] = float(cos)
    vec[axis + 1] = math.sqrt(max(0.0, 1.0 - cos * cos))
    return vec


def _sections(document_id: int, tenant: str) -> dict[str, dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, ord, section_path FROM kb_section WHERE document_id = %s "
                    "AND tenant_id = %s ORDER BY ord", (document_id, tenant))
        rows = [dict(r) for r in cur.fetchall()]
    texts = {s.ord: s.text for s in split_sections(BODY)}
    out = {}
    for needle in (SPAN_L2, SPAN_L4, SPAN_EFF):
        row = next(r for r in rows if needle in texts[int(r["ord"])])
        out[needle] = row
    return out


def _faq(conn, tenant: str, document_id: int, section: dict, question: str, span: str, *,
         vec: list[float] | None, **extra) -> int:
    return faq_store.insert_faq(
        conn, tenant, question=question, answer=span, answer_spans=[span],
        document_id=document_id, section_id=int(section["id"]),
        section_path=str(section["section_path"]), section_ord=int(section["ord"]),
        status=extra.pop("status", "published"),
        published_by=extra.pop("published_by", "gate:test"), embedding=vec, **extra)


def _snapshot(ids) -> dict[int, dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, to_jsonb(f) AS row FROM kb_faq f WHERE id = ANY(%s)",
                    (list(ids),))
        return {int(r["id"]): r["row"] for r in cur.fetchall()}


def _all_rows(tenant: str) -> dict[int, dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, to_jsonb(f) AS row FROM kb_faq f WHERE tenant_id = %s",
                    (tenant,))
        rows = {int(r["id"]): r["row"] for r in cur.fetchall()}
        cur.execute("SELECT count(*) AS n FROM kb_gate_log WHERE tenant_id = %s", (tenant,))
        rows[-1] = {"gate_log_rows": int(cur.fetchone()["n"])}
    return rows


@pytest.fixture()
def corpus():
    """One FPT-Care-shaped document per tenant with machine and human FAQs."""
    document_id = doc(scope_id=scope(TENANT), title="Chính sách FPT Care", doc_code="FC-R1",
                      body=BODY)
    other_doc = doc(tenant=OTHER_TENANT, scope_id=scope(OTHER_TENANT),
                    title="Chính sách FPT Care LC", doc_code="FC-R2", body=BODY)
    sec, other_sec = _sections(document_id, TENANT), _sections(other_doc, OTHER_TENANT)
    with kb_connection() as conn:
        ids = {
            # machine, failing R-3
            "bad_qualifier": _faq(conn, TENANT, document_id, sec[SPAN_L2], Q_NO_LEVEL,
                                  SPAN_L2, vec=_vec(0)),
            "bad_heading": _faq(conn, TENANT, document_id, sec[SPAN_L2],
                                "Chế độ này áp dụng cho đối tượng nào?",
                                "1. Đối với CBNV level 2:", vec=_vec(2)),
            # machine, passing
            "good": _faq(conn, TENANT, document_id, sec[SPAN_EFF],
                         "Quyết định có hiệu lực từ ngày nào?", SPAN_EFF, vec=_vec(4)),
            # machine near-duplicate of "good" (R-4) — no qualifier difference
            "dup": _faq(conn, TENANT, document_id, sec[SPAN_EFF],
                        "Quyết định này có hiệu lực từ ngày nào vậy?", SPAN_EFF, vec=_vec(4, 0.97)),
            # human-owned, with the SAME flaws — never selected, never written
            "human_released": _faq(conn, TENANT, document_id, sec[SPAN_L4], Q_HUMAN, SPAN_L4,
                                   vec=_vec(6), published_by="approval:hr.lead"),
            "human_decided": _faq(conn, TENANT, document_id, sec[SPAN_L2],
                                  "Điều kiện thâm niên để hưởng FPT Care?", SPAN_L2,
                                  vec=_vec(8)),
            "human_edited": _faq(conn, TENANT, document_id, sec[SPAN_L2],
                                 "Thâm niên tối thiểu là bao nhiêu năm?", SPAN_L2,
                                 vec=_vec(10), origin="manual", edited_by="hr.editor"),
            "other_tenant_bad": _faq(conn, OTHER_TENANT, other_doc, other_sec[SPAN_L2],
                                     Q_NO_LEVEL, SPAN_L2, vec=_vec(12)),
        }
        faq_store.log_gate(conn, TENANT, subject_kind=gate.SUBJECT_FAQ,
                           decision="stage_approved", subject_id=ids["human_decided"],
                           document_id=document_id, reason_code=gate.REASON_OK,
                           actor="hr.manager", actor_role="kb.approver")
        conn.commit()
    return {"doc": document_id, "other_doc": other_doc, "ids": ids, "sections": sec}


def _model(monkeypatch, *, reproposals):
    """The derive call re-proposes ``reproposals`` (question, span) for any section that
    contains the span; nothing else. No network."""
    def call_tool(_llm, *, payload, tool, **_kw):
        text = payload["section_text"]
        faqs = [{"question": q, "answer_spans": [s]} for q, s in reproposals if s in text]
        return ToolCallOutcome(data={"faqs": faqs, "facts": []})

    monkeypatch.setattr("services.runtime.ai.gateway.call_tool", call_tool)
    monkeypatch.setattr("services.runtime.knowledge.faq_revise.revise_proposal",
                        lambda proposal, *a, **k: proposal)


def _inline_derive(dispatched: list):
    """What ``KbDeriveKnowledgeWorkflow`` runs, inline: propose → publish_derived."""
    def dispatch(tenant_id: str, document_id: int) -> dict:
        with kb_connection() as conn:
            document = gate.load_document(conn, tenant_id, document_id)
            sections = split_sections(document["content"])
            proposals = faq_gen.propose_for_sections(sections, tenant_id=tenant_id, mock=False,
                                                     document_title=document["title"])
            faq_publish.publish_derived(conn, tenant_id, document_id, proposals,
                                        actor=faq_regen.ACTOR)
            conn.commit()
        dispatched.append((tenant_id, document_id))
        return {"started": True, "reason": "inline"}
    return dispatch


def _run(**kw) -> dict:
    with kb_connection() as conn:
        return faq_regen.run(conn, **kw)


# ── selection ────────────────────────────────────────────────────────────────


def test_only_untouched_machine_faqs_that_fail_are_selected(corpus):
    ids = corpus["ids"]
    report = _run(tenant_id=TENANT, dry_run=True)
    chosen = {i["faq_id"]: (i["reason"], i["action"]) for i in report["items"]}
    assert chosen == {
        ids["bad_qualifier"]: (gate.REASON_QUESTION_MISSING_QUALIFIER,
                               faq_regen.ACTION_REGENERATE),
        ids["bad_heading"]: (gate.REASON_ANSWER_HEADING_ONLY, faq_regen.ACTION_REGENERATE),
        ids["dup"]: (gate.REASON_DUPLICATE, faq_regen.ACTION_HOLD_DUPLICATE),
    }
    assert report["by_reason"] == {gate.REASON_ANSWER_HEADING_ONLY: 1,
                                   gate.REASON_DUPLICATE: 1,
                                   gate.REASON_QUESTION_MISSING_QUALIFIER: 1}
    assert report["by_tenant"] == {TENANT: 3}


def test_human_touch_is_recognised_from_row_and_journal(corpus):
    ids = corpus["ids"]
    with kb_connection() as conn:
        rows = {k: faq_store.get_faq(conn, TENANT, v) for k, v in ids.items()
                if k != "other_tenant_bad"}
        touched = {k for k, r in rows.items() if faq_regen.is_human_touched(conn, TENANT, r)}
    assert touched == {"human_released", "human_decided", "human_edited"}


def test_dry_run_writes_nothing_and_reports_every_tenant(corpus):
    before = {t: _all_rows(t) for t in (TENANT, OTHER_TENANT)}
    report = _run(dry_run=True)
    assert report["by_tenant"] == {OTHER_TENANT: 1, TENANT: 3}
    assert report["dispatched"] == []
    assert {t: _all_rows(t) for t in (TENANT, OTHER_TENANT)} == before


# ── apply ────────────────────────────────────────────────────────────────────


def test_apply_regenerates_without_touching_human_faqs_and_is_idempotent(corpus, monkeypatch):
    ids = corpus["ids"]
    protected = [ids["human_released"], ids["human_decided"], ids["human_edited"], ids["good"]]
    before = _snapshot(protected)
    other_before = _all_rows(OTHER_TENANT)
    good_q = "CBNV level 2 cần thâm niên bao lâu để hưởng FPT Care?"
    # The re-derivation proposes a fixed question AND re-proposes the human-released
    # question with ANOTHER answer: the human row must still be left byte-identical.
    _model(monkeypatch, reproposals=[(good_q, SPAN_L2),
                                     (Q_HUMAN, "2. Đối với CBNV level 4 trở lên:")])
    dispatched: list = []
    report = _run(tenant_id=TENANT, dry_run=False, dispatch=_inline_derive(dispatched))

    assert report["selected"] == 3 and dispatched == [(TENANT, corpus["doc"])]
    assert _snapshot(protected) == before, "human-owned + passing FAQs must be byte-identical"
    assert _all_rows(OTHER_TENANT) == other_before, "--tenant scopes every write"
    with kb_connection() as conn:
        old = [faq_store.get_faq(conn, TENANT, ids[k]) for k in ("bad_qualifier", "bad_heading")]
        held = faq_store.get_faq(conn, TENANT, ids["dup"])
        fresh = [r for r in faq_store.list_faq(conn, TENANT, document_id=corpus["doc"],
                                               limit=500) if r["question"] == good_q]
    assert {(r["status"], r["retract_reason"]) for r in old} == {
        ("archived", f"regen:{gate.REASON_QUESTION_MISSING_QUALIFIER}"),
        ("archived", f"regen:{gate.REASON_ANSWER_HEADING_ONLY}")}
    assert (held["status"], held["approval_stage_id"], held["needs_dup_review"],
            held["near_dup_of"]) == ("candidate", None, True, ids["good"])
    assert len(fresh) == 1 and fresh[0]["id"] not in ids.values(), "a NEW row, not an overwrite"
    assert fresh[0]["status"] in ("candidate", "published")
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT decision FROM kb_gate_log WHERE tenant_id = %s AND subject_id = "
                    "ANY(%s) AND actor = %s", (TENANT, [ids["bad_qualifier"], ids["bad_heading"]],
                                              faq_regen.ACTOR))
        assert {r["decision"] for r in cur.fetchall()} == {"superseded"}

    after_first = _all_rows(TENANT)
    second = _run(tenant_id=TENANT, dry_run=False, dispatch=_inline_derive(dispatched))
    assert second["selected"] == 0 and len(dispatched) == 1
    assert _all_rows(TENANT) == after_first, "a second --apply changes 0 rows"


def test_a_source_that_is_not_live_is_flagged_not_regenerated(corpus, monkeypatch):
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET effective_to = CURRENT_DATE - 1 WHERE id = %s",
                    (corpus["doc"],))
        conn.commit()
    report = _run(tenant_id=TENANT, dry_run=False, dispatch=lambda *a: pytest.fail("no derive"))
    flagged = [i for i in report["items"] if i["action"] == faq_regen.ACTION_FLAG]
    assert {i["faq_id"] for i in flagged} == {corpus["ids"]["bad_qualifier"],
                                             corpus["ids"]["bad_heading"]}
    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, corpus["ids"]["bad_qualifier"])
    assert (row["needs_review"], row["needs_review_reason"]) == (
        True, gate.REASON_QUESTION_MISSING_QUALIFIER)
    assert _run(tenant_id=TENANT, dry_run=True)["selected"] == 0, "flagged ⇒ not re-selected"


def test_cli_dry_run_is_the_default_and_apply_needs_temporal(corpus, monkeypatch, capsys):
    before = _all_rows(TENANT)
    assert faq_regen_cli.main(["--tenant", TENANT]) == 0
    assert "dry-run" in capsys.readouterr().out
    assert _all_rows(TENANT) == before
    monkeypatch.setattr("services.api.config.get_temporal_host", lambda *a, **k: None)
    assert faq_regen_cli.main(["--apply", "--tenant", TENANT]) == 3
    assert _all_rows(TENANT) == before, "no queue ⇒ nothing superseded"


def test_rederivation_never_rewrites_a_live_human_approved_generated_faq(corpus, monkeypatch):
    """The publish gate itself (any re-derivation, e.g. a re-ingest): the model re-proposes
    the question of a human-approved generated FAQ, in the SAME section, with OTHER spans.
    Before R-6 a passing answer overwrote it (back into the chain) and a failing one
    quarantined it as ``rejected``; now both leave it byte-identical. Red without
    ``faq_regen.is_protected`` in ``faq_publish._gate_one_faq``."""
    ids, sec = corpus["ids"], corpus["sections"]
    q_eff = "Khi nào quyết định có hiệu lực?"
    with kb_connection() as conn:
        approved = _faq(conn, TENANT, corpus["doc"], sec[SPAN_EFF], q_eff, SPAN_EFF,
                        vec=_vec(14), published_by="approval:hr.director")
        conn.commit()
    watched = [approved, ids["human_released"], ids["human_decided"]]
    before = _snapshot(watched)
    _model(monkeypatch, reproposals=[
        (q_eff, "Điều 3. Hiệu lực thi hành\n" + SPAN_EFF),                     # passes the gate
        (Q_HUMAN, "2. Đối với CBNV level 4 trở lên:\n" + SPAN_L4),             # refused (level)
        ("Điều kiện thâm niên để hưởng FPT Care?", "1. Đối với CBNV level 2:"),  # refused (heading)
    ])
    _inline_derive([])(TENANT, corpus["doc"])
    assert _snapshot(watched) == before


def test_a_section_that_cannot_be_reverified_is_reported_not_silently_skipped(corpus):
    """A stored section whose hash no longer matches today's split (kind docs 12/107/108)
    cannot be re-checked: its machine FAQ are listed under ``skipped`` with the reason, and
    the CLI prints them — fail-loud, never a silent zero."""
    sec = corpus["sections"][SPAN_L2]
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_section SET content_hash = 'stale' WHERE id = %s",
                    (int(sec["id"]),))
        conn.commit()
    report = _run(tenant_id=TENANT, dry_run=True)
    skipped = {s["faq_id"] for s in report["skipped"]}
    assert {corpus["ids"]["bad_qualifier"], corpus["ids"]["bad_heading"]} <= skipped
    assert {s["reason"] for s in report["skipped"]} == {faq_regen.SKIP_SECTION_UNVERIFIABLE}
    assert report["skipped_by_document"] == {f"{TENANT}/doc#{corpus['doc']}": len(skipped)}


def test_a_machine_faq_with_no_section_binding_is_reported_with_its_own_reason(corpus):
    with kb_connection() as conn:
        faq_id = faq_store.insert_faq(
            conn, TENANT, question=Q_NO_LEVEL, answer=SPAN_L2, answer_spans=[SPAN_L2],
            document_id=corpus["doc"], status="published", published_by="gate:test",
            embedding=_vec(16))
        conn.commit()
    report = _run(tenant_id=TENANT, dry_run=True)
    assert {"faq_id": faq_id, "tenant_id": TENANT, "document_id": corpus["doc"],
            "reason": faq_regen.SKIP_NO_SECTION} in report["skipped"]
    assert report["skipped_by_reason"] == {faq_regen.SKIP_NO_SECTION: 1}


def test_apply_refuses_before_archiving_when_the_tenant_derive_route_is_unconfigured(
        corpus, monkeypatch):
    """ADR-0084: a tenant opted into the ``faq`` tier whose env is missing would re-derive
    nothing — --apply must fail loud BEFORE archiving the FAQ it was going to replace."""
    from services.api.config_llm import LLMTierNotConfiguredError

    monkeypatch.setattr("services.runtime.ai.llm_feature_tier.opt_in_tier",
                        lambda feature, tenant: "faq" if tenant == TENANT else None)
    for name in ("PROVIDER", "MODEL", "BASE_URL"):
        monkeypatch.delenv(f"LLM_{name}_FAQ", raising=False)
    before = _all_rows(TENANT)
    with pytest.raises(LLMTierNotConfiguredError):
        _run(tenant_id=TENANT, dry_run=False, dispatch=lambda *a: pytest.fail("no derive"))
    assert _all_rows(TENANT) == before, "nothing archived, held or flagged"
