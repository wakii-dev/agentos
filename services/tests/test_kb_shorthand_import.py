"""kb_shorthand: bulk import v2 (R-44, ADR-0098 §6) and dictionary search (R-24).

Red-when-removed map:

* ``TestImportFormat`` — the v2 line format (``từ | nghĩa`` / ``từ ; từ``), the pre-v2
  columns still read, one reader (``csv_io``) for CSV and XLSX, bad files are one 422.
* ``TestImportModes``  — Giữ never changes a live meaning; Ghi đè changes it, merges into
  the ONE set a line touches (never two), takes effect at once and logs each line; a
  line touching a shared entry is "bỏ qua — mục dùng chung" in both modes; new lines
  land in Đề xuất; the preview writes nothing; a refusal rolls back the whole file.
"""
from __future__ import annotations

import io

import pytest

from services.api._kb_db import kb_connection
from services.runtime.ai import kb_query_norm, kb_shorthand_store as store

from ._kb_shorthand_fixtures import (  # noqa: F401 - fixtures are collected by name
    ADMIN, AUTHOR, READER, TENANT, _fresh_dictionary_cache, _hdr, _put, _rows, client,
)

SETS = "/kb/shorthand/synonym-sets"


def _post(client, text: str | bytes, *, name="tu-dien.csv", dry_run=True,  # noqa: F811
          mode=None, user=ADMIN):
    data = text.encode("utf-8") if isinstance(text, str) else text
    form = {"dry_run": str(dry_run).lower()}
    if mode:
        form["mode"] = mode
    return client.post("/kb/shorthand/import", headers=_hdr(user), data=form,
                       files={"file": (name, io.BytesIO(data), "text/csv")})


def _xlsx(rows: list[list], header: list | None = None) -> bytes:
    import pandas as pd

    buf = io.BytesIO()
    frame = pd.DataFrame(rows, columns=header) if header else pd.DataFrame(rows)
    frame.to_excel(buf, index=False, header=header is not None)
    return buf.getvalue()


def _actions(body: dict) -> list[tuple]:
    return [(r["line"], r["action"], r["reason"]) for r in body["rows"]]


def _tenant_rows() -> dict[str, dict]:
    return {r["term"]: r for r in _rows("WHERE tenant_id = %s", (TENANT,))}


