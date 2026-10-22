"""kb_shorthand: bulk import (R-18), import conflict policy (R-24, B Q23 = (a)) and
dictionary search (R-24) - split from test_kb_shorthand.py for the 800-LOC test budget."""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.runtime.ai import kb_query_norm, kb_shorthand_store as store
from services.runtime.ai.kb_query_norm import SHORTHAND, SYNONYMS, normalize_query
from services.runtime.migrations import kb_shorthand as migration

from ._kb_shorthand_fixtures import (  # noqa: F401 - fixtures are collected by name
    ADMIN, LEAVE_DOC, OTHER_TENANT, READER, TENANT, _fresh_dictionary_cache, _hdr,
    _ingest, _log_unanswered, _put, _rows, client,
)


# ── R-18: bulk import from a file ────────────────────────────────────────────


class TestImport:
    """The dictionary arrives as a spreadsheet (#2). Red-when-removed: read the
    bytes with a second ``pd.read_csv`` instead of ``csv_io`` and the XLSX/UTF-16
    cases diverge; write row-by-row instead of one batch and
    ``…writes_nothing_when_a_row_is_invalid`` leaves half a dictionary behind;
    classify without reading the table and ``…preview_tells_new_from_overwrite``
    stops warning the admin that a live expansion is about to change."""

    @staticmethod
    def _csv(rows: list[tuple], *, header=("Thuật ngữ", "Nghĩa đầy đủ", "Loại")) -> bytes:
        lines = [",".join(header)] + [",".join(str(c) for c in r) for r in rows]
        return ("\n".join(lines) + "\n").encode("utf-8")

    @staticmethod
    def _xlsx(records: list[dict]) -> bytes:
        import io

        import pandas as pd

        buf = io.BytesIO()
        pd.DataFrame(records).to_excel(buf, index=False)
        return buf.getvalue()

    @staticmethod
    def _post(client, data: bytes, *, name="tu-dien.csv", dry_run=None,
              user=ADMIN):
        import io

        form = {} if dry_run is None else {"dry_run": str(dry_run).lower()}
        return client.post(
            "/kb/shorthand/import", headers=_hdr(user),
            files={"file": (name, io.BytesIO(data), "text/csv")}, data=form)

    def test_requires_kb_admin(self, client):
        body = self._csv([("ctv", "cộng tác viên", "viết tắt")])
        assert self._post(client, body, user=READER).status_code == 403
        assert _rows("WHERE term = 'ctv'") == []

    def test_preview_writes_nothing(self, client):
        res = self._post(client, self._csv([("ctv", "cộng tác viên", "viết tắt")]))
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["dry_run"] is True and body["applied"] is None
        assert body["summary"] == {"total": 1, "new": 1, "update": 0,
                                   "duplicate": 0, "error": 0, "conflict": "keep",
                                   "would_write": 1, "would_skip": 0}
        assert body["rows"][0]["line"] == 2, "line 1 is the header"
        assert _rows("WHERE term = 'ctv'") == [], "a preview must not write"

    def test_apply_writes_and_takes_effect_on_the_next_question(self, client):
        res = self._post(client, self._csv([("ctv", "cộng tác viên", "viết tắt")]),
                         dry_run=False)
        assert res.status_code == 200, res.text
        assert res.json()["applied"] == {"written": 1, "overwritten": 0,
                                         "skipped": 0, "errors": 0, "conflict": "keep"}
        row = _rows("WHERE term = 'ctv'")[0]
        assert (row["tenant_id"], row["status"], row["source"]) == \
            (TENANT, "active", "admin")
        assert row["created_by"] == ADMIN
        assert normalize_query("ctv có được nghỉ phép", tenant_id=TENANT) == \
            "cộng tác viên có được nghỉ phép"

    def test_re_importing_the_same_file_adds_nothing(self, client):
        data = self._csv([("ctv", "cộng tác viên", "viết tắt"),
                          ("tnld", "tai nạn lao động", "viết tắt")])
        first = self._post(client, data, dry_run=False).json()
        assert first["applied"]["written"] == 2
        before = len(_rows())
        second = self._post(client, data, dry_run=False).json()
        assert second["summary"]["duplicate"] == 2
        assert second["applied"] == {"written": 0, "overwritten": 0, "skipped": 2,
                                     "errors": 0, "conflict": "keep"}
        assert len(_rows()) == before, "idempotent — no new records"

    def test_preview_tells_new_from_overwrite(self, client):
        """An import that CHANGES a live expansion must be visible before it lands:
        the assistant is using the old wording right now."""
        _put("ctv", "cộng tác viên", tenant=TENANT)
        body = self._post(client, self._csv([
            ("ctv", "cộng tác viên (thời vụ)", "viết tắt"),
            ("tnld", "tai nạn lao động", "viết tắt")])).json()
        rows = {r["term"]: r for r in body["rows"]}
        assert rows["ctv"]["action"] == "update"
        assert rows["ctv"]["current_expansion"] == "cộng tác viên"
        assert rows["tnld"]["action"] == "new"
        assert body["summary"]["update"] == 1 and body["summary"]["new"] == 1

    def test_a_fifty_row_file_adds_exactly_the_valid_rows(self, client):
        """The spec's acceptance: 50 lines, the right number added, every bad line
        named with its line number and reason."""
        good = [(f"xx{i:02d}", f"nghĩa {i}", "viết tắt") for i in range(47)]
        bad = [("", "thiếu thuật ngữ", "viết tắt"),
               ("yy01", "", "viết tắt"),
               ("yy02", "nghĩa", "không rõ")]
        res = self._post(client, self._csv(good + bad), dry_run=False)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["summary"]["total"] == 50
        assert body["applied"] == {"written": 47, "overwritten": 0, "skipped": 0,
                                   "errors": 3, "conflict": "keep"}
        errors = {r["line"]: r["error"] for r in body["rows"] if r["error"]}
        assert set(errors) == {49, 50, 51}, "every bad line is named by its number"
        assert "thiếu thuật ngữ" in errors[49]
        assert "thiếu nghĩa" in errors[50]
        assert "loại không hợp lệ" in errors[51]
        assert len(_rows("WHERE tenant_id = %s", (TENANT,))) == 47

    def test_writes_nothing_when_the_batch_cannot_be_written(self):
        """All-or-nothing at the store door: every row is validated BEFORE the first
        INSERT, so a bad row cannot leave the earlier ones behind."""
        with kb_connection() as conn:
            with pytest.raises(ValueError):
                store.write_rows(conn, TENANT, [
                    {"term": "zz01", "expansion": "ok"},
                    {"term": "zz02", "expansion": ""},  # active needs an expansion
                ], status="active")
        assert _rows("WHERE term LIKE 'zz%%'") == []

    def test_an_xlsx_file_reads_the_same_way(self, client):
        data = self._xlsx([
            {"Thuật ngữ": "ksk2", "Nghĩa đầy đủ": "khám sức khoẻ",
             "Loại": "viết tắt"},
            {"Thuật ngữ": "phép năm 2", "Nghĩa đầy đủ": "nghỉ phép hằng năm",
             "Loại": "đồng nghĩa"},
        ])
        res = self._post(client, data, name="tu-dien.xlsx", dry_run=False)
        assert res.status_code == 200, res.text
        assert res.json()["applied"]["written"] == 2
        kinds = {r["term"]: r["kind"] for r in _rows("WHERE tenant_id = %s", (TENANT,))}
        assert kinds["ksk2"] == store.KIND_ABBREVIATION
        assert kinds["phép năm 2"] == store.KIND_SYNONYM

    def test_english_headers_work_too(self, client):
        data = self._csv([("ctv", "cộng tác viên", "synonym")],
                         header=("term", "expansion", "kind"))
        body = self._post(client, data, dry_run=False).json()
        assert body["columns"]["term"] == "term"
        assert body["applied"]["written"] == 1
        assert _rows("WHERE term = 'ctv'")[0]["kind"] == store.KIND_SYNONYM

    def test_a_duplicate_line_inside_the_file_is_named(self, client):
        body = self._post(client, self._csv([
            ("ctv", "cộng tác viên", "viết tắt"),
            ("CTV", "cong tac vien", "viết tắt")])).json()
        assert body["summary"]["error"] == 1
        assert "trùng thuật ngữ với dòng 2" in body["rows"][1]["error"]

    def test_the_shared_dictionary_cannot_be_imported(self, client):
        """Writes are tenant-scoped by construction, so a row asking for the shared
        dictionary is REFUSED instead of quietly becoming a tenant row."""
        data = self._csv([("ctv", "cộng tác viên", "viết tắt", "chung")],
                         header=("Thuật ngữ", "Nghĩa đầy đủ", "Loại", "Phạm vi"))
        body = self._post(client, data, dry_run=False).json()
        assert body["summary"]["error"] == 1
        assert "dùng chung" in body["rows"][0]["error"]
        assert _rows("WHERE term = 'ctv'") == []

    def test_an_own_tenant_scope_is_accepted(self, client):
        data = self._csv([("ctv", "cộng tác viên", "viết tắt", "riêng")],
                         header=("Thuật ngữ", "Nghĩa đầy đủ", "Loại", "Phạm vi"))
        assert self._post(client, data, dry_run=False).json()["applied"]["written"] == 1

    @pytest.mark.parametrize("name,data,fragment", [
        ("tu-dien.pdf", b"%PDF-1.4", "định dạng"),
        ("tu-dien.csv", b"", "rỗng"),
        (".env", b"a,b\n1,2\n", "tên tệp"),
    ])
    def test_a_bad_file_is_one_clear_error(self, client, name, data, fragment):
        res = self._post(client, data, name=name)
        assert res.status_code == 422, res.text
        detail = res.json()["detail"]
        assert detail["error"] == "SHORTHAND_IMPORT_FILE_INVALID"
        assert fragment in detail["detail"]

    def test_a_path_in_the_filename_is_reduced_to_its_basename(self, client):
        """§6.5 — the name is echoed back and logged, so it never keeps a path."""
        body = self._post(client, self._csv([("ctv", "cộng tác viên", "viết tắt")]),
                          name="../../etc/tu-dien.csv").json()
        assert body["filename"] == "tu-dien.csv"

    def test_a_file_without_a_term_column_is_refused(self, client):
        data = self._csv([("x", "y")], header=("Ghi chú", "Khác"))
        res = self._post(client, data)
        assert res.status_code == 422
        assert "thiếu cột thuật ngữ" in res.json()["detail"]["detail"]

    def test_too_many_rows_is_refused_before_writing(self, client):
        from services.api import _kb_shorthand_import as importer

        rows = [(f"t{i}", f"n{i}", "viết tắt")
                for i in range(importer.MAX_IMPORT_ROWS + 5)]
        res = self._post(client, self._csv(rows), dry_run=False)
        assert res.status_code == 422
        assert "vượt giới hạn" in res.json()["detail"]["detail"]
        assert _rows("WHERE term LIKE 't1%%' AND tenant_id = %s", (TENANT,)) == []


