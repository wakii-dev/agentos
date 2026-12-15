"""Spec platform-feedback R-16 / T-14 — retention of feedback attachments (GitLab #1819).

* an ``active`` attachment older than 90 days ⇒ object deleted + row ``expired``;
* a report ``closed`` for more than 30 days (latest ``status_changed → closed``) ⇒ its
  attachments expire whatever their age; closed 29 days ⇒ kept; reopened ⇒ (b) no longer
  holds; closed, reopened, closed again recently ⇒ the LATEST close counts;
* a key outside the row's tenant/report scope ⇒ nothing deleted, row kept, counted;
  an S3 error ⇒ row kept, counted (retried next day);
* audit ``feedback.attachment_expired`` in the row's tenant + metric
  ``agentos_feedback_attachments_expired_total``; two runs ⇒ one expiry (idempotent),
  the daily job (``job:workflow-ocr-expiry`` via ``expire_all``) claims the day once;
* keyset batches: skipped rows never starve the rest;
* ``GET /feedback/{id}`` counts expired files (``expired_attachments``), lists active only;
* the two bounds are config (``AGENTOS_FEEDBACK_*_RETENTION_DAYS``).

PG tests use ``pg_store`` (real schema); pure tests use a fake store / S3.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError

from services.runtime.feedback import retention
from services.runtime.feedback import store as fb_store

NOW = datetime(2026, 11, 3, 3, 0, tzinfo=timezone.utc)
TENANT = "fptshop"
OTHER = "long_chau"
BUCKET = "b"
TRIAGE = fb_store.Viewer(sub="ai.team", tenant_id=None, is_triage=True)


class FakeS3:
    """Records deletes; ``fail`` = keys whose delete raises a ``ClientError``."""

    def __init__(self, fail: set[str] | None = None) -> None:
        self.deleted: list[str] = []
        self.fail = fail or set()

    def delete_object(self, *, Bucket, Key):  # noqa: N803 — boto3 names
        if Key in self.fail:
            raise ClientError({"Error": {"Code": "InternalError"}}, "DeleteObject")
        self.deleted.append(Key)
        return {}

    def list_objects_v2(self, **_kw):  # the OCR/artifact sweeps of expire_all
        return {"Contents": [], "CommonPrefixes": [], "IsTruncated": False}


# ── PG helpers ───────────────────────────────────────────────────────────────

def _report(store, *, tenant: str = TENANT, status: str = "received") -> str:
    feedback_id = f"fb_{uuid4().hex[:16]}"
    with store._conn() as c:
        seq = store._fetchone(c, "SELECT nextval('platform_feedback_code_seq') AS n")
        store._exec(
            c, "INSERT INTO platform_feedback (feedback_id, code, tenant_id, reporter_sub, "
               "category, severity, status, description, context, created_at, updated_at) "
               "VALUES (%s,%s,%s,'alice','bug','minor',%s,'d','{}',%s,%s)",
            (feedback_id, f"FB-{int(dict(seq)['n']):04d}", tenant, status, NOW, NOW))
    return feedback_id


def _moved(store, feedback_id: str, to_status: str, days_ago: float,
           tenant: str = TENANT) -> None:
    """A ``status_changed`` event ``days_ago`` + the report's current status."""
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO platform_feedback_events (event_id, feedback_id, tenant_id, "
               "actor_sub, actor_kind, kind, to_status, created_at) "
               "VALUES (%s,%s,%s,'t','team','status_changed',%s,%s)",
            (f"fbe_{uuid4().hex[:16]}", feedback_id, tenant, to_status,
             NOW - timedelta(days=days_ago)))
        store._exec(c, "UPDATE platform_feedback SET status = %s WHERE feedback_id = %s",
                    (to_status, feedback_id))


def _attachment(store, feedback_id: str, days_ago: float, *, tenant: str = TENANT,
                key: str | None = None) -> tuple[str, str]:
    attachment_id = f"fba_{uuid4().hex[:16]}"
    key = key or f"tenants/{tenant}/feedback/{feedback_id}/{attachment_id}-s.png"
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO platform_feedback_attachments (attachment_id, feedback_id, "
               "tenant_id, kind, object_key, file_name, content_type, size_bytes, sha256, "
               "created_at) VALUES (%s,%s,%s,'screenshot',%s,'s.png','image/png',1,'ab',%s)",
            (attachment_id, feedback_id, tenant, key, NOW - timedelta(days=days_ago)))
    return attachment_id, key


