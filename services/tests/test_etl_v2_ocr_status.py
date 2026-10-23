"""kb-faq-admin-restore T-4 / R-8 — "Chờ duyệt OCR" survives the v2 → v3 ETL.

Same fixture shape as ``test_etl_v2_kb_port.py`` (private writable v2-shaped source
seeded with the synthetic sample; destination = the migrated v3 ``pg_store`` clone).
Each test is red when its mechanism is removed:

* the plan carries ``ocr_review`` 1:1 (red if the old map comes back);
* :mod:`value_map_check` refuses a translation into a state v3 lacks, at plan build;
* the reconcile reports a per-status mismatch (red without ``status_distribution``);
* :mod:`repair_ocr_status` is keyed on the v2 source state and idempotent.

Synthetic data only.
"""
from __future__ import annotations

import dataclasses
import importlib
import re
import uuid

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from services.runtime.etl_v2 import job, plan as plan_mod, plan_knowledge
from services.runtime.etl_v2.plan import PLAN, spec_by_entity
from services.runtime.etl_v2.reconcile import status_distribution
from services.runtime.etl_v2.repair_ocr_status import ACTOR, render, repair
from services.runtime.etl_v2.source_sample import SAMPLE
from services.runtime.etl_v2.source_schema import apply_minimal_ddl
from services.runtime.etl_v2.value_map_check import ValueMapError, check_value_maps

_DB_IN_DSN = re.compile(r"/[^/?]+(\?|$)")
OCR_V2_ID = 21      # v2 "Chờ duyệt OCR"
BUSY_V2_ID = 22     # v2 genuinely still processing (an OCR run in flight)


def _swap_db(dsn: str, database: str) -> str:
    return _DB_IN_DSN.sub("/" + database + r"\1", dsn)


def _ocr_doc(doc_id: int, status: str) -> dict:
    base = dict(SAMPLE["kb_document"][0])
    base.update(id=doc_id, status=status, provenance="ocr", doc_code=f"OCR-{doc_id}",
                hash=f"ocr{doc_id}", title=f"Văn bản ảnh {doc_id}", object_key=None,
                source_uri=f"s3://kb/ocr{doc_id}.pdf", doc_date=None, doc_date_kind=None, doc_date_span=None)
    return base


@pytest.fixture
def source(_pg_template):
    """Private writable v2-shaped source: the sample + two OCR documents."""
    admin, _template = _pg_template
    name = f"agentos_etl_ocrsrc_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{name}"')
    dsn = _swap_db(admin, name)
    data = {t: list(rows) for t, rows in SAMPLE.items()}
    data["kb_document"] = data["kb_document"] + [
        _ocr_doc(OCR_V2_ID, "ocr_review"), _ocr_doc(BUSY_V2_ID, "processing")]
    try:
        with psycopg.connect(dsn) as conn:
            apply_minimal_ddl(conn)
            # The declared v2 shape (a51e47ba) predates v2's own OCR port; v2 CI admits
            # ocr_review (RCA §3.1-A). Widen the private source to that real shape.
            conn.execute("ALTER TABLE kb_document DROP CONSTRAINT kb_document_status_check")
            conn.execute("ALTER TABLE kb_document ADD CONSTRAINT kb_document_status_check "
                         "CHECK (status IN ('processing', 'ready', 'failed', 'superseded', "
                         "'archived', 'ocr_review'))")
            for table, rows in data.items():
                for row in rows:
                    names = ", ".join(f'"{c}"' for c in row)
                    marks = ", ".join(["%s"] * len(row))
                    conn.execute(
                        f'INSERT INTO "{table}" ({names}) VALUES ({marks})',
                        [Jsonb(v) if isinstance(v, (dict, list)) else v for v in row.values()],
                    )
            conn.commit()
        yield dsn
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                      "WHERE datname = %s AND pid <> pg_backend_pid()", (name,))
            c.execute(f'DROP DATABASE IF EXISTS "{name}"')


@pytest.fixture
def env(monkeypatch, tmp_path, source, pg_store):
    monkeypatch.setenv("AGENTOS_ETL_SOURCE_DB_URL", source)
    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    monkeypatch.setenv("AGENTOS_ETL_REPORT_DIR", str(tmp_path / "reports"))
    monkeypatch.delenv("AGENTOS_ETL_SOURCE_S3_ENDPOINT", raising=False)
    monkeypatch.delenv("AGENTOS_ETL_RUN_WINDOW_DAYS", raising=False)
    monkeypatch.setattr(
        "services.runtime.etl_v2.tenant_gate.keycloak_chain_exists", lambda tenant: True
    )
    return {"source": source, "dest": pg_store.dsn}


def _dst_doc(env, v2_id: int) -> tuple[int, str]:
    with psycopg.connect(env["dest"]) as conn:
        row = conn.execute(
            "SELECT d.id, d.status FROM kb_document d JOIN etl_id_map m "
            "ON m.entity = 'kb_document' AND m.dst_id = d.id::text "
            "WHERE m.src_id = %s", (str(v2_id),)).fetchone()
    assert row, f"v2 kb_document {v2_id} was not migrated"
    return int(row[0]), str(row[1])


def _set_dst_status(env, v3_id: int, status: str) -> None:
    with psycopg.connect(env["dest"]) as conn:
        conn.execute("UPDATE kb_document SET status = %s WHERE id = %s", (status, v3_id))
        conn.commit()


# ── R-8: the plan carries the state 1:1 ─────────────────────────────────────


def test_ocr_review_migrates_as_ocr_review(env):
    outcome = job.run()
    assert outcome.ok
    assert _dst_doc(env, OCR_V2_ID)[1] == "ocr_review"
    assert _dst_doc(env, BUSY_V2_ID)[1] == "processing"
    assert "status" not in spec_by_entity("kb_document").value_maps


