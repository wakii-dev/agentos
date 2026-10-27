"""Spec kb-doc-faq-lifecycle T-7 (R-19, BR-17): §11.3 thresholds as DATA and the
``/kb/quality/*`` read surface with department scoping (D-5 / D-15).

Same hand-built dataset as :mod:`test_kb_faq_quality_metrics` (numbers in its table).
``today`` = 2026-10-08 ⇒ the ``week`` window is the 7 local days before it (seeded zone
Asia/Ho_Chi_Minh), which holds every in-window decision of the dataset.
"""
from __future__ import annotations

from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import current_principal
from services.runtime.knowledge import faq_quality_metrics as fqm

from ._kb_identity import fake_idp, grant, principal  # noqa: F401 - autouse fixture
from .test_kb_faq_approval import TENANT
from .test_kb_faq_quality_metrics import _sql, dataset  # noqa: F401 - fixture

TODAY = date(2026, 10, 8)
WINDOW = "since=2026-10-01T00:00:00Z&until=2026-10-08T00:00:00Z"


def _check(period: str = "week", departments=None) -> list[dict]:
    with kb_connection() as conn:
        return fqm.check_thresholds(conn, TENANT, period=period, today=TODAY,
                                    departments=departments)


def _threshold(metric: str, period: str, max_ratio: float, min_count: int,
               department: str | None = None) -> None:
    _sql("INSERT INTO kb_quality_threshold (tenant_id, department_slug, metric, period, "
         "max_ratio, min_count) VALUES (%s, %s, %s, %s, %s, %s)",
         (TENANT, department, metric, period, max_ratio, min_count))


def _breaches(items: list[dict]) -> dict:
    return {(i["metric"], i.get("reason_code") or i["scope"].get("document_id")
             or i["department"]): i for i in items if i["kind"] == "breach"}


# ── thresholds §11.3 ─────────────────────────────────────────────────────────


def test_the_window_is_the_seven_local_days_before_today(dataset):
    with kb_connection() as conn:
        since, until = fqm.week_window(conn, TENANT, TODAY)
    assert (until - since).days == 7
    assert until.isoformat() == "2026-10-08T00:00:00+07:00"


def test_seeded_thresholds_hold_on_a_small_sample(dataset):
    """M1 6/11 > 25 % but 11 < 50 decided — the minimum sample keeps it quiet."""
    assert _check() == []


def test_tenant_thresholds_override_the_shared_seed_and_breach(dataset):
    _threshold("M1", "week", 0.25, 10)
    _threshold("M3", "week", 0.10, 10)
    _threshold("REASON_SHARE", "week", 0.25, 1)
    _threshold("M9", "week", 0.20, 2)
    got = _breaches(_check())
    assert set(got) == {("M1", None), ("M3", None), ("REASON_SHARE", "SAI_NOI_DUNG"),
                        ("M9", None)}
    m1 = got[("M1", None)]
    assert (m1["numerator"], m1["denominator"], m1["sample"]) == (6, 11, 11)
    assert (m1["max_ratio"], m1["min_count"], m1["period"]) == (0.25, 10, "week")
    assert m1["scope"]["until"].startswith("2026-10-08T00:00:00")
    m3 = got[("M3", None)]
    assert (m3["numerator"], m3["denominator"], m3["sample"]) == (2, 6, 11), \
        "M3's sample is the decided count of the week (§11.3), not its denominator"
    share = got[("REASON_SHARE", "SAI_NOI_DUNG")]
    assert (share["numerator"], share["denominator"]) == (2, 7)
    m9 = got[("M9", None)]
    assert (m9["numerator"], m9["denominator"], m9["sample"]) == (2, 7, 2)


def test_minimum_sample_size_suppresses_a_breach(dataset):
    _threshold("M1", "week", 0.25, 12)          # 11 decided < 12
    _threshold("M9", "week", 0.20, 3)           # 2 manual adds < 3
    assert _breaches(_check()) == {}


def test_a_missing_threshold_is_reported_not_configured_never_invented(dataset):
    _sql("UPDATE kb_quality_threshold SET status = 'archived' "
         "WHERE tenant_id IS NULL AND metric = 'M9' AND period = 'week'")
    items = _check()
    assert {"kind": "not_configured", "metric": "M9", "period": "week"} in items
    assert not any(i["metric"] == "M9" and i["kind"] == "breach" for i in items)


def test_document_threshold_flags_the_document_with_enough_decisions(dataset):
    items = _check("document")
    got = _breaches(items)
    assert set(got) == {("M8", dataset["a"])}, "doc C has 2 < 5 decided"
    hit = got[("M8", dataset["a"])]
    # a document is judged on its whole history (x1 was decided before the week): 5/10
    assert (hit["numerator"], hit["denominator"], hit["max_ratio"]) == (5, 10, 0.4)
    assert hit["scope"]["department"] == "hr"


def test_department_threshold_and_visibility(dataset):
    _threshold("M1", "week", 0.40, 2, department="fin")
    got = _breaches(_check())
    assert set(got) == {("M1", "fin")}
    assert got[("M1", "fin")]["numerator"] == 1 and got[("M1", "fin")]["denominator"] == 2
    assert _breaches(_check(departments=frozenset({"hr"}))) == {}


def test_a_department_threshold_takes_precedence_over_the_general_one(dataset):
    """§11.3 precedence (review pass 1 decision 3): department > tenant > shared. A looser
    ``hr`` row LOOSENS for hr — the general row then judges only the other departments
    (here ``fin``: 1/2), not the tenant total 6/11 that includes hr. RED when the general
    row keeps counting a department that has its own row."""
    _threshold("M1", "week", 0.25, 1)                      # tenant, no department
    _threshold("M1", "week", 0.90, 1, department="hr")     # hr may cancel up to 90 %
    got = _breaches(_check())
    assert set(got) == {("M1", None)}, "hr (5/9 ≤ 90 %) must not breach"
    general = got[("M1", None)]
    assert (general["numerator"], general["denominator"]) == (1, 2), \
        "the general row must leave hr out (fin only), not count the tenant total 6/11"