def _status(store, attachment_id: str) -> str:
    with store._conn() as c:
        row = store._fetchone(c, "SELECT status FROM platform_feedback_attachments "
                                 "WHERE attachment_id = %s", (attachment_id,))
    return dict(row)["status"]


def _audits(store) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT tenant_id, actor, payload_json FROM audit_events "
                                  "WHERE event_type = %s ORDER BY created_at",
                               (retention.AUDIT_EVENT,))
    out = []
    for r in rows:
        r = dict(r)
        p = r["payload_json"]
        out.append({**r, "payload_json": json.loads(p) if isinstance(p, str) else p})
    return out


def _run(store, s3):
    return retention.expire_attachments(store, now=NOW, client=s3, bucket=BUCKET)


# ── PG: the rules ────────────────────────────────────────────────────────────

def test_an_attachment_older_than_90_days_expires_and_its_object_is_deleted(pg_store):
    fid = _report(pg_store)
    old, old_key = _attachment(pg_store, fid, 91)
    young, _ = _attachment(pg_store, fid, 10)
    s3 = FakeS3()
    result = _run(pg_store, s3)
    assert s3.deleted == [old_key]
    assert (_status(pg_store, old), _status(pg_store, young)) == ("expired", "active")
    assert result["expired"] == {"age": 1} and result["skipped"] == {}
    [audit] = _audits(pg_store)
    payload = audit["payload_json"]
    assert audit["tenant_id"] == TENANT and audit["actor"] == "system"
    assert payload == {"feedback_id": fid, "attachment_id": old, "reason": "age"}
    assert old_key not in str(payload)  # ids only — never the key / file name


def test_a_report_closed_more_than_30_days_ago_loses_its_attachments(pg_store):
    fid = _report(pg_store)
    att, key = _attachment(pg_store, fid, 40)
    _moved(pg_store, fid, "closed", 31)
    s3 = FakeS3()
    assert _run(pg_store, s3)["expired"] == {"closed": 1}
    assert s3.deleted == [key] and _status(pg_store, att) == "expired"


def test_closed_29_days_is_kept(pg_store):
    fid = _report(pg_store)
    att, _ = _attachment(pg_store, fid, 35)
    _moved(pg_store, fid, "closed", 29)
    s3 = FakeS3()
    assert _run(pg_store, s3)["expired"] == {}
    assert s3.deleted == [] and _status(pg_store, att) == "active"


def test_a_reopened_report_is_not_closed(pg_store):
    fid = _report(pg_store)
    att, _ = _attachment(pg_store, fid, 50)
    _moved(pg_store, fid, "closed", 45)
    _moved(pg_store, fid, "triaging", 40)
    assert _run(pg_store, FakeS3())["expired"] == {}
    assert _status(pg_store, att) == "active"


def test_the_latest_close_counts(pg_store):
    fid = _report(pg_store)
    att, _ = _attachment(pg_store, fid, 60)
    _moved(pg_store, fid, "closed", 50)
    _moved(pg_store, fid, "triaging", 45)
    _moved(pg_store, fid, "closed", 5)
    assert _run(pg_store, FakeS3())["expired"] == {}
    assert _status(pg_store, att) == "active"


def test_an_out_of_scope_key_is_skipped_and_counted(pg_store):
    from prometheus_client import REGISTRY

    fid = _report(pg_store)
    att, _ = _attachment(pg_store, fid, 100, key=f"tenants/{OTHER}/feedback/{fid}/x.png")
    labels = {"reason": "out_of_scope"}
    before = REGISTRY.get_sample_value(retention.SKIPPED_METRIC, labels) or 0
    s3 = FakeS3()
    result = _run(pg_store, s3)
    assert s3.deleted == [] and _status(pg_store, att) == "active"
    assert result["skipped"] == {"out_of_scope": 1} and _audits(pg_store) == []
    assert REGISTRY.get_sample_value(retention.SKIPPED_METRIC, labels) == before + 1


def test_a_failed_delete_keeps_the_row_for_the_next_day(pg_store):
    fid = _report(pg_store)
    att, key = _attachment(pg_store, fid, 100)
    assert _run(pg_store, FakeS3(fail={key}))["skipped"] == {"delete_failed": 1}
    assert _status(pg_store, att) == "active"
    assert _run(pg_store, FakeS3())["expired"] == {"age": 1}


