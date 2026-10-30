"""T-2 (spec ``kb-learning-loop`` R-1 + R-2) — ``kb_unanswered.diagnosis`` + cause groups.

* **R-1 persistence (PG cascade):** every backlog row written by the refusal door carries
  the turn's trace + the row's own reason/tier/verdict, valid against
  ``kb_unanswered_diagnosis.schema.json`` (whose ``safe`` definition is the redaction
  rule), with no question or passage text; the FAQ-nearest hook fills ``faq.nearest``;
  a diagnosis fault never retracts the refusal.
* **R-2 classifier (pure):** the rules file is versioned data and fails loud when
  malformed; each group is reached by the trace feature that defines it; per-turn
  rerank status tells off from degraded/misconfigured.
* **Migration** twice; **API** group counts + per-row diagnosis + ``?group=`` filter,
  ``kb.admin`` only, tenant/department scoped.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import jsonschema
import pytest
from fastapi.testclient import TestClient

from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai import kb_turn_trace as tt
from services.runtime.ai import kb_unanswered_diagnosis as diag
from services.runtime.ai import kb_unanswered_groups as groups
from services.runtime.ai.metrics import KB_UNANSWERED
from services.tests.test_kb_answer_cascade import (  # noqa: F401 - autouse fixtures
    LEAVE_DOC, ForbiddenLLM, _chunk_with, _conversation, _faq, _ingest, _no_ambient_mock,
    _no_rewrite, _scope, _turn,
)

TENANT = "long_chau"
SCHEMA = json.loads(diag.SCHEMA_PATH.read_text(encoding="utf-8"))
REQUIRED_GROUPS = {
    "conflict_block", "conflict_real", "retrieval_ranking", "no_diacritics", "followup_gate",
    "redaction_masked_term", "verifier_reject", "composer_declined", "content_gap", "vague",
    "rerank_down", "other"}


def _row(conn, tenant=TENANT) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT id, reason, stopped_at_tier, diagnosis, diagnosis_group, "
                    "diagnosis_version FROM kb_unanswered WHERE tenant_id = %s "
                    "ORDER BY id DESC LIMIT 1", (tenant,))
        row = cur.fetchone()
    assert row is not None, "the refusal wrote no backlog row"
    return dict(row)


def _count(group: str) -> float:
    return KB_UNANSWERED.labels(group=group)._value.get()


# ── R-2: rules as data ───────────────────────────────────────────────────────


def test_rules_file_is_versioned_data_with_every_required_group():
    spec = groups.rules()
    assert spec["version"] and set(groups.group_codes()) >= REQUIRED_GROUPS
    assert spec["rules"][-1] == {"group": "other", "when": {}}
    assert all(g["label"] for g in groups.group_vocabulary())


@pytest.mark.parametrize("broken", [
    {"version": "x", "groups": [{"code": "other"}], "rules": [{"group": "nope", "when": {}}]},
    {"version": "x", "groups": [{"code": "other"}],
     "rules": [{"group": "other", "when": {"no_such_feature": 1}}, {"group": "other"}]},
    {"version": "x", "groups": [{"code": "other"}],
     "rules": [{"group": "other", "when": {"reason": {"like": "a"}}}, {"group": "other"}]},
    {"version": "x", "groups": [{"code": "other"}],
     "rules": [{"group": "other", "when": {"reason": "a"}}]},  # no fallback
])
def test_a_malformed_rules_file_fails_loud(tmp_path, monkeypatch, broken):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(broken), encoding="utf-8")
    monkeypatch.setattr(groups, "RULES_PATH", path)
    groups.rules.cache_clear()
    try:
        with pytest.raises(ValueError):
            groups.rules()
    finally:
        groups.rules.cache_clear()


def _d(reason="composer_no_answer", verdict="abstained", **extra) -> dict:
    base = {"row": {"reason": reason, "stopped_at_tier": "T2", "verdict": verdict},
            "backends": {"rerank": "applied", "rerank_status": "applied"}}
    base.update(extra)
    return base


HITS = {"retrieval": {"count": 2, "hits": [
            {"chunk_id": 1, "document_id": 10, "vector_score": 0.9},
            {"chunk_id": 2, "document_id": 20, "vector_score": 0.7}]},
        "admission": {"admitted_chunk_ids": [1, 2]}}
WEAK = {"retrieval": {"count": 1, "hits": [{"chunk_id": 1, "document_id": 10,
                                            "vector_score": 0.80}]},
        "admission": {"admitted_chunk_ids": [1]}}


@pytest.mark.parametrize("diagnosis,group", [
    (_d("kb_conflict_open", conflicts=[7], conflict_documents=[10], **HITS), "conflict_real"),
    (_d("kb_conflict_open", conflicts=[7], conflict_documents=[20], **HITS), "conflict_block"),
    (_d("followup_off_topic"), "followup_gate"),
    (_d("claim_not_in_cited_chunk", "verify_failed", **HITS), "verifier_reject"),
    (_d(redaction={"placeholders": 1, "kinds": ["NAME"]}, **HITS), "redaction_masked_term"),
    (_d(query={"unaccented": True}, **HITS), "no_diacritics"),
    (_d("ask_back_limit"), "vague"),
    (_d("evidence_below_threshold", backends={"rerank": "not_applied",
                                              "rerank_status": "misconfigured"}, **HITS),
     "rerank_down"),
    (_d("no_retrieval_hits"), "content_gap"),
    (_d("evidence_below_threshold", **HITS), "retrieval_ranking"),
    (_d("evidence_below_threshold", **WEAK), "content_gap"),
    (_d(faq={"pinned_ids": [5]}, **HITS), "composer_declined"),
    # stage 3: a declined question naming at most one topic word is vague (few_terms) …
    (_d(coverage={"terms": 1, "best_ratio": 1.0}, **HITS), "vague"),
    (_d(coverage={"terms": 0}, **HITS), "vague"),
    # … a pinned FAQ still wins, and enough topic words leave the old reading in place
    (_d(faq={"pinned_ids": [5]}, coverage={"terms": 1}, **HITS), "composer_declined"),
    (_d(coverage={"terms": 4, "best_ratio": 1.0}, **HITS), "content_gap"),
    (_d(**WEAK), "vague"),
    (_d(**HITS), "content_gap"),
    (_d("router_out_of_scope"), "other"),
    ({}, "other"),
])
def test_each_group_is_reached_by_the_feature_that_defines_it(diagnosis, group):
    assert groups.classify(diagnosis) == group


def test_rerank_status_tells_off_from_degraded_and_misconfigured(monkeypatch):
    from services.runtime.knowledge import component_health, rerank

    assert diag.rerank_status("applied") == "applied"
    assert diag.rerank_status("skipped") == "skipped"
    monkeypatch.setattr(rerank, "get_rerank_provider", lambda: None)
    assert diag.rerank_status("not_applied") == "off"

    def boom():
        raise rerank.RerankConfigError("no base url")

    monkeypatch.setattr(rerank, "get_rerank_provider", boom)
    assert diag.rerank_status("not_applied") == "misconfigured"
    monkeypatch.setattr(rerank, "get_rerank_provider", lambda: object())
    component_health.reset()
    try:
        assert diag.rerank_status("not_applied") == "not_applied"
        component_health.note_fault("rerank", TimeoutError("slow"), source="turn")
        assert diag.rerank_status("not_applied") == "degraded"
    finally:
        component_health.reset()


@dataclass
class _Turn:
    turn_id: str = "kbt_unit"
    search_question: str = "nghi phep nam bao nhieu ngay"
    standalone_question: str = ""
    redacted_question: str = "«NAME_1» nghỉ phép"


def test_faq_candidates_merge_best_similarity_per_id_and_query_unaccented_flag():
    turn = _Turn()
    tt.note_faq_candidates(turn, [{"id": 1, "sim": 0.70}, {"id": 2, "sim": 0.60}])
    tt.note_faq_candidates(turn, [{"id": 2, "sim": 0.90}, {"id": 3, "sim": 0.50},
                                  {"id": 4, "sim": 0.40}])
    assert tt.trace_of(turn).faq["nearest"] == [
        {"id": 2, "sim": 0.9}, {"id": 1, "sim": 0.7}, {"id": 3, "sim": 0.5}]
    tt.trace_of(turn).note_query(turn)
    assert tt.trace_of(turn).query["unaccented"] is True
    accented = _Turn(search_question="nghỉ phép năm")
    tt.trace_of(accented).note_query(accented)
    assert tt.trace_of(accented).query["unaccented"] is False


def test_build_is_schema_valid_and_carries_the_row_and_redaction():
    turn = _Turn()
    out = diag.build(turn, reason="composer_no_answer", tier="T2", verdict="abstained")
    jsonschema.validate(out, SCHEMA)
    assert out["row"] == {"reason": "composer_no_answer", "stopped_at_tier": "T2",
                          "verdict": "abstained"}
    assert out["redaction"]["kinds"] == ["NAME"]  # noted from the row's own question
    with pytest.raises(jsonschema.ValidationError):  # the schema IS the redaction rule
        jsonschema.validate({**out, "row": {**out["row"], "reason": "nghỉ phép năm"}}, SCHEMA)
    assert out["coverage"] is None  # no admission ran
    cov = {"terms": 3, "topk": 3, "topk_terms": 2, "topk_ratio": 0.6667, "best_ratio": 0.3333,
           "pool_terms": 3, "pool_ratio": 1.0, "documents": 2, "score_gap": 0.001,
           "top_table": True}
    jsonschema.validate({**out, "coverage": cov}, SCHEMA)
    for bad in ({**cov, "terms_found": ["nghi"]}, {**cov, "terms": "nghi"}):  # counts only
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**out, "coverage": bad}, SCHEMA)


# ── migration ────────────────────────────────────────────────────────────────


def test_migration_is_idempotent_and_complete(pg_conn):
    from services.runtime.migrations import kb_unanswered_diagnosis as mig

    mig.apply_postgres(pg_conn)
    mig.apply_postgres(pg_conn)
    for ddl in mig._ddl():  # the DDL itself is re-runnable, not only the probe
        with pg_conn.cursor() as cur:
            cur.execute(ddl)
    pg_conn.commit()
    assert mig.schema_complete(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_name = 'kb_unanswered' AND column_name LIKE 'diagnosis%%'")
        cols = {r["column_name"]: r["data_type"] for r in cur.fetchall()}
        cur.execute("SELECT indexdef FROM pg_indexes WHERE indexname = %s", (mig.INDEX,))
        index = cur.fetchone()["indexdef"]
    assert cols == {"diagnosis": "jsonb", "diagnosis_group": "text",
                    "diagnosis_version": "text"}
    assert "tenant_id, diagnosis_group, created_at" in index


# ── R-1: persisted by the refusal door (PG cascade) ──────────────────────────


def test_no_hits_row_carries_a_valid_redaction_safe_diagnosis(pg_conn, monkeypatch):
    ForbiddenLLM().install(monkeypatch)
    _scope(pg_conn, TENANT)
    before = _count("redaction_masked_term")
    question = "Nguyễn Văn Tèo được nghỉ bao nhiêu ngày?"
    _turn(pg_conn, question, conversation_id=_conversation(pg_conn))
    row = _row(pg_conn)
    d = row["diagnosis"]
    jsonschema.validate(d, SCHEMA)
    assert d["row"] == {"reason": row["reason"], "stopped_at_tier": row["stopped_at_tier"],
                        "verdict": "abstained"}
    assert d["stop"]["stage"] == tt.STAGE_SCOPE_RESOLUTION
    assert row["diagnosis_group"] == "redaction_masked_term"  # «NAME» in the question
    assert row["diagnosis_version"] == diag.diagnosis_version()
    assert _count("redaction_masked_term") == before + 1
    dumped = json.dumps(d, ensure_ascii=False)
    assert "Nguyễn" not in dumped and "Tèo" not in dumped and "nghỉ" not in dumped


def test_weak_evidence_row_records_the_nearest_faqs(pg_conn, monkeypatch):
    from services.runtime.ai import kb_answer

    ForbiddenLLM().install(monkeypatch)
    monkeypatch.setattr(kb_answer, "min_rrf_score", lambda: 10.0)
    scope_id = _scope(pg_conn, TENANT)
    doc = _ingest(pg_conn, TENANT, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id])
    faq_id = _faq(pg_conn, TENANT, question="thời gian thử việc tối đa là bao lâu",
                  spans=["Thử việc không quá 60 ngày."], document_id=doc["document_id"],
                  scope_ids=[scope_id])
    _turn(pg_conn, "nghỉ phép mấy ngày", conversation_id=_conversation(pg_conn))
    d = _row(pg_conn)["diagnosis"]
    jsonschema.validate(d, SCHEMA)
    assert faq_id in [n["id"] for n in d["faq"]["nearest"]]  # the router hook (R-1)
    assert d["row"]["reason"] == kb_answer.REASON_WEAK_EVIDENCE
    assert d["backends"]["rerank_status"] in ("applied", "skipped", "off", "not_applied",
                                              "degraded", "misconfigured")
    assert "Thử việc" not in json.dumps(d, ensure_ascii=False)


def test_open_conflict_on_the_answering_document_is_a_real_conflict(pg_conn, monkeypatch):
    from services.runtime.ai import kb_answer

    ForbiddenLLM().install(monkeypatch)
    scope_id = _scope(pg_conn, TENANT)
    doc = _ingest(pg_conn, TENANT, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id])
    _chunk_with(pg_conn, doc["document_id"], "12 ngày")
    monkeypatch.setattr(
        kb_answer.conflict_gate, "blocking_conflicts",
        lambda conn, tenant_id, **kw: [{"conflict_id": 77,
                                        "document_ids": [doc["document_id"]]}])
    _turn(pg_conn, "nghỉ phép hằng năm bao nhiêu ngày", conversation_id=_conversation(pg_conn))
    row = _row(pg_conn)
    assert row["diagnosis"]["conflict_documents"] == [doc["document_id"]]
    assert row["diagnosis_group"] == "conflict_real"


def test_a_diagnosis_fault_never_retracts_the_refusal(pg_conn, monkeypatch):
    ForbiddenLLM().install(monkeypatch)
    _scope(pg_conn, TENANT)

    def broken(_diagnosis):
        raise RuntimeError("rules unreadable")

    monkeypatch.setattr(groups, "classify", broken)
    before = _count(diag.UNDIAGNOSED)
    events = _turn(pg_conn, "chính sách nghỉ phép năm", conversation_id=_conversation(pg_conn))
    assert any(e["event"] == "done" for e in events)
    row = _row(pg_conn)
    assert row["reason"] and row["diagnosis"] is None and row["diagnosis_group"] is None
    assert _count(diag.UNDIAGNOSED) == before + 1


def test_no_row_means_no_diagnosis_write(monkeypatch):
    assert diag.record(_Turn(), None, reason="x", tier="T2", verdict="abstained") is None
    assert kbstore.log_unanswered  # the door stays the one writer


# ── API ──────────────────────────────────────────────────────────────────────

API_TENANT, ADMIN, READER, OTHER_ADMIN = "fptshop", "finance.lead", "finance.approver", \
    "builder.longchau"


@pytest.fixture()
def client():
    from services.api.app import app

    return TestClient(app, raise_server_exceptions=False)


def _hdr(user: str) -> dict:
    from services.api.auth import make_dev_token

    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def _seed(group: str | None, *, created_at: str = "now()", tenant: str = API_TENANT) -> int:
    from psycopg.types.json import Json

    from services.api._kb_db import kb_connection

    payload = Json(_d()) if group else None
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_unanswered (tenant_id, question_redacted, reason, "
                "stopped_at_tier, diagnosis, diagnosis_group, diagnosis_version, created_at) "
                f"VALUES (%s, 'câu hỏi', 'composer_no_answer', 'T2', %s, %s, %s, {created_at}) "
                "RETURNING id", (tenant, payload, group, "1/test" if group else None))
            row_id = int(cur.fetchone()["id"])
        conn.commit()
    return row_id


def test_group_counts_per_day_and_vocabulary(client):
    _seed("content_gap")
    _seed("content_gap")
    _seed("vague")
    _seed(None)  # a row from before the diagnosis existed: reported, not folded
    _seed("vague", created_at="now() - interval '40 days'")  # outside the window
    res = client.get("/kb/unanswered/groups?days=14", headers=_hdr(ADMIN))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["totals"] == {"content_gap": 2, "vague": 1, "undiagnosed": 1}
    assert {c["group"] for c in body["counts"]} == {"content_gap", "vague", None}
    assert {g["code"] for g in body["groups"]} >= REQUIRED_GROUPS
    assert body["version"] == groups.version() and body["days"] == 14
    assert client.get("/kb/unanswered/groups?days=0", headers=_hdr(ADMIN)).status_code == 422


def test_row_diagnosis_and_group_filter(client):
    gap, vague = _seed("content_gap"), _seed("vague")
    res = client.get(f"/kb/unanswered/{gap}/diagnosis", headers=_hdr(ADMIN))
    assert res.status_code == 200, res.text
    assert res.json()["diagnosis_group"] == "content_gap"
    assert res.json()["diagnosis"]["row"]["reason"] == "composer_no_answer"
    page = client.get("/kb/unanswered?group=vague", headers=_hdr(ADMIN)).json()
    assert [r["id"] for r in page["unanswered"]] == [vague]
    assert page["unanswered"][0]["diagnosis_group"] == "vague"
    assert client.get("/kb/unanswered?group=bogus", headers=_hdr(ADMIN)).status_code == 422


def test_group_routes_are_kb_admin_only_and_tenant_scoped(client):
    row_id = _seed("vague")
    for path in ("/kb/unanswered/groups", f"/kb/unanswered/{row_id}/diagnosis"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=_hdr(READER)).status_code == 403
    other = client.get(f"/kb/unanswered/{row_id}/diagnosis", headers=_hdr(OTHER_ADMIN))
    assert other.status_code == 404
    assert client.get("/kb/unanswered/groups",
                      headers=_hdr(OTHER_ADMIN)).json()["totals"] == {}


# ── TD-2290: tenant-vocabulary faults are counted ────────────────────────────


def test_tenant_vocabulary_faults_are_counted_by_stage(monkeypatch):
    from services.runtime import sot_cache
    from services.runtime.ai.metrics import KB_TENANT_VOCABULARY_ERRORS as errors
    from services.runtime.knowledge import tenant_vocabulary as vocab

    class _Conn:
        def transaction(self):
            from contextlib import nullcontext
            return nullcontext()

    def boom(*_a, **_k):
        raise RuntimeError("down")

    def value(stage: str) -> float:
        return errors.labels(stage=stage)._value.get()

    index, invalidate = value("index"), value("invalidate")
    monkeypatch.setattr(vocab, "index_document", boom)
    vocab.index_document_safely(_Conn(), TENANT, 1)  # fail-closed: never raises
    monkeypatch.setattr(sot_cache, "invalidate", boom)
    vocab.invalidate_vocabulary(TENANT)
    assert value("index") == index + 1 and value("invalidate") == invalidate + 1
