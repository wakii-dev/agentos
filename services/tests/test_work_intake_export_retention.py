"""Spec work-intake T-11 — export (R-13) + retention sweeps (R-11, D12) on real PostgreSQL.

Red when removed:

* every text cell through ``safe_text`` (CSV / formula injection ⇒ ``'`` prefix) in csv and
  xlsx; links http(s) only; files linked through the authenticated BFF route, never a key;
* over the row cap ⇒ ``ExportTooLarge`` with the total (never a silent cut);
* json = ``WorkIntakeDetail`` without ``events``; the 15 Phiếu 6 RÕ columns;
* links are stored redacted and exported as stored, in full (D20): a phone / email in a
  link's query is in neither the DB nor any export format; nor is the value of a
  secret-named query / fragment parameter (D24);
* every link cell goes through ``links`` (D35e, review N-5): an invalid value in the row is
  an empty cell in xlsx (step + file, ``links.export``) and absent from csv (6 RÕ,
  ``links.display``) — never echoed;
* files older than 180 days expire (object deleted, row ``expired``, audit without the file
  name); younger ones stay; orphans past the bound are deleted;
* a file removed before submit is deleted at the NEXT sweep (D15, reason ``removed``);
* a never-submitted draft idle past ``AGENTOS_WORK_INTAKE_DRAFT_IDLE_DAYS`` is withdrawn as a
  system event (revision bumped); a fresh draft and a submitted ticket are untouched.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.work_intake import attachments as at
from services.runtime.work_intake import export as wx
from services.runtime.work_intake import retention as wr
from services.runtime.work_intake import six_ro
from services.runtime.work_intake import store as st

T1 = "t_wi_exp_a"
NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
ALICE = st.Viewer(sub="alice", tenant_id=T1)
BUCKET = "bucket-test"


class FakeS3:
    def __init__(self, objects: list[dict] | None = None) -> None:
        self.deleted: list[str] = []
        self.objects = objects or []

    def delete_object(self, *, Bucket, Key):  # noqa: N803 — boto3 names
        self.deleted.append(Key)
        return {}

    def list_objects_v2(self, *, Bucket, Prefix, Delimiter=None, **_kw):  # noqa: N803
        if Delimiter:
            tenants = sorted({o["Key"].split("/")[1] for o in self.objects
                              if o["Key"].startswith(Prefix)})
            return {"CommonPrefixes": [{"Prefix": f"{Prefix}{t}/"} for t in tenants],
                    "IsTruncated": False}
        return {"Contents": [o for o in self.objects if o["Key"].startswith(Prefix)],
                "IsTruncated": False}


@pytest.fixture
def store(pg_store):
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO tenants (slug, display_name) VALUES (%s, 'Shop') "
                          "ON CONFLICT (slug) DO NOTHING", (T1,))
    return pg_store


def _ticket(store, *, title="Đối soát quỹ", status="submitted", updated_at=None) -> str:
    t = st.create(store, ALICE, title=title, workplace_mode="office")
    story = {"steps": [{"key": "s1", "where": "internal_system", "system_name": "=HYPERLINK()",
                        "access_link": "https://report.frt.vn/r?token=s3cret",
                        "actions": ["@SUM(A1)"], "have_after": "File chênh lệch"}],
             "recipient": "Kế toán", "pic_name": "+Trưởng nhóm",
             "volume": {"n": 2, "per": "day", "minutes": 30}}
    st.save_story(store, ALICE, t["intake_id"], story=story, expected_revision=1)
    with store._conn() as c:
        if status != "draft":
            store._exec(c, "UPDATE work_intake SET status = %s, submitted_at = %s, code = 'OS-' "
                           "|| nextval('work_intake_code_seq') WHERE intake_id = %s",
                        (status, NOW, t["intake_id"]))
        if updated_at is not None:
            store._exec(c, "UPDATE work_intake SET updated_at = %s WHERE intake_id = %s",
                        (updated_at, t["intake_id"]))
    return t["intake_id"]


def _file(store, iid, *, created_at, name="mau.csv") -> str:
    att = f"wia_{abs(hash((iid, name))) % 16**16:016x}"
    with store._conn() as c:
        store._exec(c, "INSERT INTO work_intake_attachments (attachment_id, intake_id, tenant_id,"
                       " step_key, role, object_key, file_name, content_type, size_bytes, sha256,"
                       " created_at) VALUES (%s,%s,%s,'s1','input',%s,%s,'text/csv',3,%s,%s)",
                    (att, iid, T1, f"tenants/{T1}/work-intake/{iid}/{att}-{name}", name,
                     "0" * 64, created_at))
    return att


# ── export ──────────────────────────────────────────────────────────────────

def test_csv_guards_every_text_cell(store):
    _ticket(store, title="=cmd|' /C calc'!A0")
    rows, files = wx.collect(store, base_url="https://portal.example.com", tenant_id=T1)
    text = wx.render(rows, files, "csv").decode("utf-8-sig")
    lines = list(csv.reader(io.StringIO(text)))
    header, line = lines[0], lines[1]
    assert header[:4] == ["Mã", "Tenant", "Nơi làm", "Tiêu đề"]
    assert [h for h in header if h in six_ro.LABELS.values()] == list(six_ro.LABELS.values())
    assert line[3].startswith("'=") and line[header.index("PIC")].startswith("'+")
    assert line[header.index("Giờ/tháng")] == "26.0"
    assert line[header.index("Liên kết")].startswith("https://portal.example.com/work-intake/")


def test_the_workplace_cell_names_the_chain_on_the_hub_only(store):
    """#3322 — a hub (frt) office names its chain; a chain's own office stays plain."""
    with store._conn() as c:
        for slug, name in (("frt", "FRT"), ("long_chau", "Long Châu")):
            store._exec(c, "INSERT INTO tenants (slug, display_name) VALUES (%s, %s) "
                           "ON CONFLICT (slug) DO UPDATE SET display_name = EXCLUDED.display_name", (slug, name))
        _ticket(store, title="chain")
    hub = st.create(store, st.Viewer(sub="h", tenant_id="frt"), title="hub",
                    workplace_mode="office", workplace_chain="long_chau")
    own = st.create(store, st.Viewer(sub="l", tenant_id="long_chau"), title="own",
                    workplace_mode="lab")
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET submitted_at = %s", (NOW,))
    rows, files = wx.collect(store, base_url="")
    cell = {r["title"]: wx.ticket_line(r, files)["mode"] for r in rows}
    assert cell == {"chain": "Khối văn phòng", "hub": "Khối văn phòng Long Châu",
                    "own": "Lab Long Châu"}
    assert {hub["intake_id"], own["intake_id"]} <= {r["intake_id"] for r in rows}


