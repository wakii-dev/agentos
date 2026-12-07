"""Spec kb-faq-excel-import (#2736) T-2 / T-3: bulk FAQ import into ONE document.

Runs on the per-test PostgreSQL clone, through the REAL HTTP surface (``routes_kb_faq``
with its lifecycle sub-router, which mounts ``routes_kb_faq_import``) and the REAL single
add (``_kb_faq_db.create_manual``) the import loops over. Each block is red when its rule
is removed:

* **R-2** the template: 4 headers read back by ``csv_io``, an ASCII download name.
* **R-3** preview: one line per reason, exact action/reason per line, and NOTHING written.
* **R-4** apply: valid lines ⇒ FAQ; a fault on the 3rd write ⇒ 0 FAQ + the line; apply
  re-validates the FILE (a preview is never trusted).
* **R-5** every imported FAQ waits (Chờ duyệt), the final stage's importer included;
  the single add of the final stage still publishes (``test_kb_faq_governance``).
* **R-6** document-level refusals in the FAQ envelope (admin, department, document).
* **R-7** file-level refusals (301 rows, ``.xls``) and a basename-only file name.
* **R-8** each FAQ's first revision names the file and the line.
"""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import current_principal
from services.runtime.knowledge import faq_store

from ._isolated_app import isolated_app
from ._kb_identity import fake_idp, principal  # noqa: F401 - autouse fixture
from .test_kb_faq_approval import TENANT, _chain, _faq, seeded  # noqa: F401 - fixture

AUTHOR, LEAD, ADMIN = "kb.author", "kb.lead", "platform.admin"
GOOD = "Nhân viên được nghỉ 12 ngày phép mỗi năm."
GOOD_2 = "Nhân viên gửi đơn trước 3 ngày làm việc cho quản lý trực tiếp."
BAD = "Nhân viên được nghỉ 99 ngày phép mỗi năm."
HEADERS = ["Câu hỏi*", "Đáp án*", "Mục nguồn", "Cách hỏi khác"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ── helpers ──────────────────────────────────────────────────────────────────


def _client(*roles: str, user: str = "", departments: tuple[str, ...] = ("hr",)) -> TestClient:
    from services.api import routes_kb_faq

    app = isolated_app(routes_kb_faq.router)
    name = user or f"t.{roles[0]}"
    app.dependency_overrides[current_principal] = lambda: principal(
        name, roles, TENANT, departments=departments)
    return TestClient(app, raise_server_exceptions=False)


def _xlsx(rows: list[list], headers: list[str] = HEADERS) -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


def _import(client: TestClient, document_id: int, data: bytes, *, dry_run: bool = True,
            name: str = "faq-nghi-phep.xlsx"):
    return client.post("/kb/faq/import",
                       data={"document_id": str(document_id),
                             "dry_run": "true" if dry_run else "false"},
                       files={"file": (name, data, XLSX)})


def _error(res) -> str:
    return res.json()["detail"]["error"]


def _sql(sql: str, params: tuple = ()) -> None:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        conn.commit()


def _count(document_id: int) -> int:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_faq WHERE tenant_id = %s "
                    "AND source_document_id = %s", (TENANT, int(document_id)))
        return int(cur.fetchone()["n"])


def _section_path(document_id: int, needle: str) -> str:
    """The stored path of the section whose text contains ``needle``."""
    from services.runtime.knowledge.faq_gate import load_document, load_sections

    with kb_connection() as conn:
        doc = load_document(conn, TENANT, document_id)
        sections = load_sections(conn, TENANT, document_id, doc["content"])
    path = next(s["section_path"] for s in sections.values() if needle in s["text"])
    assert path, "the seeded document must have a structured section"
    return str(path)


def _by_line(res) -> dict[int, dict]:
    return {row["line"]: row for row in res.json()["rows"]}


# ── R-2 · the template ───────────────────────────────────────────────────────


def test_the_template_round_trips_through_csv_io():
    from services.runtime.csv_io import read_excel_robust

    res = _client(AUTHOR).get("/kb/faq/import-template")
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith(XLSX)
    assert res.headers["content-disposition"] == \
        'attachment; filename="faq-import-template.xlsx"'
    grid = read_excel_robust(res.content, dtype=str, header=None)
    assert [str(c) for c in grid.iloc[0].tolist()] == HEADERS
    # The data sheet holds the header ONLY (the example sits on the guide sheet), so an
    # untouched template can never import its example as a real FAQ.
    from services.api._kb_faq_import import ImportFileError, parse_file

    with pytest.raises(ImportFileError):
        parse_file(res.content, "faq-import-template.xlsx")


