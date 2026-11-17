"""R-26a — the unanswered backlog: filters + ``xlsx``/``csv`` export.

Triage #20: the "Câu chưa trả lời" tab could only be READ, so the worklist could
not be sent to the person who has to write the missing document. This covers the
endpoint that makes it an assignment — and the ways an export of
employee-typed text can go wrong:

* the route MOVED out of ``routes_kb_admin`` into ``routes_kb_unanswered``
  (same path, same permission, same envelope, same rows) — the move is pinned so
  a regression shows up here and not on the admin screen;
* each filter (business-day window, reason, category) actually NARROWS, and the
  window is evaluated on the Vietnamese business calendar, not the server's UTC
  day — the row seeded at ``06:00+07`` belongs to the 11th, not the 10th;
* the export returns exactly the rows the SAME filters select, in the same order
  (one predicate builder — a file that disagrees with the screen it came from is
  the silent-wrong rules.md §0 forbids);
* **formula injection**: ``question_redacted`` is text an employee typed into
  chat, so a question starting with ``= + - @`` / tab / CR must land as inert
  TEXT in both formats. openpyxl types a bare ``"=1+1"`` as a FORMULA
  (``data_type == 'f'``), which is precisely the vector;
* the export is BOUNDED and says so (422 + the matched count + the remedy)
  instead of silently truncating the BU's worklist;
* ``kb.admin`` only, and never another tenant's rows.

Runs against the per-test PostgreSQL clone (autouse isolation fixture), seeding
through the same pooled connection the routes use.
"""
from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient

from services.api import routes_kb_unanswered as backlog
from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.report_delivery.cell_safety import FORMULA_TRIGGERS

#: finance.lead → finance.tax_lead + finance.operator ⇒ kb.admin (authoring group).
ADMIN = "finance.lead"
#: finance.approver → kb.read only ⇒ 403 on a kb.admin route.
READER = "finance.approver"
#: builder.longchau → builder.finance (kb.admin) but chain ``long_chau`` ⇒ the
#: tenant boundary, asserted with a principal that HAS the permission.
OTHER_TENANT_ADMIN = "builder.longchau"
TENANT = "fptshop"
OTHER_TENANT = "long_chau"

EXPORT = "/kb/unanswered/export"
LIST = "/kb/unanswered"


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _admin_reads_hr(monkeypatch):
    """v2 R-37: the tab shows only the reader's departments (+ unclassified). The rows
    here are filed under ``hr`` (R-25), so ADMIN's token carries ``kb/hr/lead``; the
    department scope itself is pinned in ``test_kb_read_scope``."""
    from services.api import auth

    user = dict(auth.SEED_USERS[ADMIN])
    user["groups"] = [*user["groups"], "/kb/hr/lead"]
    monkeypatch.setitem(auth.SEED_USERS, ADMIN, user)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# ── seeding ──────────────────────────────────────────────────────────────────


def _seed_category(slug: str, label: str, *, tenant: str = TENANT) -> int:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
                "VALUES (%s, %s, %s, 'hr') RETURNING id",  # R-25: department required
                (tenant, slug, label),
            )
            row_id = int(cur.fetchone()["id"])
        conn.commit()
    return row_id


def _seed_unanswered(
    question: str, *, reason: str = "no_retrieval_hits", created_at: str = "2026-10-11 06:00:00+07",
    category_id: int | None = None, resolved: bool = False, tenant: str = TENANT,
    tier: str | None = "T2", top_score: float | None = 0.21,
) -> int:
    """One backlog row with an EXPLICIT ``created_at`` (``NOW()`` is the same value
    for every row inside one transaction, so the window tests need the real column)."""
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_unanswered (tenant_id, question_redacted, reason, "
                "  stopped_at_tier, top_score, category_id, created_at, resolved_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s::timestamptz, "
                "        CASE WHEN %s THEN NOW() ELSE NULL END) RETURNING id",
                (tenant, question, reason, tier, top_score, category_id, created_at,
                 resolved),
            )
            row_id = int(cur.fetchone()["id"])
        conn.commit()
    return row_id


def _xlsx_rows(body: bytes) -> list[list]:
    from openpyxl import load_workbook

    sheet = load_workbook(io.BytesIO(body)).active
    return [list(row) for row in sheet.iter_rows(values_only=True)]