def test_the_audit_is_in_the_rows_tenant_and_the_metric_moves(pg_store):
    from prometheus_client import REGISTRY

    fid = _report(pg_store, tenant=OTHER)
    _attachment(pg_store, fid, 100, tenant=OTHER)
    labels = {"reason": "age"}
    before = REGISTRY.get_sample_value(retention.EXPIRED_METRIC, labels) or 0
    _run(pg_store, FakeS3())
    assert [a["tenant_id"] for a in _audits(pg_store)] == [OTHER]
    assert REGISTRY.get_sample_value(retention.EXPIRED_METRIC, labels) == before + 1


def test_two_runs_expire_once(pg_store):
    fid = _report(pg_store)
    _attachment(pg_store, fid, 100)
    first, s3 = _run(pg_store, FakeS3()), FakeS3()
    again = _run(pg_store, s3)
    assert first["expired"] == {"age": 1} and again["expired"] == {}
    assert s3.deleted == [] and len(_audits(pg_store)) == 1


def test_skipped_rows_do_not_starve_the_batch(pg_store, monkeypatch):
    monkeypatch.setattr(retention, "BATCH", 2)
    fid = _report(pg_store)
    for days in (200, 199, 198):  # the first page is all out of scope
        _attachment(pg_store, fid, days, key=f"tenants/{OTHER}/feedback/{fid}/{days}.png")
    good = [_attachment(pg_store, fid, d)[0] for d in (150, 120)]
    result = _run(pg_store, FakeS3())
    assert result["skipped"] == {"out_of_scope": 3} and result["expired"] == {"age": 2}
    assert [_status(pg_store, a) for a in good] == ["expired", "expired"]


def test_max_rows_bounds_one_run(pg_store, monkeypatch):
    monkeypatch.setattr(retention, "BATCH", 2)
    fid = _report(pg_store)
    for days in (150, 140, 130):
        _attachment(pg_store, fid, days)
    first = retention.expire_attachments(pg_store, now=NOW, client=FakeS3(), bucket=BUCKET,
                                         max_rows=2)
    assert first["expired"] == {"age": 2} and first["more"] is True
    assert _run(pg_store, FakeS3())["expired"] == {"age": 1}


def test_the_detail_counts_expired_files_and_lists_active_ones(pg_store):
    fid = _report(pg_store)
    _attachment(pg_store, fid, 100)
    keep, _ = _attachment(pg_store, fid, 1)
    _run(pg_store, FakeS3())
    body = fb_store.detail(pg_store, fid, TRIAGE)
    assert body["expired_attachments"] == 1
    assert [a["attachment_id"] for a in body["attachments"]] == [keep]