def test_the_template_needs_the_faq_edit_permission():
    # finance.approver holds kb.read only (test_kb_faq_routes.READER) ⇒ no kb.faq.edit.
    res = _client("finance.approver").get("/kb/faq/import-template")
    assert res.status_code == 403 and _error(res) == "FORBIDDEN_FAQ_EDIT"


# ── R-3 · preview: one reason per line, nothing written ──────────────────────


def test_preview_names_every_reason_and_writes_nothing(seeded):
    document_id = seeded["document_id"]
    existing = _faq(seeded["faq_ids"][0])["question"]
    article = _section_path(document_id, "12 ngày")
    rows = [
        ["Mỗi năm được nghỉ bao nhiêu ngày phép?", GOOD, "", "nghỉ phép năm; phép năm"],  # 2
        ["", GOOD, "", ""],                                                                # 3
        ["Thiếu đáp án?", "", "", ""],                                                     # 4
        ["Q" * 1001, GOOD, "", ""],                                                        # 5
        ["Nhiều cách hỏi?", GOOD, "", ";".join(f"cách {i}" for i in range(11))],          # 6
        ["Mục không có?", GOOD, "Điều 99", ""],                                            # 7
        ["Số sai?", BAD, article, ""],                                                     # 8
        [existing, GOOD, "", ""],                                                          # 9
        ["Mỗi năm được nghỉ bao nhiêu ngày phép?", GOOD, "", ""],                         # 10
        [None, None, None, None],                                                          # 11 blank
        ["Đơn phép gửi trước mấy ngày?", GOOD_2, "", ""],                                  # 12
    ]
    before = _count(document_id)
    res = _import(_client(AUTHOR), document_id, _xlsx(rows))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["dry_run"] is True and body["applied"] is None
    assert body["document_id"] == document_id and body["filename"] == "faq-nghi-phep.xlsx"
    got = {line: (r["action"], r["reason"]) for line, r in _by_line(res).items()}
    assert got == {
        2: ("new", None), 3: ("error", "missing_question"), 4: ("error", "missing_answer"),
        5: ("error", "too_long"), 6: ("error", "too_many_paraphrases"),
        7: ("error", "section_not_found"), 8: ("error", "grounding_blocked"),
        9: ("skip", "duplicate_existing"), 10: ("skip", "duplicate_in_file"),
        12: ("new", None),
    }, got
    lines = _by_line(res)
    assert "99" in lines[8]["detail"] and "Mục nguồn" in lines[8]["detail"]
    assert lines[8]["section_path"] == article
    assert len(lines[5]["question"]) == 120
    assert all(r["warnings"] == [] and r["faq_id"] is None for r in body["rows"])
    assert body["summary"] == {"total": 10, "new": 2, "skip": 2, "error": 6, "warning": 0}
    assert _count(document_id) == before, "a preview never writes"


def test_a_section_matches_by_the_end_of_its_path(seeded):
    document_id = seeded["document_id"]
    full = _section_path(document_id, "12 ngày")
    last = full.split("›")[-1].strip()
    res = _import(_client(AUTHOR), document_id, _xlsx([
        ["Nghỉ mấy ngày?", GOOD, last.lower(), ""],
        ["Nghỉ mấy ngày 2?", GOOD, full.replace("›", ">"), ""]]))
    assert res.status_code == 200, res.text
    assert [(r["action"], r["section_path"]) for r in res.json()["rows"]] == \
        [("new", full), ("new", full)]


# ── R-4 · apply in one transaction ───────────────────────────────────────────


def _three_rows() -> bytes:
    return _xlsx([["Mỗi năm nghỉ mấy ngày?", GOOD, "", "phép năm"],
                  ["Đơn phép gửi trước mấy ngày?", GOOD_2, "", ""],
                  ["Thời hạn nộp đơn nghỉ phép?", GOOD_2, "", ""]])


