"""Spec platform-feedback 1c + 1d on real PostgreSQL (T-19, T-20, T-24).

Same local app + fixtures as ``test_feedback_api.py`` (real dependency chain, real
schema, fake object store). Seed users (``auth.SEED_USERS``):

* ``finance.lead`` — fptshop, ``finance.tax_lead`` ⇒ lead of ``finance`` (+ operator);
* ``finance.approver`` — fptshop, reporter in ``finance``;
* ``workflow.publisher`` — fptshop, reporter in ``general`` (another domain);
* ``builder.longchau`` — long_chau, reporter in ``finance`` (another tenant);
* ``admin.platform`` — triage.

Pinned: ``reporter_domains`` frozen at submit · the lead list = same tenant ∩ domain
overlap (both filters red when removed) · a lead reads detail + files (audited) but
cannot reply (404) or patch (403) · non-leads / services refused · the export is
triage-only, matches the triage filter, fails loud over the cap, audits, never ships
a live formula.
"""
from __future__ import annotations

import csv
import io

import pytest

from services.tests.test_feedback_api import (  # noqa: F401 — ``api`` is a fixture
    ADMIN, CROSS, PNG, REPORTER, TENANT, _rows, _service_client, api, submit,
)

LEAD = "finance.lead"
GENERAL = "workflow.publisher"


def _domains(store, feedback_id: str) -> list[str]:
    return _rows(store, "SELECT reporter_domains FROM platform_feedback WHERE "
                        "feedback_id = %s", (feedback_id,))[0]["reporter_domains"]


class TestReporterDomains:
    def test_the_reporters_domains_are_frozen_at_submit(self, api):
        store = api[2]
        assert _domains(store, submit(api)["feedback_id"]) == ["finance"]
        assert _domains(store, submit(api, user=GENERAL)["feedback_id"]) == ["general"]
        assert _domains(store, submit(api, user=LEAD)["feedback_id"]) == ["finance"]


class TestDomainList:
    def test_a_lead_sees_their_domain_in_their_tenant_only(self, api):
        client, headers, _, _ = api
        mine = submit(api)                      # fptshop · finance  → visible
        submit(api, user=GENERAL)               # fptshop · general  → other domain
        submit(api, user=CROSS)                 # long_chau · finance → other tenant
        page = client.get("/feedback/domain", headers=headers(LEAD))
        assert page.status_code == 200, page.text
        assert [i["feedback_id"] for i in page.json()["items"]] == [mine["feedback_id"]]

    def test_the_filters_apply_in_sql(self, api):
        client, headers, _, _ = api
        bug = submit(api)
        idea = submit(api, category="suggestion")
        got = client.get("/feedback/domain", params={"category": "suggestion"},
                         headers=headers(LEAD)).json()["items"]
        assert [i["feedback_id"] for i in got] == [idea["feedback_id"]]
        page = client.get("/feedback/domain", params={"limit": 1}, headers=headers(LEAD)).json()
        assert page["has_more"] is True
        rest = client.get("/feedback/domain", params={"cursor": page["next_cursor"]},
                          headers=headers(LEAD)).json()["items"]
        assert {page["items"][0]["feedback_id"], rest[0]["feedback_id"]} == {
            bug["feedback_id"], idea["feedback_id"]}
        assert client.get("/feedback/domain", params={"status": "open"},
                          headers=headers(LEAD)).status_code == 422

    def test_a_non_lead_or_a_service_is_refused(self, api):
        client, headers, _, _ = api
        resp = client.get("/feedback/domain", headers=headers(REPORTER))
        assert resp.status_code == 403 and resp.json()["permission"] == "feedback.view_domain"
        assert _service_client(api, ("feedback.view_domain",)).get(
            "/feedback/domain").status_code == 403