# ── R-24: import conflict policy (B Q23 = (a)) ───────────────────────────────


class TestImportConflictPolicy:
    """R-24: the conflict policy is the IMPORT's choice, default ``keep``, and the
    preview reports how many lines it will skip. Red-when-removed: hardcode
    ``CONFLICT_UPSERT`` in ``apply_plan`` again and ``…keep_leaves_the_live_wording``
    silently overwrites; drop ``would_skip`` from the preview and the admin applies
    blind."""

    @staticmethod
    def _csv(rows, *, header=("Thuật ngữ", "Nghĩa đầy đủ", "Loại")) -> bytes:
        lines = [",".join(header)] + [",".join(str(c) for c in r) for r in rows]
        return ("\n".join(lines) + "\n").encode("utf-8")

    @staticmethod
    def _post(client, data, *, dry_run=None, conflict=None, user=ADMIN):
        import io

        form = {}
        if dry_run is not None:
            form["dry_run"] = str(dry_run).lower()
        if conflict is not None:
            form["conflict"] = conflict
        return client.post(
            "/kb/shorthand/import", headers=_hdr(user),
            files={"file": ("tu-dien.csv", io.BytesIO(data), "text/csv")}, data=form)

    def test_default_policy_is_keep(self, client):
        """No ``conflict`` field ⇒ ``keep``, the safe default (B Q23)."""
        res = self._post(client, self._csv([("ctv", "cộng tác viên", "viết tắt")]),
                         dry_run=False)
        assert res.json()["applied"]["conflict"] == "keep"

    def test_keep_leaves_the_live_wording_and_counts_it_skipped(self, client):
        """An ``update`` line under ``keep`` does NOT change the live expansion and
        is reported as skipped — the assistant keeps answering with the old wording
        until the admin deliberately overwrites."""
        _put("ctv", "cộng tác viên", tenant=TENANT)
        body = self._post(client, self._csv([
            ("ctv", "cộng tác viên (thời vụ)", "viết tắt"),
            ("tnld", "tai nạn lao động", "viết tắt")]),
            dry_run=False, conflict="keep").json()
        assert body["applied"] == {"written": 1, "overwritten": 0, "skipped": 1,
                                   "errors": 0, "conflict": "keep"}
        assert _rows("WHERE term = 'ctv' AND tenant_id = %s", (TENANT,))[0]["expansion"] \
            == "cộng tác viên", "the live wording must be untouched under keep"
        assert normalize_query("ctv nghỉ phép", tenant_id=TENANT) == \
            "cộng tác viên nghỉ phép"

    def test_upsert_overwrites_the_live_wording(self, client):
        """The deliberate overwrite: the file wins."""
        _put("ctv", "cộng tác viên", tenant=TENANT)
        body = self._post(client, self._csv([
            ("ctv", "cộng tác viên (thời vụ)", "viết tắt")]),
            dry_run=False, conflict="upsert").json()
        assert body["applied"] == {"written": 1, "overwritten": 1, "skipped": 0,
                                   "errors": 0, "conflict": "upsert"}
        assert _rows("WHERE term = 'ctv' AND tenant_id = %s", (TENANT,))[0]["expansion"] \
            == "cộng tác viên (thời vụ)"
        assert normalize_query("ctv nghỉ phép", tenant_id=TENANT) == \
            "cộng tác viên (thời vụ) nghỉ phép"

    def test_new_rows_land_under_either_policy(self, client):
        """The policy only decides ``update`` lines; a ``new`` term always lands."""
        for policy in ("keep", "upsert"):
            term = f"zz{policy}"
            body = self._post(client, self._csv([(term, "nghĩa mới", "viết tắt")]),
                              dry_run=False, conflict=policy).json()
            assert body["applied"]["written"] == 1
            assert _rows("WHERE term = %s", (term,))[0]["status"] == "active"

    def test_preview_reports_the_skip_count_for_the_chosen_policy(self, client):
        """"preview báo số dòng bị bỏ qua" — before anything is written."""
        _put("ctv", "cộng tác viên", tenant=TENANT)
        rows = [("ctv", "cộng tác viên (thời vụ)", "viết tắt"),  # update
                ("tnld", "tai nạn lao động", "viết tắt")]        # new
        keep = self._post(client, self._csv(rows), conflict="keep").json()
        assert keep["dry_run"] is True and keep["applied"] is None
        assert keep["summary"]["would_write"] == 1
        assert keep["summary"]["would_skip"] == 1
        assert keep["summary"]["conflict"] == "keep"
        ctv = next(r for r in keep["rows"] if r["term"] == "ctv")
        assert ctv["action"] == "update" and ctv["would_skip"] is True
        # The same file previewed under upsert would write both and skip none.
        upsert = self._post(client, self._csv(rows), conflict="upsert").json()
        assert upsert["summary"]["would_write"] == 2
        assert upsert["summary"]["would_skip"] == 0
        assert next(r for r in upsert["rows"]
                    if r["term"] == "ctv")["would_skip"] is False
        assert _rows("WHERE term = 'tnld'") == [], "a preview still writes nothing"

    def test_an_unknown_policy_is_422(self, client):
        res = self._post(client, self._csv([("ctv", "cộng tác viên", "viết tắt")]),
                         dry_run=False, conflict="nope")
        assert res.status_code == 422
        assert res.json()["detail"]["error"] == "VALIDATION_ERROR"