def test_apply_creates_one_waiting_faq_per_valid_line(seeded):
    document_id = seeded["document_id"]
    before = _count(document_id)
    res = _import(_client(AUTHOR), document_id, _three_rows(), dry_run=False)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["dry_run"] is False and body["applied"]["created"] == 3
    ids = body["applied"]["faq_ids"]
    assert [r["faq_id"] for r in body["rows"]] == ids and len(set(ids)) == 3
    assert _count(document_id) == before + 3
    row = _faq(ids[0])
    assert row["paraphrases"] == ["phép năm"] and row["origin"] == "manual"


def test_a_fault_on_the_third_write_rolls_back_the_whole_file(seeded, monkeypatch):
    document_id = seeded["document_id"]
    real, calls = faq_store.insert_faq, []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("injected fault")
        return real(*args, **kwargs)

    monkeypatch.setattr(faq_store, "insert_faq", flaky)
    before = _count(document_id)
    res = _import(_client(AUTHOR), document_id, _three_rows(), dry_run=False)
    assert res.status_code == 422, res.text
    detail = res.json()["detail"]
    assert detail["error"] == "FAQ_IMPORT_ROW_REFUSED" and detail["line"] == 4
    assert detail["reason"] == "write_failed" and detail["message_vi"]
    assert _count(document_id) == before, "no FAQ survives a refused file"
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_faq_revision WHERE tenant_id = %s "
                    "AND note LIKE %s", (TENANT, "nhập từ tệp%"))
        assert int(cur.fetchone()["n"]) == 0


def test_apply_revalidates_the_file_instead_of_trusting_the_preview(seeded):
    document_id = seeded["document_id"]
    data = _xlsx([["Đơn phép gửi trước mấy ngày?", GOOD_2, "", ""],
                  ["Mỗi năm nghỉ mấy ngày?", GOOD, "", ""]])
    client = _client(AUTHOR)
    preview = _import(client, document_id, data)
    assert preview.json()["summary"]["new"] == 2
    # Since the preview, someone added the first question by hand.
    added = client.post("/kb/faq", json={"question": "Đơn phép gửi trước mấy ngày?",
                                         "answer": GOOD_2, "source_document_id": document_id})
    assert added.status_code == 200, added.text
    res = _import(client, document_id, data, dry_run=False)
    assert res.status_code == 200, res.text
    lines = _by_line(res)
    assert (lines[2]["action"], lines[2]["reason"]) == ("skip", "duplicate_existing")
    assert res.json()["applied"]["created"] == 1


def test_apply_with_nothing_new_is_refused(seeded):
    res = _import(_client(AUTHOR), seeded["document_id"],
                  _xlsx([["Số sai?", BAD, "", ""]]), dry_run=False)
    assert res.status_code == 422, res.text
    assert _error(res) == "FAQ_IMPORT_NOTHING_TO_APPLY"


def test_two_concurrent_confirms_of_one_document_write_once(seeded, monkeypatch):
    """Review MR !1090: confirm A holds its transaction open after its first write while
    confirm B of the SAME file runs. Without the per-document lock B passes the duplicate
    check (A's rows are uncommitted) and the file lands twice."""
    import threading

    from services.api import _kb_faq_db as faqdb
    from services.api import _kb_faq_import as importer

    from ._kb_faq_support import as_hr

    document_id, data = seeded["document_id"], _three_rows()
    real, a_wrote, release = faqdb.create_manual, threading.Event(), threading.Event()

    def paused(*args, **kwargs):
        made = real(*args, **kwargs)
        if threading.current_thread().name == "confirm-a" and not a_wrote.is_set():
            a_wrote.set()
            release.wait(30)
        return made

    monkeypatch.setattr(faqdb, "create_manual", paused)
    results: dict[str, object] = {}

    def confirm(label: str) -> None:
        try:
            with kb_connection() as conn:
                results[label] = importer.apply_plan(
                    conn, TENANT, document_id, data, "faq.xlsx", actor=f"t.{label}",
                    roles=as_hr(AUTHOR))
        except Exception as exc:  # noqa: BLE001 — the outcome IS the assertion
            results[label] = exc

    before = _count(document_id)
    a = threading.Thread(target=confirm, args=("a",), name="confirm-a")
    a.start()
    assert a_wrote.wait(30), "confirm A never wrote"
    b = threading.Thread(target=confirm, args=("b",), name="confirm-b")
    b.start()
    b.join(3)   # with the lock B is still waiting on A's transaction here
    release.set()
    a.join(30)
    b.join(30)
    assert results["a"]["applied"]["created"] == 3, results["a"]
    assert isinstance(results["b"], importer.NothingToApplyError), results["b"]
    assert _count(document_id) == before + 3, "the file landed twice"