def _xlsx_cells(body: bytes) -> list[list]:
    """Cells WITH their type — ``'f'`` is a live formula, which is the bug."""
    from openpyxl import load_workbook

    sheet = load_workbook(io.BytesIO(body)).active
    return [[(c.value, c.data_type) for c in row] for row in sheet.iter_rows()]


def _csv_rows(body: bytes) -> list[list[str]]:
    assert body.startswith(b"\xef\xbb\xbf"), "CSV phải có BOM UTF-8 để Excel đọc đúng tiếng Việt"
    return list(csv.reader(io.StringIO(body.decode("utf-8-sig"))))


# ── the move: same contract as the old routes_kb_admin route ─────────────────


def test_the_route_still_answers_on_the_same_path_with_the_same_envelope(client):
    row_id = _seed_unanswered("quy trình hoàn ứng công tác phí ra sao")

    body = client.get(LIST, headers=_hdr(ADMIN)).json()

    assert [r["id"] for r in body["unanswered"]] == [row_id]
    # The 7 fields the old route returned are all still there (the FE type
    # ``KbUnanswered`` reads exactly these).
    assert set(body["unanswered"][0]) >= {
        "id", "question_redacted", "reason", "stopped_at_tier", "top_score",
        "created_at", "resolved_at"}


@pytest.mark.parametrize("path", [LIST, EXPORT])
def test_each_path_is_registered_exactly_once_by_the_new_module(path):
    """Pins WHERE the route lives: the old handler must be GONE, not shadowed.

    ``app.py`` registers this module directly, so re-mounting it as a sub-router
    of ``routes_kb_admin`` (where the list used to live) would register the path
    TWICE: two entries in the OpenAPI schema, and a later divergence resolved
    silently by whichever was registered first. RED if either registration
    comes back.
    """
    from services.api import routes_kb_admin

    assert not any(getattr(r, "path", "") == path for r in routes_kb_admin.router.routes), \
        "routes_kb_admin vẫn còn mang /kb/unanswered (route cũ chưa gỡ, hoặc đã re-mount)"
    mounted = [r for r in app.routes if getattr(r, "path", "") == path]
    assert len(mounted) == 1, f"{path} bị đăng ký {len(mounted)} lần"
    assert mounted[0].endpoint.__module__ == backlog.__name__
    assert mounted[0].methods == {"GET"}


def test_resolved_rows_are_hidden_unless_asked_for(client):
    open_id = _seed_unanswered("câu còn mở")
    done_id = _seed_unanswered("câu đã xử lý", resolved=True)

    default = client.get(LIST, headers=_hdr(ADMIN)).json()
    everything = client.get(LIST, params={"include_resolved": True},
                            headers=_hdr(ADMIN)).json()

    assert [r["id"] for r in default["unanswered"]] == [open_id]
    assert {r["id"] for r in everything["unanswered"]} == {open_id, done_id}


@pytest.mark.parametrize("path", [LIST, EXPORT])
def test_the_backlog_is_kb_admin_only(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers=_hdr(READER)).status_code == 403


# ── filters ──────────────────────────────────────────────────────────────────


def test_the_date_window_is_the_vietnamese_business_day_not_the_utc_one(client):
    """``06:00+07`` on the 11th is ``23:00`` UTC on the 10th.

    Comparing the raw ``TIMESTAMPTZ`` against the server's day would file this
    row under the 10th, so an admin asking for "ngày 11" would be shown an empty
    list for a question that was asked that morning. RED if the
    ``AT TIME ZONE 'Asia/Ho_Chi_Minh'`` fold is removed.
    """
    morning = _seed_unanswered("hỏi sáng ngày 11", created_at="2026-10-11 06:00:00+07")
    _seed_unanswered("hỏi ngày 09", created_at="2026-10-09 10:00:00+07")

    on_the_11th = client.get(LIST, params={"date_from": "2026-10-11", "date_to": "2026-10-11"},
                             headers=_hdr(ADMIN)).json()
    on_the_10th = client.get(LIST, params={"date_from": "2026-10-10", "date_to": "2026-10-10"},
                             headers=_hdr(ADMIN)).json()

    assert [r["id"] for r in on_the_11th["unanswered"]] == [morning]
    assert on_the_10th["unanswered"] == []