class TestImportFormat:
    def test_lines_are_abbreviations_and_sets(self, client):  # noqa: F811
        res = _post(client, "ctv | cộng tác viên\nlên lương ; tăng lương ; nâng lương\n")
        assert res.status_code == 200, res.text
        rows = res.json()["rows"]
        assert [(r["line"], r["kind"], r["terms"], r["action"]) for r in rows] == [
            (1, "abbreviation", ["ctv"], "new"),
            (2, "synonym", ["lên lương", "tăng lương", "nâng lương"], "new")]
        assert res.json()["summary"] | {"total": 2} == res.json()["summary"]
        assert _tenant_rows() == {}, "a preview writes nothing"

    @pytest.mark.parametrize("line,fragment", [
        ("chỉ một từ", "không đúng định dạng"),
        ("a | b | c", "đủ hai vế"),
        ("a | b ; c", "chỉ dùng"),
        ("lên lương ;", "2–10"),
        ("a ; a", "lặp lại"),
    ])
    def test_a_malformed_line_is_an_error_with_the_reason(self, client, line,  # noqa: F811
                                                         fragment):
        rows = _post(client, f"ctv | cộng tác viên\n{line}\n").json()["rows"]
        assert rows[0]["action"] == "new"
        assert rows[1]["action"] == "error" and fragment in rows[1]["reason"]

    def test_a_term_repeated_in_the_file_names_the_first_line(self, client):  # noqa: F811
        rows = _post(client, "ctv | cộng tác viên\nctv ; cộng tác\n").json()["rows"]
        assert rows[1]["action"] == "error" and "dòng 1" in rows[1]["reason"]

    def test_pre_v2_columns_still_read(self, client):  # noqa: F811
        text = "Thuật ngữ,Nghĩa đầy đủ,Loại\nctv,cộng tác viên,viết tắt\n" \
               "lên lương,tăng lương,đồng nghĩa\n"
        rows = _post(client, text).json()["rows"]
        assert [(r["line"], r["kind"], r["terms"]) for r in rows] == [
            (2, "abbreviation", ["ctv"]), (3, "synonym", ["lên lương", "tăng lương"])]

    def test_an_xlsx_of_lines_reads_the_same_way(self, client):  # noqa: F811
        data = _xlsx([["ctv | cộng tác viên"], ["lên lương ; tăng lương"]])
        rows = _post(client, data, name="tu-dien.xlsx").json()["rows"]
        assert [(r["line"], r["terms"], r["action"]) for r in rows] == [
            (1, ["ctv"], "new"), (2, ["lên lương", "tăng lương"], "new")]

    @pytest.mark.parametrize("name,data,fragment", [
        ("tu-dien.pdf", b"%PDF-1.4", "định dạng"),
        ("tu-dien.csv", b"", "rỗng"),
        (".env", b"a | b\n", "tên tệp"),
    ])
    def test_a_bad_file_is_one_clear_error(self, client, name, data, fragment):  # noqa: F811
        res = _post(client, data, name=name)
        assert res.status_code == 422, res.text
        assert res.json()["detail"]["error"] == "SHORTHAND_IMPORT_FILE_INVALID"
        assert fragment in res.json()["detail"]["detail"]

    def test_a_path_in_the_filename_is_reduced_to_its_basename(self, client):  # noqa: F811
        body = _post(client, "ctv | cộng tác viên\n", name="../../etc/tu-dien.csv").json()
        assert body["filename"] == "tu-dien.csv"

    def test_too_many_lines_is_refused_before_writing(self, client):  # noqa: F811
        from services.api import _kb_shorthand_import as importer

        text = "".join(f"t{i} | n{i}\n" for i in range(importer.MAX_IMPORT_ROWS + 5))
        res = _post(client, text, dry_run=False)
        assert res.status_code == 422 and "vượt giới hạn" in res.json()["detail"]["detail"]
        assert _tenant_rows() == {}

    def test_an_unknown_mode_is_422(self, client):  # noqa: F811
        assert _post(client, "ctv | x\n", mode="upsert").status_code == 422

    def test_only_a_lead_may_import(self, client):  # noqa: F811
        assert _post(client, "ctv | x\n", user=AUTHOR).status_code == 403
        assert _post(client, "ctv | x\n", user=READER).status_code == 403