# ── R-5 · imported FAQ always wait ───────────────────────────────────────────


def test_an_author_import_waits_at_the_next_stage(seeded):
    res = _import(_client(AUTHOR), seeded["document_id"], _three_rows(), dry_run=False)
    assert res.status_code == 200, res.text
    for faq_id in res.json()["applied"]["faq_ids"]:
        row = _faq(faq_id)
        assert (row["status"], row["approval_stage_id"]) == ("candidate", _chain()[1].id)


def test_a_final_stage_import_still_waits_at_the_final_stage(seeded):
    res = _import(_client(LEAD), seeded["document_id"], _three_rows(), dry_run=False)
    assert res.status_code == 200, res.text
    for faq_id in res.json()["applied"]["faq_ids"]:
        row = _faq(faq_id)
        assert row["status"] == "candidate" != "published"
        assert row["approval_stage_id"] == _chain()[-1].id


def test_without_a_chain_an_import_still_waits(seeded):
    """A tenant with no chain publishes a single add at once; an import never does."""
    from ._kb_faq_support import no_chain

    from services.runtime.knowledge import faq_approval

    no_chain(TENANT)
    with kb_connection() as conn:
        category = faq_approval.category_of_document(conn, seeded["document_id"])
        assert faq_approval.resolve_chain(conn, TENANT, category_id=category).stages == ()
    res = _import(_client(LEAD), seeded["document_id"], _three_rows(), dry_run=False)
    assert res.status_code == 200, res.text
    for faq_id in res.json()["applied"]["faq_ids"]:
        row = _faq(faq_id)
        assert (row["status"], row["approval_stage_id"]) == ("candidate", None)


# ── R-6 · document-level refusals, the FAQ envelope ──────────────────────────


def test_platform_admin_is_read_only_for_the_import(seeded):
    res = _import(_client(ADMIN), seeded["document_id"], _three_rows())
    assert res.status_code == 403, res.text
    assert _error(res) == "ADMIN_READ_ONLY"


def test_a_lead_of_another_department_cannot_import(seeded):
    res = _import(_client(LEAD, user="fin.x", departments=("finance",)),
                  seeded["document_id"], _three_rows())
    assert res.status_code == 403, res.text
    assert _error(res) == "FORBIDDEN_DEPARTMENT"


def test_a_removed_document_takes_no_import(seeded):
    _sql("UPDATE kb_document SET status = 'ready', lifecycle_status = 'removed' "
         "WHERE id = %s", (seeded["document_id"],))
    res = _import(_client(LEAD), seeded["document_id"], _three_rows())
    assert res.status_code == 409, res.text
    assert _error(res) == "DOCUMENT_NOT_ELIGIBLE"


def test_an_unknown_document_is_a_validation_error(seeded):
    res = _import(_client(AUTHOR), 987654321, _three_rows())
    assert res.status_code == 422, res.text
    assert _error(res) == "VALIDATION_ERROR"


# ── R-7 · file-level refusals ────────────────────────────────────────────────


def test_more_than_300_rows_is_refused(seeded):
    rows = [[f"Câu hỏi {i}?", GOOD, "", ""] for i in range(301)]
    res = _import(_client(AUTHOR), seeded["document_id"], _xlsx(rows))
    assert res.status_code == 422, res.text
    detail = res.json()["detail"]
    assert detail["error"] == "FAQ_IMPORT_FILE_INVALID" and "300" in detail["detail"]


def test_an_oversize_file_is_the_import_file_error(seeded):
    from services.api._kb_faq_import import MAX_IMPORT_BYTES

    res = _import(_client(AUTHOR), seeded["document_id"], b"x" * (MAX_IMPORT_BYTES + 1))
    assert res.status_code == 422, res.text
    assert _error(res) == "FAQ_IMPORT_FILE_INVALID"
    # Review MR !1090 lượt 3: the bounded read's 413 path names the limit in MB (the ONE
    # formatter, `_upload_read.size_text`) plus what to do — never a byte count.
    message = res.json()["detail"]["message_vi"]
    assert "vượt giới hạn 2 MB" in message and "tách thành nhiều tệp nhỏ hơn" in message
    assert "byte" not in message and str(MAX_IMPORT_BYTES) not in message


