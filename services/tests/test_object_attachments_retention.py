"""Spec work-intake S0 / T-1 (AD-1) — ``object_attachments.retention`` for ANY area (pure).

The feedback sweep (``test_feedback_retention.py``) is the PG regression; here a second,
synthetic area proves the sweep is not tied to feedback: its own table, owner column,
audit event, key segment and metrics.
"""
from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timedelta, timezone

import pytest
from botocore.exceptions import ClientError

from services.runtime.object_attachments import retention as r
from services.runtime.object_attachments import types as t
from services.runtime.object_attachments.files import AttachmentArea

NOW = datetime(2026, 12, 15, 3, 0, tzinfo=timezone.utc)
TENANT = "fptshop"
BUCKET = "b"


class _Collect:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, name: str, _doc: str, **labels: str) -> None:
        self.calls.append((name, labels))


def _spec() -> r.SweepSpec:
    area = AttachmentArea(
        area="work-intake", owner_field="intake_id", id_prefix="wia_",
        types=t.TypePolicy(types={t.PNG: (".png",)}, kind_of=lambda _c: "file"),
        file_type_code="X", too_large_code="Y", orphan_metric="o", orphan_metric_doc="o",
        count=_Collect())
    return r.SweepSpec(area=area, table="work_intake_attachments",
                       audit_event="work_intake.attachment_expired",
                       expired_metric="m_expired", expired_doc="d",
                       skipped_metric="m_skipped", skipped_doc="d",
                       orphan_metric="m_orphans", orphan_doc="d")


def _row(i: int, key: str | None = None) -> dict:
    iid, aid = f"wi_{i:04d}", f"wia_{i:04d}"
    return {"attachment_id": aid, "intake_id": iid, "tenant_id": TENANT,
            "object_key": key if key is not None
            else f"tenants/{TENANT}/work-intake/{iid}/{aid}-a.png",
            "created_at": NOW - timedelta(days=200 + i), "reason": "age"}


class _Store:
    def __init__(self, rowcount: int = 1, known: set[str] | None = None) -> None:
        self.sql: list[str] = []
        self.audits: list[dict] = []
        self.rowcount, self.known = rowcount, known or set()

    def _conn(self):
        return nullcontext(None)

    def _exec(self, _c, sql, _params):
        self.sql.append(sql)

        class _Cur:
            rowcount = self.rowcount
        return _Cur()

    def _fetchall(self, _c, sql, params):
        self.sql.append(sql)
        return [{"object_key": k} for k in params[0] if k in self.known]

    def audit(self, **kw):
        self.audits.append(kw)


class _S3:
    def __init__(self, objects: dict[str, datetime] | None = None,
                 fail: set[str] | None = None) -> None:
        self.objects, self.fail, self.deleted = dict(objects or {}), fail or set(), []

    def delete_object(self, *, Bucket, Key):  # noqa: N803 — boto3 names
        if Key in self.fail:
            raise ClientError({"Error": {"Code": "InternalError"}}, "DeleteObject")
        self.deleted.append(Key)

    def list_objects_v2(self, *, Bucket, Prefix, Delimiter=None, **_kw):  # noqa: N803
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        if Delimiter:
            subs = sorted({Prefix + k[len(Prefix):].split(Delimiter, 1)[0] + Delimiter
                           for k in keys if Delimiter in k[len(Prefix):]})
            return {"CommonPrefixes": [{"Prefix": p} for p in subs], "IsTruncated": False}
        return {"Contents": [{"Key": k, "LastModified": self.objects[k]} for k in keys],
                "IsTruncated": False}


def _pager(rows: list[dict]):
    def page(*, after, limit):
        due = sorted((x for x in rows if (x["created_at"], x["attachment_id"]) > after),
                     key=lambda x: (x["created_at"], x["attachment_id"]))
        return due[:limit]
    return page


def test_a_row_of_any_area_expires_delete_then_update_then_audit():
    spec, store, s3 = _spec(), _Store(), _S3()
    out = r.expire_rows(store, spec, page=_pager([_row(1)]), client=s3, bucket=BUCKET,
                        batch=10, max_rows=10)
    assert out == {"expired": {"age": 1}, "skipped": {}, "more": False}
    assert s3.deleted == [_row(1)["object_key"]]
    assert store.sql[0].startswith("UPDATE work_intake_attachments SET status = 'expired'")
    assert store.audits == [{"event_type": "work_intake.attachment_expired",
                             "tenant_id": TENANT, "actor": "system",
                             "payload": {"intake_id": "wi_0001", "attachment_id": "wia_0001",
                                         "reason": "age"}}]
    assert spec.area.count.calls == [("m_expired", {"reason": "age"})]