class TestImportModes:
    def test_new_lines_land_in_proposals(self, client):  # noqa: F811
        res = _post(client, "ctv | cộng tác viên\nlên lương ; tăng lương\n", dry_run=False)
        assert res.status_code == 200, res.text
        assert res.json()["applied"]["written"] == 2
        assert {r["status"] for r in _tenant_rows().values()} == {"proposed"}

    def test_keep_never_changes_a_live_meaning(self, client):  # noqa: F811
        _put("ctv", "cộng tác viên", tenant=TENANT)
        preview = _post(client, "ctv | chi tiêu vặt\n").json()
        assert _actions(preview) == [(1, "skip", "kept_existing")]
        assert preview["rows"][0]["current_expansion"] == "cộng tác viên"
        _post(client, "ctv | chi tiêu vặt\n", dry_run=False)
        assert _tenant_rows()["ctv"]["expansion"] == "cộng tác viên"

    def test_overwrite_changes_the_meaning_at_once(self, client):  # noqa: F811
        _put("ctv", "cộng tác viên", tenant=TENANT)
        res = _post(client, "ctv | chi tiêu vặt\n", dry_run=False, mode="overwrite")
        assert _actions(res.json()) == [(1, "overwrite", None)]
        row = _tenant_rows()["ctv"]
        assert (row["status"], row["expansion"]) == ("active", "chi tiêu vặt")
        assert kb_query_norm.normalize_query("ctv", tenant_id=TENANT) == "chi tiêu vặt"

    def test_overwrite_merges_into_the_one_set_it_touches(self, client):  # noqa: F811
        gid = client.post(SETS, headers=_hdr(ADMIN),
                          json={"terms": ["lên lương", "tăng lương"]}).json()["group_id"]
        kept = _post(client, "tăng lương ; nâng lương\n", dry_run=False).json()
        assert _actions(kept) == [(1, "skip", "kept_existing")]
        merged = _post(client, "tăng lương ; nâng lương\n", dry_run=False,
                       mode="overwrite").json()
        assert _actions(merged) == [(1, "overwrite", None)]
        rows = _tenant_rows()
        assert {rows[t]["group_id"] for t in ("lên lương", "tăng lương", "nâng lương")} \
            == {gid}
        assert rows["nâng lương"]["status"] == "active", "merged into a live set: live"
        assert "nâng lương" in kb_query_norm.expand_query("lên lương", tenant_id=TENANT)

    def test_a_line_joining_two_sets_is_an_error_never_a_merge(self, client):  # noqa: F811
        client.post(SETS, headers=_hdr(ADMIN), json={"terms": ["lên lương", "tăng lương"]})
        client.post(SETS, headers=_hdr(ADMIN), json={"terms": ["nghỉ ngang", "bỏ việc"]})
        res = _post(client, "tăng lương ; bỏ việc\n", dry_run=False, mode="overwrite")
        assert res.json()["rows"][0]["action"] == "error"
        assert res.json()["rows"][0]["code"] == "SYNONYM_TERM_TAKEN"
        assert len({r["group_id"] for r in _tenant_rows().values()}) == 2

    def test_a_merge_beyond_ten_terms_is_an_error(self, client):  # noqa: F811
        terms = [f"từ {chr(97 + i)}" for i in range(9)]
        client.post(SETS, headers=_hdr(ADMIN), json={"terms": terms})
        line = f"{terms[0]} ; thêm một ; thêm hai\n"
        rows = _post(client, line, mode="overwrite").json()["rows"]
        assert rows[0]["action"] == "error" and rows[0]["code"] == "SYNONYM_SET_SIZE"

    @pytest.mark.parametrize("mode", ["keep", "overwrite"])
    def test_a_shared_entry_is_always_skipped(self, client, mode):  # noqa: F811
        res = _post(client, "ko | khác\nphép năm ; năm phép\n", dry_run=False, mode=mode)
        assert _actions(res.json()) == [(1, "skip", "shared_entry"),
                                        (2, "skip", "shared_entry")]
        assert _tenant_rows() == {}

    def test_same_meaning_is_skipped_and_a_reimport_writes_nothing(self, client):  # noqa: F811
        text = "ctv | cộng tác viên\nlên lương ; tăng lương\n"
        _post(client, text, dry_run=False)
        again = _post(client, text, dry_run=False, mode="overwrite").json()
        assert _actions(again) == [(1, "skip", "same_meaning"), (2, "skip", "same_meaning")]
        assert again["applied"]["written"] == 0

    def test_every_applied_line_is_logged(self, client):  # noqa: F811
        _post(client, "ctv | cộng tác viên\nlên lương ; tăng lương\nko | x\n",
              dry_run=False)
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT actor, payload_json FROM audit_events WHERE event_type "
                        "LIKE 'kb.shorthand.%%' AND tenant_id = %s ORDER BY id", (TENANT,))
            events = [dict(r) for r in cur.fetchall()]
        assert [e["payload_json"]["action"] for e in events] == ["create", "import"]
        assert {e["actor"] for e in events} == {ADMIN}

    def test_a_refusal_at_apply_rolls_back_the_whole_file(self, client, monkeypatch):  # noqa: F811
        from services.api import _kb_shorthand_import as importer

        real = importer.build_plan

        def stale_plan(*args, **kwargs):   # the preview ran before a colleague's write
            plan = real(*args, **kwargs)
            _put("pgd", "phó giám đốc", tenant=TENANT)
            return plan

        monkeypatch.setattr(importer, "build_plan", stale_plan)
        res = _post(client, "ctv | cộng tác viên\npgd | phòng giao dịch\n", dry_run=False)
        assert res.status_code == 409, res.text
        assert res.json()["detail"]["error"] == "TERM_EXISTS"
        assert res.json()["detail"]["line"] == 2
        assert "ctv" not in _tenant_rows(), "nothing of the file was kept"


# ── R-24: search ─────────────────────────────────────────────────────────────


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
                              "kinds": list(store.KINDS), "my_level": "lead"}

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