class TestLeadReadOnly:
    def test_a_lead_opens_a_domain_report_and_it_is_audited(self, api):
        client, headers, store, _ = api
        fb = submit(api, files=[("files", ("s.png", PNG, "image/png"))])
        detail = client.get(f"/feedback/{fb['feedback_id']}", headers=headers(LEAD))
        assert detail.status_code == 200, detail.text
        aid = detail.json()["attachments"][0]["attachment_id"]
        file = client.get(f"/feedback/{fb['feedback_id']}/attachments/{aid}",
                          headers=headers(LEAD), follow_redirects=False)
        assert file.status_code == 302
        audit = _rows(store, "SELECT actor, payload_json FROM audit_events WHERE "
                             "event_type = 'feedback.viewed_by_domain_lead' ORDER BY id")
        assert [a["actor"] for a in audit] == [LEAD, LEAD]
        # The reporter reading their own report leaves no lead audit.
        client.get(f"/feedback/{fb['feedback_id']}", headers=headers())
        assert len(_rows(store, "SELECT 1 FROM audit_events WHERE event_type = "
                                "'feedback.viewed_by_domain_lead'")) == 2

    @pytest.mark.parametrize("user", [GENERAL, CROSS])
    def test_a_report_outside_the_leads_domain_or_tenant_is_a_404(self, api, user):
        client, headers, _, _ = api
        fb = submit(api, user=user)
        assert client.get(f"/feedback/{fb['feedback_id']}",
                          headers=headers(LEAD)).status_code == 404

    def test_a_lead_replies_as_lead_but_cannot_change_status(self, api):
        """R-27: a lead who may open the report may reply (``actor_kind=lead``)."""
        client, headers, store, _ = api
        fb = submit(api)
        url = f"/feedback/{fb['feedback_id']}"
        resp = client.post(f"{url}/replies", data={"body": "để anh xem"}, headers=headers(LEAD))
        assert resp.status_code == 201, resp.text
        assert resp.json()["actor_kind"] == "lead"
        assert client.patch(url, json={"status": "need_info", "reply": "cần ảnh"},
                            headers=headers(ADMIN)).status_code == 200
        assert client.post(f"{url}/replies", data={"body": "lead bổ sung"},
                           headers=headers(LEAD)).status_code == 201
        assert client.get(url, headers=headers(ADMIN)).json()["feedback"]["status"] == \
            "need_info"  # a lead's reply never moves the status (only the reporter's)
        assert client.patch(url, json={"status": "triaging"},
                            headers=headers(LEAD)).status_code == 403
        kinds = [r["actor_kind"] for r in _rows(
            store, "SELECT actor_kind FROM platform_feedback_events WHERE feedback_id = %s "
                   "ORDER BY created_at, event_id", (fb["feedback_id"],))]
        assert kinds[0] == "reporter" and kinds[1] == "lead" and kinds[-1] == "lead"
        assert kinds.count("lead") == 2 and "team" in kinds


class TestExport:
    def _csv(self, resp) -> list[list[str]]:
        return list(csv.reader(io.StringIO(resp.content.decode("utf-8-sig"))))

    def test_the_csv_matches_the_triage_filter_and_is_audited(self, api):
        client, headers, store, _ = api
        a = submit(api, description="=HYPERLINK(\"http://x\",\"bấm\")")
        submit(api, user=CROSS)
        resp = client.get("/feedback/export", params={"format": "csv", "tenant_id": TENANT},
                          headers=headers(ADMIN))
        assert resp.status_code == 200, resp.text
        rows = self._csv(resp)
        assert len(rows) == 2 and rows[1][0] == a["code"]
        line = dict(zip(rows[0], rows[1]))
        assert line["Mô tả (đã che thông tin cá nhân)"].startswith("'=")
        assert line["Mảng người báo"] == "finance"
        assert line["Liên kết"] == f"/feedback/{a['feedback_id']}"
        audit = _rows(store, "SELECT payload_json FROM audit_events WHERE event_type = "
                             "'feedback.exported'")
        assert len(audit) == 1

    def test_the_xlsx_has_report_and_summary_sheets(self, api):
        from openpyxl import load_workbook
        client, headers, _, _ = api
        submit(api)
        submit(api, user=GENERAL, severity="blocker")
        resp = client.get("/feedback/export", headers=headers(ADMIN))
        assert resp.status_code == 200, resp.text
        book = load_workbook(io.BytesIO(resp.content))
        # 74b275e8 (#2208, R-26) added the attachments sheet between the two.
        assert book.sheetnames == ["Báo cáo", "Tệp đính kèm", "Tổng hợp"]
        assert book["Báo cáo"].max_row == 3
        pairs = {(r[0].value, r[1].value) for r in book["Tổng hợp"].iter_rows()
                 if len(r) > 1 and r[1].value is not None}
        assert {("finance", 1), ("general", 1), ("blocker", 1), (TENANT, 2)} <= pairs

    def test_over_the_cap_is_a_loud_422_with_the_matched_count(self, api, monkeypatch):
        from services.runtime.feedback import export as fb_export
        client, headers, store, _ = api
        monkeypatch.setattr(fb_export, "MAX_ROWS", 1)
        submit(api), submit(api)
        resp = client.get("/feedback/export", headers=headers(ADMIN))
        assert resp.status_code == 422, resp.text
        assert resp.json()["detail"]["error"] == "FEEDBACK_EXPORT_TOO_LARGE"
        assert resp.json()["detail"]["total"] == 2
        assert _rows(store, "SELECT 1 FROM audit_events WHERE event_type = "
                            "'feedback.exported'") == []

    def test_only_triage_humans_may_export(self, api):
        client, headers, _, _ = api
        for user in (REPORTER, LEAD):
            assert client.get("/feedback/export", headers=headers(user)).status_code == 403
        assert _service_client(api, ("feedback.triage",)).get(
            "/feedback/export").status_code == 403