def test_both_window_bounds_are_inclusive(client):
    first = _seed_unanswered("ngày 09", created_at="2026-10-09 09:00:00+07")
    last = _seed_unanswered("ngày 11", created_at="2026-10-11 09:00:00+07")
    _seed_unanswered("ngày 12", created_at="2026-10-12 09:00:00+07")

    body = client.get(LIST, params={"date_from": "2026-10-09", "date_to": "2026-10-11"},
                      headers=_hdr(ADMIN)).json()

    assert {r["id"] for r in body["unanswered"]} == {first, last}


def test_filtering_by_reason_and_by_category_narrows_the_list(client):
    policy = _seed_category("hr-policy-test", "Chính sách nhân sự")
    other = _seed_category("finance-test", "Tài chính")
    wanted = _seed_unanswered("a", reason="no_retrieval_hits", category_id=policy)
    _seed_unanswered("b", reason="router_out_of_scope", category_id=policy)
    _seed_unanswered("c", reason="no_retrieval_hits", category_id=other)

    by_reason = client.get(LIST, params={"reason": "no_retrieval_hits"},
                           headers=_hdr(ADMIN)).json()
    by_category = client.get(LIST, params={"category_id": policy},
                             headers=_hdr(ADMIN)).json()
    both = client.get(LIST, params={"reason": "no_retrieval_hits", "category_id": policy},
                      headers=_hdr(ADMIN)).json()

    assert len(by_reason["unanswered"]) == 2 and len(by_category["unanswered"]) == 2
    assert [r["id"] for r in both["unanswered"]] == [wanted], "các bộ lọc phải kết hợp AND"
    assert both["total"] == 1, "total phải đếm theo CÙNG bộ lọc với trang"


def test_the_category_label_is_resolved_on_the_row(client):
    policy = _seed_category("hr-policy-test", "Chính sách nhân sự")
    _seed_unanswered("a", category_id=policy)
    _seed_unanswered("b", category_id=None)

    rows = {r["question_redacted"]: r for r in
            client.get(LIST, headers=_hdr(ADMIN)).json()["unanswered"]}

    assert rows["a"]["category_id"] == policy
    assert rows["a"]["category_label"] == "Chính sách nhân sự"
    # Unfiled rows stay in the list with a null label — they are exactly the ones
    # nobody has triaged yet, so hiding them would hide the newest work.
    assert rows["b"]["category_id"] is None and rows["b"]["category_label"] is None


def test_the_reason_vocabulary_comes_from_the_data(client):
    """The screen's reason dropdown must not be a second copy of the code's list.

    ``kb_unanswered.reason`` has no DB CHECK and the codes are spread across the
    cascade modules, so a hardcoded FE/API list drifts the day a tier adds one.
    """
    _seed_unanswered("a", reason="no_retrieval_hits")
    _seed_unanswered("b", reason="router_out_of_scope")
    _seed_unanswered("c", reason="no_retrieval_hits")

    assert client.get(LIST, headers=_hdr(ADMIN)).json()["reasons"] == [
        "no_retrieval_hits", "router_out_of_scope"]


@pytest.mark.parametrize("params", [
    {"date_from": "11/10/2026"}, {"date_to": "not-a-date"},
    {"date_from": "2026-10-11", "date_to": "2026-10-09"},
])
def test_a_bad_or_inverted_window_is_422_not_an_unfiltered_list(client, params):
    _seed_unanswered("a")

    for path in (LIST, EXPORT):
        res = client.get(path, params=params, headers=_hdr(ADMIN))
        assert res.status_code == 422, f"{path} {params} phải bị từ chối"


def test_an_over_long_reason_is_rejected(client):
    res = client.get(LIST, params={"reason": "x" * (backlog.REASON_MAX_CHARS + 1)},
                     headers=_hdr(ADMIN))

    assert res.status_code == 422
    assert "reason" in res.json()["detail"]["fields"]


# ── export: the file matches the screen ──────────────────────────────────────