def test_xlsx_sheets_links_and_guards(store):
    from openpyxl import load_workbook

    iid = _ticket(store)
    _file(store, iid, created_at=NOW)
    rows, files = wx.collect(store, base_url="https://portal.example.com", tenant_id=T1)
    book = load_workbook(io.BytesIO(wx.render(rows, files, "xlsx")))
    assert book.sheetnames == ["Phiếu", "Các bước", "Tệp", "Tổng hợp"]
    steps = [[c.value for c in r] for r in book["Các bước"].iter_rows(min_row=2)]
    assert steps[0][3] == "'=HYPERLINK()" and steps[0][5] == "'@SUM(A1)"
    # stored link in full (D20), its secret-named parameter masked at store time (D24)
    assert steps[0][4] == "https://report.frt.vn/r?token=***"
    link = book["Tệp"].cell(row=2, column=9)
    assert link.value == f"https://portal.example.com/bff/api/work-intake/{iid}/attachments/" \
        f"{files[0]['attachment_id']}" and link.hyperlink is not None
    assert "tenants/" not in json.dumps([[c.value for c in r] for r in book["Tệp"].iter_rows()])


def test_export_links_are_the_stored_redacted_links(store, monkeypatch):
    """D20/D27: a phone / email typed into a link's query — plain, ``%40`` / ``%2B84``
    encoded or ``+``-spaced — is in neither the DB row nor any export format, for
    ``access_link`` and ``source_link``; the export shows the stored (redacted) link in
    full. D24/D28: nor is the value of a secret-named parameter (``X-Amz-Credential``)."""
    from openpyxl import load_workbook

    from services.runtime.object_attachments.files import AttachmentArea, IncomingFile

    monkeypatch.setattr(AttachmentArea, "put_all", lambda self, tenant, owner, files: {
        f.attachment_id: f"{self.key_prefix(tenant, owner)}{f.attachment_id}" for f in files})
    phone, email = "09" + "12345678", "khach" + "@" + "gmail.com"
    akia, enc = "AKIA" + "IOSFODNN7EXAMPLE", email.replace("@", "%40")
    t = st.create(store, ALICE, title="Đối soát quỹ", workplace_mode="office")
    st.save_story(store, ALICE, t["intake_id"], expected_revision=1, story={"steps": [
        {"key": "s1", "where": "internal_system",
         "access_link": f"https://report.frt.vn/r?phone={phone}&sig=deadbeef42&m={enc}"
                        f"&u=%2B84912345678&p=0912+345+678&X-Amz-Credential={akia}"}]})
    at.add_attachments(store, ALICE, t["intake_id"],
                       [IncomingFile(name="mau.csv", declared_type="text/csv", content=b"a,b\n1,2\n")],
                       role="input", step_key="s1",
                       source_link=f"bi.fptshop.com.vn/x?m={email}&e={enc}&q=%2B84912345678"
                                   f"&r=0912+345+678&X-Amz-Credential={akia}")
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET status = 'submitted', submitted_at = %s, code = "
                       "'OS-' || nextval('work_intake_code_seq') WHERE intake_id = %s",
                    (NOW, t["intake_id"]))
        db = json.dumps([dict(r) for r in store._fetchall(
            c, "SELECT w.story, a.source_link FROM work_intake w JOIN work_intake_attachments a "
               "USING (intake_id) WHERE w.intake_id = %s", (t["intake_id"],))], default=str)
    rows, files = wx.collect(store, tenant_id=T1)
    book = load_workbook(io.BytesIO(wx.render(rows, files, "xlsx")))
    cells = [str(c.value) for name in book.sheetnames for r in book[name].iter_rows() for c in r]
    out = [db, json.dumps(cells, ensure_ascii=False),
           wx.render(rows, files, "csv").decode("utf-8-sig"),
           wx.render(rows, files, "json").decode("utf-8")]
    leaks = (phone, "912345678", "0912+345+678", email, enc, "khach", "deadbeef42", akia)
    assert not [(x[:80], y) for x in out for y in leaks if y in x]
    step_link = [[c.value for c in r] for r in book["Các bước"].iter_rows(min_row=2)][0][4]
    file_link = [[c.value for c in r] for r in book["Tệp"].iter_rows(min_row=2)][0][7]
    assert step_link.startswith("https://report.frt.vn/r?phone=")
    assert file_link.startswith("bi.fptshop.com.vn/x?m=")