# ── R-8: plan-build check ────────────────────────────────────────────────────


def test_value_map_into_missing_status_is_an_etl_error():
    check_value_maps(PLAN)  # the shipped plan is clean
    doc = spec_by_entity("kb_document")
    bad = dataclasses.replace(doc, value_maps={"status": {"ocr_review": "pending_ocr"}})
    with pytest.raises(ValueMapError, match="pending_ocr"):
        check_value_maps([bad])


def test_plan_build_refuses_bad_map(monkeypatch):
    """Wired at plan build: the module that assembles PLAN raises on import."""
    bad = tuple(
        dataclasses.replace(s, value_maps={**s.value_maps, "status": {"x": "nope"}})
        if s.entity == "kb_document" else s
        for s in plan_knowledge.KNOWLEDGE
    )
    monkeypatch.setattr(plan_knowledge, "KNOWLEDGE", bad)
    try:
        with pytest.raises(ValueMapError, match="nope"):
            importlib.reload(plan_mod)
    finally:
        monkeypatch.undo()
        importlib.reload(plan_mod)


# ── R-8: reconcile compares the status distribution ─────────────────────────


def test_reconcile_reports_status_distribution_mismatch(env):
    assert job.run().ok
    v3_id, _ = _dst_doc(env, OCR_V2_ID)
    _set_dst_status(env, v3_id, "processing")  # what the old map produced
    spec = spec_by_entity("kb_document")
    with psycopg.connect(env["source"]) as src, psycopg.connect(env["dest"]) as dst:
        problems = status_distribution(src, dst, spec)
    assert len(problems) == 1
    assert "'ocr_review': (1, 0)" in problems[0] and "'processing': (1, 2)" in problems[0]


def test_old_fold_map_fails_the_pass_loudly(env, monkeypatch):
    """The original bug end to end: a map that folds a LEGAL state into another
    passes the CHECK and the checksum, and is caught only by the distribution."""
    folded = tuple(
        dataclasses.replace(s, value_maps={"status": {"ocr_review": "processing"}})
        if s.entity == "kb_document" else s for s in PLAN)
    monkeypatch.setattr(job, "specs_for", lambda groups=None: folded)
    with pytest.raises(job.EtlFailure, match="kb_document"):
        job.run()


# ── OQ-2: the repair command ────────────────────────────────────────────────


def _repair(env, *, apply: bool):
    with psycopg.connect(env["source"]) as src, psycopg.connect(
        env["dest"], row_factory=dict_row
    ) as dst:
        src.read_only = True
        report = repair(src, dst, apply=apply)
        dst.commit() if apply else dst.rollback()
    return report


def test_repair_is_keyed_on_v2_state_and_idempotent(env):
    assert job.run().ok
    ocr_id, _ = _dst_doc(env, OCR_V2_ID)
    busy_id, _ = _dst_doc(env, BUSY_V2_ID)
    _set_dst_status(env, ocr_id, "processing")  # simulate the pre-R-8 pass

    dry = _repair(env, apply=False)
    assert [r.v3_id for r in dry.targets] == [ocr_id]
    assert [(r.v3_id, r.reason) for r in dry.skipped] == [(busy_id, "v2 status is 'processing'")]
    assert dry.changed == 0 and _dst_doc(env, OCR_V2_ID)[1] == "processing"
    assert "DRY-RUN" in render(dry) and str(ocr_id) in render(dry)

    first = _repair(env, apply=True)
    assert first.changed == 1
    assert _dst_doc(env, OCR_V2_ID)[1] == "ocr_review"
    assert _dst_doc(env, BUSY_V2_ID)[1] == "processing"  # v2 not ocr_review ⇒ untouched
    with psycopg.connect(env["dest"]) as conn:
        journal = conn.execute(
            "SELECT subject_kind, decision FROM kb_gate_log "
            "WHERE actor = %s AND document_id = %s", (ACTOR, ocr_id)).fetchall()
    assert journal == [("document", "restored")]

    second = _repair(env, apply=True)
    assert second.changed == 0 and second.targets == []


def test_repair_ignores_non_etl_documents(env):
    """A v3-native OCR document mid-pipeline (no etl_id_map row) is never touched."""
    assert job.run().ok
    with psycopg.connect(env["dest"]) as conn:
        coll = conn.execute("SELECT collection_id FROM kb_document LIMIT 1").fetchone()[0]
        conn.execute(
            "INSERT INTO kb_document (collection_id, source_uri, title, status, provenance, hash, "
            "version, doc_code) VALUES (%s, 's3://kb/n.pdf', 'native', 'processing', 'ocr', 'n1', 1, "
            "'NAT-1')",
            (coll,))
        conn.commit()
    report = _repair(env, apply=True)
    assert report.rows == [] or all(r.title != "native" for r in report.rows)
    assert report.changed == 0


def test_repair_cli_dry_run_then_apply(env, capsys):
    """The CLI (ETL config DSNs, db_pool connections): dry-run writes nothing."""
    from services.runtime.etl_v2 import repair_ocr_status

    assert job.run().ok
    ocr_id, _ = _dst_doc(env, OCR_V2_ID)
    _set_dst_status(env, ocr_id, "processing")
    assert repair_ocr_status.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "DRY-RUN" in out and "to repair: 1" in out
    assert _dst_doc(env, OCR_V2_ID)[1] == "processing"
    assert repair_ocr_status.main(["--apply"]) == 0
    assert "changed: 1" in capsys.readouterr().out
    assert _dst_doc(env, OCR_V2_ID)[1] == "ocr_review"
    assert repair_ocr_status.main(["--apply"]) == 0
    assert "to repair: 0" in capsys.readouterr().out