def test_the_parse_path_names_file_size_and_limit_in_mb():
    """Review MR !1090 lượt 3, the `parse_file` path (bytes already read): the file's
    size rounded UP, the limit DOWN, through `size_text` — "2,1 MB" over "2 MB"."""
    from services.api._kb_faq_import import MAX_IMPORT_BYTES, ImportFileError, parse_file

    with pytest.raises(ImportFileError) as exc:
        parse_file(b"x" * (MAX_IMPORT_BYTES + 1), "faq.csv")
    text = str(exc.value)
    assert text.startswith("tệp 2,1 MB vượt giới hạn 2 MB"), text
    assert "tách thành nhiều tệp nhỏ hơn hoặc thử lại với tệp khác" in text
    assert "byte" not in text and str(MAX_IMPORT_BYTES) not in text


def _blank_then_data(blank: int, rows: int) -> bytes:
    """A sheet whose data sits below ``blank`` FORMATTED empty rows (what Excel keeps
    after a user clears a long range)."""
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(HEADERS)
    for r in range(2, blank + 2):
        sheet.cell(row=r, column=1).number_format = "@"
        sheet.cell(row=r, column=1).value = ""
    for i in range(rows):
        sheet.cell(row=blank + 2 + i, column=1, value=f"Câu hỏi {i}?")
        sheet.cell(row=blank + 2 + i, column=2, value=GOOD)
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize("blank,rows", [(1490, 20), (1600, 5)])
def test_a_sheet_past_the_read_cap_is_refused_not_cut(blank, rows):
    """Review MR !1090: past the read cap the sheet was CUT silently (9 of 20 rows read,
    or "no data row"). It must be one file error naming the blank rows."""
    from services.api._kb_faq_import import ImportFileError, parse_file

    with pytest.raises(ImportFileError, match="dòng trống"):
        parse_file(_blank_then_data(blank, rows), "faq.xlsx")
    # Below the cap the same layout still reads every data row.
    assert len(parse_file(_blank_then_data(50, rows), "faq.xlsx")) == rows


@pytest.mark.parametrize("name", ["faq.xls", "faq.txt"])
def test_only_xlsx_and_csv_are_accepted(seeded, name):
    res = _import(_client(AUTHOR), seeded["document_id"], _three_rows(), name=name)
    assert res.status_code == 422, res.text
    assert _error(res) == "FAQ_IMPORT_FILE_INVALID"


def test_a_missing_required_column_is_a_file_error(seeded):
    res = _import(_client(AUTHOR), seeded["document_id"],
                  _xlsx([["Q?"]], headers=["Câu hỏi*", "Ghi chú"]))
    assert res.status_code == 422 and _error(res) == "FAQ_IMPORT_FILE_INVALID"


def test_the_file_name_is_reduced_to_its_basename(seeded):
    res = _import(_client(AUTHOR), seeded["document_id"], _three_rows(), name="../x.xlsx")
    assert res.status_code == 200, res.text
    assert res.json()["filename"] == "x.xlsx"


def test_a_csv_file_is_read_the_same_way(seeded):
    data = ("Câu hỏi*,Đáp án*,Mục nguồn,Cách hỏi khác\n"
            f"Mỗi năm nghỉ mấy ngày?,{GOOD},,\n").encode("utf-8")
    res = _import(_client(AUTHOR), seeded["document_id"], data, name="faq.csv")
    assert res.status_code == 200, res.text
    assert [(r["line"], r["action"]) for r in res.json()["rows"]] == [(2, "new")]


# ── R-8 · audit: the revision names the file and the line ────────────────────


def test_each_revision_names_the_file_and_the_line(seeded):
    res = _import(_client(AUTHOR), seeded["document_id"], _three_rows(), dry_run=False,
                  name="faq-nghi-phep.xlsx")
    assert res.status_code == 200, res.text
    for row in res.json()["rows"]:
        with kb_connection() as conn:
            notes = [r["note"] for r in faq_store.list_revisions(conn, TENANT, row["faq_id"])]
        assert f"nhập từ tệp faq-nghi-phep.xlsx, dòng {row['line']}" in notes, notes