# ── R-24: dictionary search (ô tìm) ──────────────────────────────────────────


class TestSearch:
    """R-24: ``?q=`` finds a term before adding it (#2 "không tìm được từ trước khi
    thêm"). Substring over term AND expansion, same shape as the FAQ list's
    ``search`` predicate (``faq_store.list_faq`` ``q``)."""

    def test_matches_the_term(self, client):
        _put("ctvxx", "cộng tác viên", tenant=TENANT)
        body = client.get("/kb/shorthand?q=ctvxx", headers=_hdr(ADMIN)).json()
        assert [r["term"] for r in body["shorthand"]] == ["ctvxx"]
        assert body["count"] == 1

    def test_matches_the_expansion_too(self, client):
        _put("qzz", "một cụm từ rất riêng biệt", tenant=TENANT)
        body = client.get("/kb/shorthand?q=riêng biệt", headers=_hdr(ADMIN)).json()
        assert "qzz" in [r["term"] for r in body["shorthand"]]

    def test_is_case_insensitive(self, client):
        _put("ctvxx", "Cộng Tác Viên", tenant=TENANT)
        body = client.get("/kb/shorthand?q=CTVXX", headers=_hdr(ADMIN)).json()
        assert "ctvxx" in [r["term"] for r in body["shorthand"]]

    def test_no_match_is_an_empty_list_not_an_error(self, client):
        res = client.get("/kb/shorthand?q=zzznotarealtermzzz", headers=_hdr(ADMIN))
        assert res.status_code == 200
        assert res.json() == {"shorthand": [], "count": 0,
                              "statuses": list(store.STATUSES),
                              "kinds": list(store.KINDS)}

    def test_search_composes_with_status_and_kind(self, client):
        _put("qprop", "", status="proposed", tenant=TENANT)
        _put("qact", "nghĩa đầy đủ", status="active", tenant=TENANT)
        body = client.get("/kb/shorthand?q=q&status=proposed",
                          headers=_hdr(ADMIN)).json()
        terms = [r["term"] for r in body["shorthand"]]
        assert "qprop" in terms and "qact" not in terms

    def test_search_finds_a_match_past_the_first_page(self, client):
        """A substring match must not be lost because it sorts past ``limit`` —
        the shell reads the window at the ceiling, then filters."""
        _put("zzlast", "cụm từ độc nhất vô nhị", tenant=TENANT)
        # a page of 1 would normally return only the first term by sort order
        body = client.get("/kb/shorthand?q=độc nhất vô nhị&limit=1",
                          headers=_hdr(ADMIN)).json()
        assert [r["term"] for r in body["shorthand"]] == ["zzlast"]

    def test_search_requires_kb_admin(self, client):
        assert client.get("/kb/shorthand?q=ctv",
                          headers=_hdr(READER)).status_code == 403