def test_an_invalid_stored_link_is_never_echoed_by_xlsx_or_csv(store):
    """D35(e), review N-5: the export reads a link only through ``links`` — red when the
    xlsx step / file cell or the csv 6 RÕ text uses the stored value directly."""
    from openpyxl import load_workbook

    iid = _ticket(store)
    att = _file(store, iid, created_at=NOW)
    bad = "javascript:alert(1)//r7probe"
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET story = jsonb_set(story, '{steps,0,access_link}',"
                       " to_jsonb(%s::text)) WHERE intake_id = %s", (bad, iid))
        store._exec(c, "UPDATE work_intake_attachments SET source_link = %s "
                       "WHERE attachment_id = %s", (bad, att))
    rows, files = wx.collect(store, tenant_id=T1)
    book = load_workbook(io.BytesIO(wx.render(rows, files, "xlsx")))
    assert [[c.value for c in r] for r in book["Các bước"].iter_rows(min_row=2)][0][4] in ("", None)
    assert [[c.value for c in r] for r in book["Tệp"].iter_rows(min_row=2)][0][7] in ("", None)
    cells = [str(c.value) for name in book.sheetnames for r in book[name].iter_rows() for c in r]
    assert not [x for x in cells if "r7probe" in x]
    assert "r7probe" not in wx.render(rows, files, "csv").decode("utf-8-sig")