def test_the_daily_job_runs_the_feedback_sweep_once_a_day(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres
    from services.runtime.triggers import daily_jobs

    with pg_store._conn() as conn:
        apply_postgres(conn)
    fid = _report(pg_store)
    att, key = _attachment(pg_store, fid, 400 + (NOW - datetime.now(timezone.utc))
                           / timedelta(days=1))  # 400 days before the REAL clock (job's now)
    s3 = FakeS3()
    first = daily_jobs.run_ocr_expiry_for_day(pg_store, "2026-11-03", client=s3)
    assert first["feedback"]["expired"] == {"age": 1} and s3.deleted == [key]
    again = daily_jobs.run_ocr_expiry_for_day(pg_store, "2026-11-03", client=s3)
    assert again["skipped"] == "already_ran" and s3.deleted == [key]
    assert _status(pg_store, att) == "expired"


# ── pure: order of operations, config ────────────────────────────────────────

class _Cursor:
    def __init__(self, rowcount: int) -> None:
        self.rowcount = rowcount


class _FakeStore:
    """Just enough of ``PgStore`` for :func:`retention.expire_attachments`."""

    def __init__(self, rows: list[dict], log: list, rowcount: int = 1) -> None:
        self.rows, self.log, self.rowcount = rows, log, rowcount
        self.audits: list[dict] = []

    def _conn(self):
        from contextlib import nullcontext
        return nullcontext(None)

    def _fetchall(self, _c, _sql, params):
        after_at, after_id, limit = params[1], params[2], params[5]
        page = sorted((r for r in self.rows
                       if (r["created_at"], r["attachment_id"]) > (after_at, after_id)),
                      key=lambda r: (r["created_at"], r["attachment_id"]))  # = ORDER BY
        return page[:limit]

    def _exec(self, _c, sql, params):
        self.log.append(("update", params[0]))
        self.rows = [r for r in self.rows if r["attachment_id"] != params[0]]
        return _Cursor(self.rowcount)

    def audit(self, **kw):
        self.audits.append(kw)


class _LoggingS3(FakeS3):
    def __init__(self, log: list) -> None:
        super().__init__()
        self.log = log

    def delete_object(self, *, Bucket, Key):  # noqa: N803
        self.log.append(("delete", Key))
        return super().delete_object(Bucket=Bucket, Key=Key)


def _row(i: int, *, tenant: str = TENANT, key: str | None = None) -> dict:
    fid, aid = f"fb_{i:016x}", f"fba_{i:016x}"
    return {"attachment_id": aid, "feedback_id": fid, "tenant_id": tenant,
            "object_key": f"tenants/{tenant}/feedback/{fid}/{aid}-a.png" if key is None
            else key,
            "created_at": NOW - timedelta(days=100 + i), "reason": "age"}


def test_the_object_is_deleted_before_the_row_is_marked():
    log: list = []
    store = _FakeStore([_row(1)], log)
    result = retention.expire_attachments(store, now=NOW, client=_LoggingS3(log),
                                          bucket=BUCKET, attachment_days=90, closed_days=30)
    assert [op for op, _ in log] == ["delete", "update"]
    assert result["expired"] == {"age": 1}
    assert store.audits[0]["event_type"] == "feedback.attachment_expired"
    assert store.audits[0]["tenant_id"] == TENANT


def test_a_row_changed_under_the_sweep_is_not_audited():
    store = _FakeStore([_row(1)], [], rowcount=0)
    result = retention.expire_attachments(store, now=NOW, client=FakeS3(), bucket=BUCKET,
                                          attachment_days=90, closed_days=30)
    assert result["expired"] == {} and store.audits == []


@pytest.mark.parametrize("key", ["tenants/long_chau/feedback/fb_x/a.png", "../etc/passwd",
                                 "tenants/fptshop/feedback/fb_other/a.png", ""])
def test_a_key_outside_the_rows_scope_is_never_deleted(key):
    s3 = FakeS3()
    store = _FakeStore([_row(1, key=key)], [])
    result = retention.expire_attachments(store, now=NOW, client=s3, bucket=BUCKET,
                                          attachment_days=90, closed_days=30)
    assert s3.deleted == [] and result["skipped"] == {"out_of_scope": 1}


def test_the_bounds_come_from_config(monkeypatch):
    from services.api import config_run_limits as cfg

    assert (cfg.get_feedback_attachment_retention_days(),
            cfg.get_feedback_closed_retention_days()) == (90, 30)
    monkeypatch.setenv("AGENTOS_FEEDBACK_ATTACHMENT_RETENTION_DAYS", "45")
    monkeypatch.setenv("AGENTOS_FEEDBACK_CLOSED_RETENTION_DAYS", "junk")
    assert (cfg.get_feedback_attachment_retention_days(),
            cfg.get_feedback_closed_retention_days()) == (45, 30)
    monkeypatch.setenv("AGENTOS_FEEDBACK_CLOSED_RETENTION_DAYS", "0")
    assert cfg.get_feedback_closed_retention_days() == 1  # clamped, never "keep 0 days"


def test_the_sweep_uses_the_configured_bounds(monkeypatch):
    monkeypatch.setenv("AGENTOS_FEEDBACK_ATTACHMENT_RETENTION_DAYS", "7")
    seen: dict = {}

    def fake_candidates(_store, *, age_cutoff, closed_cutoff, after, limit):
        seen.update(age=age_cutoff, closed=closed_cutoff)
        return []

    monkeypatch.setattr(retention, "candidates", fake_candidates)
    retention.expire_attachments(object(), now=NOW, client=FakeS3(), bucket=BUCKET)
    assert seen == {"age": NOW - timedelta(days=7), "closed": NOW - timedelta(days=30)}


# ── review 1b #6: ``more`` only when rows really remain ─────────────────────

@pytest.mark.parametrize(("due", "more"), [(2, False), (3, True), (1, False)])
def test_more_is_true_only_when_rows_remain(monkeypatch, due, more):
    monkeypatch.setattr(retention, "BATCH", 2)
    store = _FakeStore([_row(i) for i in range(due)], [])
    result = retention.expire_attachments(store, now=NOW, client=FakeS3(), bucket=BUCKET,
                                          attachment_days=90, closed_days=30, max_rows=2)
    assert result["more"] is more
    assert sum(result["expired"].values()) == min(due, 2)


def test_an_exact_multiple_of_the_batch_is_fully_drained(monkeypatch):
    monkeypatch.setattr(retention, "BATCH", 2)
    store = _FakeStore([_row(i) for i in range(4)], [])
    result = retention.expire_attachments(store, now=NOW, client=FakeS3(), bucket=BUCKET,
                                          attachment_days=90, closed_days=30)
    assert result["expired"] == {"age": 4} and result["more"] is False


# ── review 1b #3: orphan objects (no row) under tenants/<t>/feedback/ ───────

class _ListingS3(FakeS3):
    """A bucket double: ``objects`` = key → LastModified; lists like S3 (prefix,
    ``/`` delimiter ⇒ CommonPrefixes)."""

    def __init__(self, objects: dict[str, datetime], fail: set[str] | None = None) -> None:
        super().__init__(fail)
        self.objects = dict(objects)

    def list_objects_v2(self, *, Bucket, Prefix, Delimiter=None, **_kw):  # noqa: N803
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        if Delimiter:
            subs = sorted({Prefix + k[len(Prefix):].split(Delimiter, 1)[0] + Delimiter
                           for k in keys if Delimiter in k[len(Prefix):]})
            return {"CommonPrefixes": [{"Prefix": p} for p in subs], "IsTruncated": False}
        return {"Contents": [{"Key": k, "LastModified": self.objects[k]} for k in keys],
                "IsTruncated": False}

    def delete_object(self, *, Bucket, Key):  # noqa: N803
        super().delete_object(Bucket=Bucket, Key=Key)
        self.objects.pop(Key, None)


class _KeysStore:
    def __init__(self, known: set[str]) -> None:
        self.known = known

    def _conn(self):
        from contextlib import nullcontext
        return nullcontext(None)

    def _fetchall(self, _c, _sql, params):
        return [{"object_key": k} for k in params[0] if k in self.known]


def _fkey(tenant: str, n: int) -> str:
    return f"tenants/{tenant}/feedback/fb_{n:016x}/fba_{n:016x}-s.png"


def test_an_old_object_without_a_row_is_deleted_and_counted():
    from prometheus_client import REGISTRY

    old, young, known = _fkey(TENANT, 1), _fkey(TENANT, 2), _fkey(OTHER, 3)
    other_area = f"tenants/{TENANT}/uploads/u1/a.csv"
    s3 = _ListingS3({old: NOW - timedelta(days=91), young: NOW - timedelta(days=2),
                     known: NOW - timedelta(days=200), other_area: NOW - timedelta(days=900)})
    metric = retention.ORPHAN_METRIC
    before = REGISTRY.get_sample_value(metric) or 0
    out = retention.expire_orphans(_KeysStore({known}), now=NOW, client=s3, bucket=BUCKET)
    assert s3.deleted == [old] and out == {"deleted": 1, "failed": 0, "more": False}
    assert REGISTRY.get_sample_value(metric) == before + 1


def test_the_orphan_sweep_is_bounded_per_run():
    s3 = _ListingS3({_fkey(TENANT, i): NOW - timedelta(days=91) for i in range(5)})
    out = retention.expire_orphans(_KeysStore(set()), now=NOW, client=s3, bucket=BUCKET,
                                   max_deletes=3)
    assert len(s3.deleted) == 3 and out["more"] is True


def test_a_failed_orphan_delete_is_counted_and_the_rest_go_on():
    a, b = _fkey(TENANT, 1), _fkey(TENANT, 2)
    s3 = _ListingS3({a: NOW - timedelta(days=91), b: NOW - timedelta(days=91)}, fail={a})
    out = retention.expire_orphans(_KeysStore(set()), now=NOW, client=s3, bucket=BUCKET)
    assert s3.deleted == [b] and out["failed"] == 1 and out["deleted"] == 1


def test_an_orphan_younger_than_the_retention_bound_is_kept():
    """Review 1b pass 2 #1: "no row found" is never proof enough on its own — a 2-day-old
    object without a visible row (shared bucket, RLS later) must survive; only the R-16
    age bound may delete it."""
    young = _fkey(TENANT, 7)
    s3 = _ListingS3({young: NOW - timedelta(days=2)})
    out = retention.expire_orphans(_KeysStore(set()), now=NOW, client=s3, bucket=BUCKET,
                                   attachment_days=90)
    assert s3.deleted == [] and out["deleted"] == 0


def test_the_row_sweep_no_longer_runs_the_orphan_sweep():
    """Review 1b pass 2 #2: orphans are their own sweep in ``expire_all``."""
    orphan = _fkey(TENANT, 9)
    s3 = _ListingS3({orphan: NOW - timedelta(days=200)})
    store = _FakeStore([], [])
    store._fetchall = lambda c, sql, params: []
    result = retention.expire_attachments(store, now=NOW, client=s3, bucket=BUCKET,
                                          attachment_days=90, closed_days=30)
    assert "orphans" not in result and s3.deleted == []


# ── review 1b #1: the three daily sweeps are independent ────────────────────

def _sweeps(monkeypatch, fail: set[str]) -> list[str]:
    from services.runtime import artifact_retention as ar
    from services.runtime import workflow_ocr

    ran: list[str] = []

    def make(name, out):
        def sweep(_store, **_kw):
            ran.append(name)
            if name in fail:
                raise RuntimeError(f"{name} boom")
            return out
        return sweep

    monkeypatch.setattr(workflow_ocr, "expire_page_images", make("ocr", {"deleted": {}}))
    monkeypatch.setattr(ar, "expire_artifacts", make("artifacts", {"orphans": 0}))
    monkeypatch.setattr(retention, "expire_attachments", make("feedback", {"expired": {}}))
    monkeypatch.setattr(retention, "expire_orphans", make("feedback_orphans", {"deleted": 0}))
    from services.runtime.work_intake import retention as wi_retention
    monkeypatch.setattr(wi_retention, "expire_attachments", make("work_intake", {"expired": {}}))
    monkeypatch.setattr(wi_retention, "expire_orphans", make("work_intake_orphans",
                                                             {"deleted": 0}))
    monkeypatch.setattr(wi_retention, "withdraw_idle_drafts", make("work_intake_drafts",
                                                                   {"withdrawn": {}}))
    return ran


_ALL = ["ocr", "artifacts", "feedback", "feedback_orphans", "work_intake",
        "work_intake_orphans", "work_intake_drafts"]


@pytest.mark.parametrize("failing", _ALL)
def test_one_failing_sweep_never_skips_the_others(monkeypatch, failing):
    from services.runtime import artifact_retention as ar

    ran = _sweeps(monkeypatch, {failing})
    with pytest.raises(ar.RetentionSweepError, match=failing) as err:
        ar.expire_all(object(), now=NOW, client=FakeS3(), bucket=BUCKET)
    assert ran == _ALL
    sweeps = err.value.result["sweeps"]
    assert sweeps[failing].startswith("error: RuntimeError")
    assert {k for k, v in sweeps.items() if v == "ok"} == set(_ALL) - {failing}


def test_all_sweeps_ok_returns_the_combined_result(monkeypatch):
    from services.runtime import artifact_retention as ar

    _sweeps(monkeypatch, set())
    result = ar.expire_all(object(), now=NOW, client=FakeS3(), bucket=BUCKET)
    assert result == {"deleted": {}, "artifacts": {"orphans": 0},
                      "feedback": {"expired": {}}, "feedback_orphans": {"deleted": 0},
                      "work_intake": {"expired": {}}, "work_intake_orphans": {"deleted": 0},
                      "work_intake_drafts": {"withdrawn": {}},
                      "sweeps": {name: "ok" for name in _ALL}}


class _JobStore:
    """``claim_day`` + the ``job_days.result`` UPDATE, recorded."""

    def __init__(self) -> None:
        self.results: list[dict] = []

    def _conn(self):
        from contextlib import nullcontext
        return nullcontext(None)

    def _fetchone(self, _c, _sql, _params):
        return {"job_name": "x"}

    def _json(self, value):
        return value

    def _exec(self, _c, _sql, params):
        self.results.append(params[0])


def test_the_daily_job_records_each_sweep_then_re_raises(monkeypatch):
    from services.runtime import artifact_retention as ar
    from services.runtime.triggers import daily_jobs

    _sweeps(monkeypatch, {"ocr"})
    store = _JobStore()
    with pytest.raises(ar.RetentionSweepError):
        daily_jobs.run_ocr_expiry_for_day(store, "2026-11-04", client=FakeS3())
    [recorded] = store.results
    assert recorded["sweeps"]["ocr"].startswith("error:")
    assert recorded["sweeps"]["feedback"] == "ok" and recorded["feedback"] == {"expired": {}}