def test_the_general_row_still_judges_departments_without_their_own(dataset):
    _threshold("M1", "week", 0.25, 1)
    _threshold("M1", "week", 0.99, 1, department="fin")
    got = _breaches(_check())
    assert set(got) == {("M1", None)}
    assert (got[("M1", None)]["numerator"], got[("M1", None)]["denominator"]) == (5, 9)


def test_unsupported_metric_period_is_reported(dataset):
    _threshold("M2", "document", 0.10, 1)
    assert {"kind": "not_supported", "metric": "M2", "period": "document",
            "department": None, "max_ratio": 0.1, "min_count": 1} in _check("document")


def test_unknown_period_is_refused():
    with kb_connection() as conn, pytest.raises(ValueError):
        fqm.check_thresholds(conn, TENANT, period="month", today=TODAY)


# ── API + department scoping ─────────────────────────────────────────────────


def _client(*roles: str, user: str = "q.user") -> TestClient:
    from services.api import routes_kb_quality
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    app = FastAPI()
    app.add_exception_handler(AppException, app_exception_handler)
    app.include_router(routes_kb_quality.router)
    app.dependency_overrides[current_principal] = lambda: principal(user, roles, TENANT)
    return TestClient(app, raise_server_exceptions=False)


def _member(user: str, slug: str, role: str = "kb.author") -> None:
    """The IdP grants ``user`` group ``kb/<slug>/<level>`` (ADR-0097, no AgentOS row)."""
    grant(user, slug, role)


def test_admin_reads_every_department(dataset):
    res = _client("platform.admin").get(f"/kb/quality/metrics?{WINDOW}")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["decided"] == 11 and body["M1"]["numerator"] == 6
    assert body["M8"]["documents"] == 2


def test_a_member_reads_only_their_department(dataset):
    _member("nv.hr", "hr")
    client = _client("kb.author", user="nv.hr")
    mine = client.get(f"/kb/quality/metrics?{WINDOW}").json()
    assert mine["decided"] == 9 and mine["M8"]["documents"] == 1
    assert client.get(f"/kb/quality/metrics?{WINDOW}&department=hr").json()["decided"] == 9
    denied = client.get(f"/kb/quality/metrics?{WINDOW}&department=fin")
    assert denied.status_code == 403
    assert denied.json()["detail"]["error"] == "FORBIDDEN_DEPARTMENT"
    docs = client.get(f"/kb/quality/metrics/documents?{WINDOW}&department=fin")
    assert docs.status_code == 403


def test_the_sso_departments_claim_scopes_a_role_holder_without_kb_groups(dataset):
    """Fallback (ADR-0097): role ``kb.author`` × ``departments: [hr]`` reads ``hr``."""
    from services.api import routes_kb_quality

    app = FastAPI()
    app.include_router(routes_kb_quality.router)
    app.dependency_overrides[current_principal] = lambda: principal(
        "sso.hr", ["kb.author"], TENANT, departments=["hr"])
    body = TestClient(app).get(f"/kb/quality/metrics?{WINDOW}").json()
    assert body["decided"] == 9 and body["M8"]["documents"] == 1


def test_a_non_member_sees_no_department_data(dataset):
    body = _client("kb.author", user="nobody").get(f"/kb/quality/metrics?{WINDOW}").json()
    assert body["decided"] == 0 and body["M1"]["value"] is None


def test_without_kb_read_the_surface_is_closed(dataset):
    res = _client().get(f"/kb/quality/metrics?{WINDOW}")
    assert res.status_code == 403 and "PERMISSION_DENIED" in res.text


def test_documents_endpoint_is_paged(dataset):
    res = _client("platform.admin").get(
        f"/kb/quality/metrics/documents?{WINDOW}&limit=1&offset=0")
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["total"], body["limit"], body["offset"]) == (2, 1, 0)
    assert body["items"][0]["document_id"] == dataset["a"]
    assert body["items"][0]["M8"] == {"numerator": 5, "denominator": 9, "value": 0.5556}


def test_filters_are_validated(dataset):
    client = _client("platform.admin")
    assert client.get("/kb/quality/metrics?source_kind=PDF").status_code == 422
    assert client.get("/kb/quality/metrics?department=Nhân-sự").status_code == 422
    bad = client.get("/kb/quality/metrics?since=2026-10-08T00:00:00Z"
                     "&until=2026-10-01T00:00:00Z")
    assert bad.status_code == 422
    assert client.get("/kb/quality/breaches?period=month").status_code == 422


def test_breaches_endpoint_checks_now_and_scopes_by_department(dataset):
    _threshold("M1", "week", 0.40, 2, department="fin")
    admin = _client("platform.admin").get("/kb/quality/breaches?period=week&today=2026-10-08")
    assert admin.status_code == 200, admin.text
    body = admin.json()
    assert (body["period"], body["today"]) == ("week", "2026-10-08")
    assert [(i["metric"], i["department"]) for i in body["items"]] == [("M1", "fin")]
    _member("nv.hr", "hr")
    hr = _client("kb.author", user="nv.hr").get(
        "/kb/quality/breaches?period=week&today=2026-10-08").json()
    assert hr["items"] == []
    doc = _client("platform.admin").get(
        "/kb/quality/breaches?period=document&today=2026-10-08").json()
    assert [i["scope"]["document_id"] for i in doc["items"]] == [dataset["a"]]