@pytest.mark.parametrize("fmt", backlog.EXPORT_FORMATS)
def test_the_export_carries_the_same_rows_in_the_same_order_as_the_list(client, fmt):
    policy = _seed_category("hr-policy-test", "Chính sách nhân sự")
    _seed_unanswered("câu cũ", created_at="2026-10-09 09:00:00+07", category_id=policy)
    _seed_unanswered("câu mới", created_at="2026-10-11 09:00:00+07", category_id=policy)
    _seed_unanswered("ngoài bộ lọc", reason="router_out_of_scope")

    params = {"reason": "no_retrieval_hits"}
    listed = client.get(LIST, params=params, headers=_hdr(ADMIN)).json()["unanswered"]
    res = client.get(EXPORT, params={**params, "format": fmt}, headers=_hdr(ADMIN))

    assert res.status_code == 200
    rows = _xlsx_rows(res.content) if fmt == "xlsx" else _csv_rows(res.content)
    header, *data = rows
    assert header[0] == "ID" and "Câu hỏi" in header[1]
    assert [str(r[0]) for r in data] == [str(r["id"]) for r in listed]
    assert [r[1] for r in data] == ["câu mới", "câu cũ"], "thứ tự mới-nhất-trước bị đổi"
    assert [r[5] for r in data] == ["Chính sách nhân sự"] * 2


@pytest.mark.parametrize("fmt,media", [
    ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ("csv", "text/csv; charset=utf-8"),
])
def test_the_export_is_a_dated_ascii_attachment(client, fmt, media):
    _seed_unanswered("a")

    res = client.get(EXPORT, params={"format": fmt}, headers=_hdr(ADMIN))

    assert res.headers["content-type"] == media
    disposition = res.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="kb-unanswered-')
    assert disposition.endswith(f'.{fmt}"')
    # No caller input reaches the header ⇒ it cannot be injected; ASCII-only.
    assert disposition.isascii() and "\r" not in disposition and "\n" not in disposition


def test_an_unknown_format_is_rejected_with_the_allowed_list(client):
    res = client.get(EXPORT, params={"format": "pdf"}, headers=_hdr(ADMIN))

    assert res.status_code == 422
    assert "xlsx" in res.json()["detail"]["fields"]["format"]


def test_a_page_size_cannot_shrink_the_exported_worklist(client):
    """``?limit=`` is the SCREEN's page size and is not a parameter of the export.

    If it were forwarded, a tab rendering 1 row per page would hand the BU a file
    with 1 row and no indication that the rest exists — a silently truncated
    assignment. The export's only bound is ``EXPORT_MAX_ROWS``, which fails loud.
    """
    for i in range(3):
        _seed_unanswered(f"câu {i}")

    rows = _csv_rows(client.get(EXPORT, params={"format": "csv", "limit": 1},
                                headers=_hdr(ADMIN)).content)

    assert len(rows) == 4, "export bị cắt theo ?limit= của màn hình"


def test_the_export_timestamps_are_business_local_text(client):
    """openpyxl cannot write a tz-aware ``datetime`` at all, so rendering the
    column as business-local TEXT is a correctness requirement, not formatting."""
    _seed_unanswered("a", created_at="2026-10-11 06:00:00+07")

    rows = _xlsx_rows(client.get(EXPORT, params={"format": "xlsx"},
                                 headers=_hdr(ADMIN)).content)

    assert rows[1][6] == "2026-10-11 06:00"


# ── export: formula injection (the security case) ────────────────────────────

#: One question per OWASP trigger, as an employee could have typed it into chat.
INJECTIONS = [
    '=1+1',
    '=cmd|\' /C calc\'!A0',
    '+1+1',
    '-2+3',
    '@SUM(A1:A9)',
    '\tnghỉ phép',
    '\rnghỉ phép',
]


def test_xlsx_never_ships_a_live_formula_cell(client):
    for question in INJECTIONS:
        _seed_unanswered(question)

    body = client.get(EXPORT, params={"format": "xlsx"}, headers=_hdr(ADMIN)).content
    cells = _xlsx_cells(body)

    types = {t for row in cells[1:] for _, t in row}
    assert "f" not in types, "có ô được Excel coi là CÔNG THỨC (CSV/DDE injection)"
    questions = {str(row[1][0]) for row in cells[1:]}
    assert questions == {f"'{q}" for q in INJECTIONS}, "ô chưa được prefix dấu nháy"


def test_csv_never_ships_a_live_formula_cell(client):
    for question in INJECTIONS:
        _seed_unanswered(question)

    rows = _csv_rows(client.get(EXPORT, params={"format": "csv"},
                                headers=_hdr(ADMIN)).content)

    assert {r[1] for r in rows[1:]} == {f"'{q}" for q in INJECTIONS}
    assert not any(r[1][:1] in FORMULA_TRIGGERS for r in rows[1:])