def test_json_is_detail_without_events(store):
    _ticket(store)
    rows, files = wx.collect(store, tenant_id=T1)
    data = json.loads(wx.render(rows, files, "json"))
    assert "events" not in data[0] and len(data[0]["six_ro"]["fields"]) == 15
    assert data[0]["intake"]["code"].startswith("OS-")


def test_over_the_cap_fails_loud_with_the_total(store, monkeypatch):
    _ticket(store)
    _ticket(store, title="Việc thứ hai")
    monkeypatch.setattr(wx, "MAX_ROWS", 1)
    with pytest.raises(wx.ExportTooLarge) as err:
        wx.collect(store, tenant_id=T1)
    assert err.value.detail == {"total": 2, "max_rows": 1}


def test_export_follows_the_viewers_scope(store):
    """D44: the file a lead downloads holds only its domain's tickets (the queue's rule)."""
    hr = _ticket(store)
    _ticket(store, title="Việc khác")
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET submitter_domains = '{hr}' WHERE intake_id = %s",
                    (hr,))
    lead = st.Viewer(sub="hr.boss", tenant_id=T1, manage=True, lead_domains=frozenset({"hr"}))
    other = st.Viewer(sub="fin.boss", tenant_id=T1, manage=True,
                      lead_domains=frozenset({"finance"}))
    admin = st.Viewer(sub="adm", tenant_id="frt", manage=True, view_all=True)
    assert [r["intake_id"] for r in wx.collect(store, viewer=lead)[0]] == [hr]
    assert wx.collect(store, viewer=other) == ([], [])
    assert len(wx.collect(store, viewer=admin)[0]) == 2


def test_drafts_are_never_exported(store):
    _ticket(store, status="draft")
    assert wx.collect(store, tenant_id=T1) == ([], [])


# ── retention ───────────────────────────────────────────────────────────────

def test_files_past_180_days_expire_and_younger_stay(store):
    iid = _ticket(store)
    old = _file(store, iid, created_at=NOW - timedelta(days=181), name="cu.csv")
    young = _file(store, iid, created_at=NOW - timedelta(days=10), name="moi.csv")
    s3 = FakeS3()
    out = wr.expire_attachments(store, now=NOW, client=s3, bucket=BUCKET)
    assert out["expired"] == {"age": 1}
    assert s3.deleted == [f"tenants/{T1}/work-intake/{iid}/{old}-cu.csv"]
    with store._conn() as c:
        status = {r["attachment_id"]: r["status"] for r in store._fetchall(
            c, "SELECT attachment_id, status FROM work_intake_attachments WHERE intake_id = %s",
            (iid,))}
        audit = store._fetchall(c, "SELECT payload_json FROM audit_events WHERE event_type = "
                                   "'work_intake.attachment_expired' AND tenant_id = %s", (T1,))
    assert status == {old: "expired", young: "active"}
    assert audit and "cu.csv" not in json.dumps([dict(a) for a in audit], default=str)
    assert st.detail(store, iid, ALICE)["expired_attachments"] == 1
    assert wr.expire_attachments(store, now=NOW, client=FakeS3(), bucket=BUCKET)["expired"] == {}


