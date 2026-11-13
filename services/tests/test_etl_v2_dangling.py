"""kb-v2-port S4 round 5 — references to rows gone from v2, dry/write parity, evidence on abort.

Real-data write pass failed at ``kb_applicability``: 15 rows name ``table:1…15``, v2
``kb_table`` rows that v2 hard-deleted and re-created as 16…27 (verified on v3: the map
holds src 16–27 only). The dry run had predicted a PASS. Pinned here, each red when its
mechanism is reverted:

(a) a non-nullable reference whose target no longer exists in v2 skips the row in the
    writer, the reconciliation and the verifier alike, and is counted — never a mismatch;
(b) a target that DOES exist in v2 but is unmapped still fails loud;
(c) a dry run gives a provisional id only to a v2 id the pass actually read, so it fails
    exactly where the write pass would;
(d) a failed write pass still writes its report (aborted entity + error), and the
    original exception type propagates with the report path.
"""
from __future__ import annotations

import dataclasses
import json
import pathlib

import pytest

from services.runtime.etl_v2 import job
from services.runtime.etl_v2.errors import EtlError
from services.runtime.etl_v2.idmap import IdMaps
from services.runtime.etl_v2.plan import PLAN
from services.runtime.etl_v2.ref_resolve import DANGLING, UNRESOLVED
from services.runtime.etl_v2.source_sample import SAMPLE
from services.runtime.etl_v2.translate import MissingParentError
from services.runtime.etl_v2.spec import translate_object_key
from services.tests.test_etl_v2_kb_port import (  # noqa: F401 — pytest fixtures
    _dst,
    _recon,
    _src,
    _Store,
    _verify,
    env,
    source,
)


def _entity(body, entity):
    return next(e for e in body["entities"] if e["entity"] == entity)


def _applicability(env, *subjects: tuple[str, int]) -> None:
    """A v2 scope and one applicability row per ``(subject_kind, subject_id)``."""
    with _src(env) as conn:
        conn.execute("INSERT INTO kb_scope (id, tenant_id, business_unit, label, aliases, "
                     "source_department_codes, status, created_at, updated_at) VALUES "
                     "(7, 'frt', 'hr', 'Nhân sự', '{}', '{}', 'active', now(), now())")
        for kind, ident in subjects:
            conn.execute("INSERT INTO kb_applicability (subject_kind, subject_id, scope_id, "
                         "tenant_id) VALUES (%s, %s, 7, 'frt')", (kind, ident))
        conn.commit()


# ── (a) parent gone from v2 ──────────────────────────────────────────────────


def test_a_reference_to_a_row_gone_from_v2_is_skipped_and_counted_everywhere(env, monkeypatch,
                                                                          capsys):
    _applicability(env, ("document", 11), ("table", 999))  # table 999: never in v2
    dry_outcome = job.run(dry_run=True)
    dry = dry_outcome.body
    assert _entity(dry, "kb_applicability")["dangling_in_source_skipped"] == {"subject_id": 1}
    # Visible where the approver reads (T-22 pass 3), not only in the JSON.
    md = open(dry_outcome.markdown_path, encoding="utf-8").read()
    assert "parent gone from v2" in md and "{'subject_id': 1}" in md
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    assert _entity(body, "kb_applicability")["dangling_in_source_skipped"] == {"subject_id": 1}
    recon = _recon(body, "kb_applicability")
    assert recon["ok"] and recon["dangling_in_source"] == 1 and recon["destination_rows"] == 1
    with _dst(env) as conn:
        assert conn.execute("SELECT count(*) FROM kb_applicability WHERE subject_kind = "
                            "'table'").fetchone()[0] == 0
    key = next(r["object_key"] for r in SAMPLE["kb_document"])
    code, out = _verify(env, monkeypatch, capsys, source_client=_Store({key: b"x"}),
                        dest_client=_Store({translate_object_key(key, 1): b"x"}))
    assert code == 0, out


# ── (b) parent exists in v2 but was not migrated ─────────────────────────────


def _resolve_applicability(env, subject_id: int):
    """Resolve ONE applicability row in write mode against an empty kb_table map."""
    from services.runtime.etl_v2 import schema as sch
    from services.runtime.etl_v2.idmap import resolve_rows
    from services.runtime.etl_v2.plan import spec_by_entity

    spec = dataclasses.replace(spec_by_entity("kb_applicability"), id_refs={})
    with _src(env) as src, _dst(env) as dst:
        src.read_only = True
        maps = IdMaps(dst, mode="write", specs=PLAN, src_conn=src)
        row = {"subject_kind": "table", "subject_id": subject_id, "scope_id": 1,
               "tenant_id": "frt"}
        stats = resolve_rows(spec, [row], maps, dst_cols=sch.table_columns(dst, spec.dst_table),
                             references=sch.foreign_keys(dst, spec.dst_table))
        dst.rollback()
    return row, stats


def test_a_reference_to_a_live_but_unmigrated_row_still_fails_loud(env):
    with pytest.raises(MissingParentError, match="table:61"):  # kb_table 61 exists in v2
        _resolve_applicability(env, 61)
    row, stats = _resolve_applicability(env, 999)                # 999 never existed in v2
    assert row[DANGLING] is True and stats.dangling == {"subject_id": 1}


# ── (c) dry run: provisional only for what the pass read ─────────────────────


def test_dry_ids_are_provisional_only_for_rows_the_pass_read(env):
    with _dst(env) as conn:
        maps = IdMaps(conn, mode="dry", specs=PLAN, pass_entities={s.entity for s in PLAN})
        assert maps.ref("kb_table", 61, own_entity="kb_applicability") is UNRESOLVED
        maps._read["kb_table"] = {"61"}
        assert maps.ref("kb_table", 61, own_entity="kb_applicability") == -61


# ── (d) a failed write pass leaves its evidence ──────────────────────────────


def test_a_failed_write_pass_still_writes_its_report(env, monkeypatch, tmp_path):
    real = job._migrate_one

    def failing(src_conn, dst_conn, spec, **kw):
        if spec.entity == "kb_table":
            raise EtlError("kb_table: synthetic stop (ids only)")
        return real(src_conn, dst_conn, spec, **kw)

    monkeypatch.setattr(job, "_migrate_one", failing)
    with pytest.raises(EtlError, match="synthetic stop") as exc:
        job.run(report_dir=str(tmp_path))
    note = next(n for n in exc.value.__notes__ if n.startswith("Report: "))
    md = pathlib.Path(note.removeprefix("Report: "))
    assert md.exists() and "ABORTED at `kb_table`" in md.read_text(encoding="utf-8")
    body = json.loads(md.with_suffix(".json").read_text(encoding="utf-8"))
    assert body["aborted"] == {"entity": "kb_table", "error": "EtlError",
                               "detail": "kb_table: synthetic stop (ids only)"}
    assert not body["verdict"]["ok"] and "kb_table" in body["verdict"]["failed_entities"]
    assert _entity(body, "kb_document")["read"] == 1  # what moved before the stop