@pytest.mark.parametrize("key", ["tenants/long_chau/work-intake/wi_0001/a.png",
                                 f"tenants/{TENANT}/feedback/wi_0001/a.png", "../x", ""])
def test_a_key_outside_the_rows_scope_is_never_deleted(key):
    spec, s3 = _spec(), _S3()
    out = r.expire_rows(_Store(), spec, page=_pager([_row(1, key)]), client=s3,
                        bucket=BUCKET, batch=10, max_rows=10)
    assert s3.deleted == [] and out["skipped"] == {"out_of_scope": 1}
    assert spec.area.count.calls == [("m_skipped", {"reason": "out_of_scope"})]


def test_a_failed_delete_keeps_the_row():
    store = _Store()
    out = r.expire_rows(store, _spec(), page=_pager([_row(1)]),
                        client=_S3(fail={_row(1)["object_key"]}), bucket=BUCKET,
                        batch=10, max_rows=10)
    assert out["skipped"] == {"delete_failed": 1} and store.sql == [] and store.audits == []


def test_a_row_changed_under_the_sweep_is_not_audited():
    store = _Store(rowcount=0)
    out = r.expire_rows(store, _spec(), page=_pager([_row(1)]), client=_S3(), bucket=BUCKET,
                        batch=10, max_rows=10)
    assert out["expired"] == {} and store.audits == []


@pytest.mark.parametrize(("due", "batch", "max_rows", "expired", "more"), [
    (4, 2, 10, 4, False), (3, 2, 2, 2, True), (2, 2, 2, 2, False), (0, 2, 2, 0, False),
])
def test_the_run_is_bounded_and_more_means_rows_remain(due, batch, max_rows, expired, more):
    out = r.expire_rows(_Store(), _spec(), page=_pager([_row(i) for i in range(due)]),
                        client=_S3(), bucket=BUCKET, batch=batch, max_rows=max_rows)
    assert sum(out["expired"].values()) == expired and out["more"] is more


def _key(tenant: str, n: int) -> str:
    return f"tenants/{tenant}/work-intake/wi_{n:04d}/wia_{n:04d}-a.png"


def test_orphans_of_the_area_older_than_the_cutoff_are_deleted():
    old, young, known = _key(TENANT, 1), _key(TENANT, 2), _key("long_chau", 3)
    other_area = f"tenants/{TENANT}/feedback/fb_1/fba_1-a.png"
    s3 = _S3({old: NOW - timedelta(days=200), young: NOW - timedelta(days=2),
              known: NOW - timedelta(days=400), other_area: NOW - timedelta(days=900)})
    spec, store = _spec(), _Store(known={known})
    out = r.expire_orphans(store, spec, cutoff=NOW - timedelta(days=180), client=s3,
                           bucket=BUCKET, max_deletes=10)
    assert s3.deleted == [old] and out == {"deleted": 1, "failed": 0, "more": False}
    assert all("FROM work_intake_attachments" in sql for sql in store.sql)
    assert spec.area.count.calls == [("m_orphans", {})]


def test_the_orphan_sweep_is_bounded_and_survives_a_failed_delete():
    keys = [_key(TENANT, i) for i in range(4)]
    s3 = _S3({k: NOW - timedelta(days=200) for k in keys}, fail={keys[0]})
    out = r.expire_orphans(_Store(), _spec(), cutoff=NOW, client=s3, bucket=BUCKET,
                           max_deletes=2)
    assert out == {"deleted": 2, "failed": 1, "more": True} and s3.deleted == keys[1:3]


def test_the_table_name_is_an_identifier():
    with pytest.raises(ValueError, match="table"):
        r.SweepSpec(area=_spec().area, table="x; DROP TABLE y", audit_event="e",
                    expired_metric="a", expired_doc="a", skipped_metric="b", skipped_doc="b",
                    orphan_metric="c", orphan_doc="c")