def test_a_removed_file_goes_at_the_next_sweep_whatever_its_age(store):
    """D15 — RED when ``removed`` is not a due status (generic ``SweepSpec.due_statuses``)
    or when the candidates SQL leaves ``removed`` rows out: the object would never go."""
    from services.runtime.feedback import retention as fr

    iid = _ticket(store, status="draft")
    gone = _file(store, iid, created_at=NOW - timedelta(days=1), name="bo.csv")
    kept = _file(store, iid, created_at=NOW - timedelta(days=1), name="giu.csv")
    at.remove_attachment(store, ALICE, iid, gone)
    s3 = FakeS3()
    out = wr.expire_attachments(store, now=NOW, client=s3, bucket=BUCKET)
    assert out["expired"] == {"removed": 1}
    assert s3.deleted == [f"tenants/{T1}/work-intake/{iid}/{gone}-bo.csv"]
    with store._conn() as c:
        status = {r["attachment_id"]: r["status"] for r in store._fetchall(
            c, "SELECT attachment_id, status FROM work_intake_attachments WHERE intake_id = %s",
            (iid,))}
        audit = store._fetchall(c, "SELECT payload_json FROM audit_events WHERE event_type = "
                                   "'work_intake.attachment_expired' AND tenant_id = %s", (T1,))
    assert status == {gone: "expired", kept: "active"}
    assert "removed" in json.dumps([dict(a) for a in audit], default=str)
    assert wr.expire_attachments(store, now=NOW, client=FakeS3(), bucket=BUCKET)["expired"] == {}
    # the generic default is unchanged: feedback still expires ``active`` rows only
    assert wr.SPEC.due_statuses == ("active", "removed")
    assert fr.SPEC.due_statuses == ("active",)


def test_orphans_past_the_bound_are_deleted(store):
    iid = _ticket(store)
    att = _file(store, iid, created_at=NOW)
    known = f"tenants/{T1}/work-intake/{iid}/{att}-mau.csv"
    orphan = f"tenants/{T1}/work-intake/{iid}/wia_ffffffffffffffff-lost.csv"
    fresh = f"tenants/{T1}/work-intake/{iid}/wia_eeeeeeeeeeeeeeee-new.csv"
    s3 = FakeS3([{"Key": known, "LastModified": NOW - timedelta(days=400)},
                 {"Key": orphan, "LastModified": NOW - timedelta(days=200)},
                 {"Key": fresh, "LastModified": NOW - timedelta(days=1)}])
    out = wr.expire_orphans(store, now=NOW, client=s3, bucket=BUCKET)
    assert out["deleted"] == 1 and s3.deleted == [orphan]


def test_idle_drafts_are_withdrawn_by_the_system(store, monkeypatch):
    monkeypatch.delenv("AGENTOS_WORK_INTAKE_DRAFT_IDLE_DAYS", raising=False)
    idle = _ticket(store, status="draft", updated_at=NOW - timedelta(days=181))
    fresh = _ticket(store, status="draft", updated_at=NOW - timedelta(days=5))
    sent = _ticket(store, updated_at=NOW - timedelta(days=400))
    out = wr.withdraw_idle_drafts(store, now=NOW, client=object(), bucket=BUCKET)
    assert out["withdrawn"] == {T1: 1}
    status = {i: st._load(store, i, None)["status"] for i in (idle, fresh, sent)}
    assert status == {idle: "withdrawn", fresh: "draft", sent: "submitted"}
    moves = [(e["actor_kind"], e["from_status"], e["to_status"])
             for e in st.detail(store, idle, ALICE)["events"] if e["kind"] == "status_changed"]
    assert moves == [("system", "draft", "withdrawn")]  # NOW is fixed, the clock is not
    assert st._load(store, idle, None)["revision"] == 3
    monkeypatch.setenv("AGENTOS_WORK_INTAKE_DRAFT_IDLE_DAYS", "1")
    assert wr.withdraw_idle_drafts(store, now=NOW)["withdrawn"] == {T1: 1}  # the fresh one