def test_a_trigger_in_any_other_text_column_is_neutralised_too(client):
    """The question is not the only untrusted string: a category LABEL is typed by
    an admin, and ``reason``/``stopped_at_tier`` are codes a future tier could
    change. The guard is applied per CELL, not per column."""
    category = _seed_category("x-test", "=HYPERLINK(\"http://evil\")")
    _seed_unanswered("bình thường", reason="-weird", tier="@tier", category_id=category)

    cells = _xlsx_cells(client.get(EXPORT, params={"format": "xlsx"},
                                   headers=_hdr(ADMIN)).content)
    row = cells[1]

    assert [t for _, t in row].count("f") == 0
    assert row[2][0] == "'-weird" and row[3][0] == "'@tier"
    assert row[5][0] == "'=HYPERLINK(\"http://evil\")"


def test_numbers_stay_numbers_so_the_bu_can_sort_on_them(client):
    _seed_unanswered("bình thường", top_score=0.42)

    row = _xlsx_cells(client.get(EXPORT, params={"format": "xlsx"},
                                 headers=_hdr(ADMIN)).content)[1]

    assert row[0][1] == "n" and isinstance(row[0][0], int)          # ID
    assert row[4][1] == "n" and row[4][0] == pytest.approx(0.42)    # điểm căn cứ


def test_a_control_character_does_not_break_the_workbook(client):
    """openpyxl REFUSES to write C0 controls (``IllegalCharacterError``). One odd
    byte pasted into chat must not 500 the whole export, so they are stripped."""
    _seed_unanswered("xin\x01 chào\x0b bạn")

    res = client.get(EXPORT, params={"format": "xlsx"}, headers=_hdr(ADMIN))

    assert res.status_code == 200
    assert _xlsx_rows(res.content)[1][1] == "xin chào bạn"


# ── export: bounded, fail-loud ───────────────────────────────────────────────


def test_an_over_large_export_fails_loud_instead_of_truncating(client, monkeypatch):
    monkeypatch.setattr(backlog, "EXPORT_MAX_ROWS", 2)
    for i in range(3):
        _seed_unanswered(f"câu {i}")

    res = client.get(EXPORT, params={"format": "csv"}, headers=_hdr(ADMIN))

    assert res.status_code == 422
    detail = res.json()["detail"]
    assert detail["error"] == "BACKLOG_EXPORT_TOO_LARGE"
    assert detail["total"] == 3 and detail["max_rows"] == 2
    # The remedy has to be IN the message: the admin must know what to do next.
    assert "date_from" in detail["message_vi"]


def test_an_export_inside_the_cap_still_works(client, monkeypatch):
    monkeypatch.setattr(backlog, "EXPORT_MAX_ROWS", 2)
    for i in range(2):
        _seed_unanswered(f"câu {i}")

    res = client.get(EXPORT, params={"format": "csv"}, headers=_hdr(ADMIN))

    assert res.status_code == 200 and len(_csv_rows(res.content)) == 3  # header + 2


def test_an_empty_backlog_exports_a_header_only_file(client):
    for fmt in backlog.EXPORT_FORMATS:
        res = client.get(EXPORT, params={"format": fmt}, headers=_hdr(ADMIN))
        rows = _xlsx_rows(res.content) if fmt == "xlsx" else _csv_rows(res.content)
        assert len(rows) == 1 and rows[0][0] == "ID", f"{fmt}: thiếu dòng tiêu đề"


# ── tenant isolation ─────────────────────────────────────────────────────────


def test_another_tenants_backlog_is_neither_listed_nor_exported(client):
    mine = _seed_unanswered("câu của fptshop", tenant=TENANT)
    _seed_unanswered("câu của long chau", tenant=OTHER_TENANT)

    listed = client.get(LIST, headers=_hdr(ADMIN)).json()
    exported = _csv_rows(client.get(EXPORT, params={"format": "csv"},
                                    headers=_hdr(ADMIN)).content)
    theirs = client.get(LIST, headers=_hdr(OTHER_TENANT_ADMIN)).json()

    assert [r["id"] for r in listed["unanswered"]] == [mine]
    assert [r[1] for r in exported[1:]] == ["câu của fptshop"]
    # The other tenant's admin HAS kb.admin and still sees only their own row.
    assert [r["question_redacted"] for r in theirs["unanswered"]] == ["câu của long chau"]
