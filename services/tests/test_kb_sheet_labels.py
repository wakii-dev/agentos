"""R-3 (spec ``kb-feedback-wave``, HR feedback #3): a spreadsheet row is named by
its KEY VALUE, and no cell coordinate ever reaches the employee.

Red-when-removed map (each group fails if its fix is reverted):

* ``TestRowHeading``      — the producer emits ``<sheet> · <key value>``, falls
                            back to the ordinal only when there is no key, and
                            never emits two identical headings
* ``TestRowRecognition``  — BOTH SIDES of the producer↔consumer contract: every
                            heading the producer writes is still recognised as a
                            row by ``kb_clarify``, legacy ordinal labels keep
                            being recognised, and an ordinary section path is NOT
                            mistaken for one (the collision that made ``›``
                            unusable as the row separator)
* ``TestIngestPath``      — the labels survive the real splitter: an ingested
                            workbook yields one section per row whose
                            ``section_path`` carries the key value
* ``TestCellCoordScrub``  — the deterministic post-compose check: an answer never
                            keeps ``dòng N`` / ``cột A`` / ``Sheet1``, is REWRITTEN
                            (never refused), names a row only when the turn has
                            exactly one, and leaves a clean answer byte-identical
* ``TestRelabelPlan``     — the CLI's plan is correct and idempotent on the label
                            shapes it is pointed at, reads the row's cells back
                            through the PRODUCER's parser, and names why it leaves
                            a row alone
* ``TestRelabelOnRealRows`` — PG-only: a re-labelled row lands on the label a
                            fresh ingest would have given it (no second
                            heuristic), two rows of one document never end up
                            sharing a path, the three label columns move together,
                            and the CLI writes nothing without ``--apply``
"""
from __future__ import annotations

import contextlib
import io

import pytest
from openpyxl import Workbook

from services.runtime.knowledge import sheet_relabel
from services.runtime.knowledge.sheet_markdown import (
    ROW_SEPARATOR,
    _render_sheet,
    parse_row_block,
    row_heading,
    row_key,
    xlsx_to_markdown,
)
from services.runtime.knowledge.structure import PATH_SEPARATOR, split_sections

GUARD_ROWS = [
    ["Vị trí", "Số ngày nghỉ trong tháng"],
    ["Bảo vệ ca ngày", "02 ngày/tháng"],
    ["Bảo vệ ca đêm", "03 ngày/tháng"],
]


def _xlsx(rows_by_sheet: dict[str, list[list]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in rows_by_sheet.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _headings(blocks: list[str]) -> list[str]:
    return [b.lstrip("#").strip() for b in blocks if b.startswith("###")]


class TestRowHeading:
    def test_row_is_named_by_its_key_value_not_a_coordinate(self):
        headings = _headings(_render_sheet("Bảo vệ", GUARD_ROWS))
        assert headings == ["Bảo vệ · Bảo vệ ca ngày", "Bảo vệ · Bảo vệ ca đêm"]
        # The kb_cell_coords cross-check (v2) moves to T-11's port of that module.

    def test_body_still_reads_column_name_colon_value(self):
        blocks = _render_sheet("Bảo vệ", GUARD_ROWS)
        assert "- Vị trí: Bảo vệ ca ngày" in blocks
        assert "- Số ngày nghỉ trong tháng: 02 ngày/tháng" in blocks

    def test_key_is_the_first_non_empty_cell_so_an_stt_column_is_skipped(self):
        rows = [["STT", "Loại phụ cấp", "Mức"], ["", "Thuê nhà", "1.500.000"]]
        assert _headings(_render_sheet("PC", rows)) == ["PC · Thuê nhà"]

    def test_an_stt_cell_never_names_a_row(self):
        """``Q&A · 18`` is R-3's banned coordinate wearing a value's clothes, and
        436 of 1188 production rows landed on one. A row NUMBER is ranked behind
        every label cell — by value (no letters) AND by column name, so Roman
        numbering in an ``STT`` column is caught too."""
        rows = [["STT", "Loại phụ cấp", "Mức (VNĐ)"],
                ["1", "Thuê nhà", "1500000"],
                ["II", "Xăng xe", "500000"]]
        assert _headings(_render_sheet("PC", rows)) == ["PC · Thuê nhà", "PC · Xăng xe"]
        assert row_key([("STT", "18"), ("CÂU HỎI", "Nghỉ phép tính sao?")]) == \
            "Nghỉ phép tính sao?"

    def test_a_number_still_labels_a_row_when_no_cell_holds_a_label(self):
        """Demoted, not dropped: an all-numeric grid keeps a label from its own row
        instead of falling back to the coordinate."""
        rows = [["Năm", "Mức"], ["2026", "1.500.000"]]
        assert _headings(_render_sheet("Lương", rows)) == ["Lương · 2026"]

    def test_a_cell_is_cleaned_of_its_own_edge_punctuation(self):
        """A header-style cell carries its own colon (``Số CCCD:``); a label never
        starts or ends with punctuation, and punctuation alone is not a label."""
        assert row_key([("Giấy tờ", "Số CCCD:")]) == "Số CCCD"
        assert row_key([("Giấy tờ", ": Số CCCD:")]) == "Số CCCD"
        assert row_key([("Cột 1", ":"), ("Cột 2", "Hợp lệ")]) == "Hợp lệ"

    def test_the_key_is_the_first_cell_that_HAS_a_label(self):
        """"cột đầu có nội dung": an empty cell is skipped, and so is one holding
        only punctuation ("-" is how a workbook writes "not applicable")."""
        rows = [["Cột 1", "Cột 2"], ["", "chỉ có ô thứ hai"], ["-", "ô thứ hai"]]
        assert _headings(_render_sheet("S", rows)) == [
            "S · chỉ có ô thứ hai", "S · ô thứ hai"]

    def test_a_row_with_no_usable_key_keeps_the_ordinal_label(self):
        """R-3 "không có giá trị khoá ⇒ nhãn cũ" — a heading is still required, so
        the row stays its own searchable section."""
        rows = [["Cột 1", "Cột 2"], ["-", "#"]]
        heading = _headings(_render_sheet("S", rows))[0]
        assert heading == f"S{ROW_SEPARATOR}dòng 1"
        # v2 also asserted kb_clarify.is_spreadsheet_row(heading); that pin moves with
        # kb_clarify to T-13 (S2).

    def test_two_rows_never_share_a_heading(self):
        """``faq_promote._section_for_path`` takes the FIRST path match, so a
        duplicate label would silently attach a FAQ to the wrong row."""
        rows = [["Vị trí", "Mức"],
                ["Bảo vệ ca đêm", "200.000"],
                ["Bảo vệ ca đêm", "300.000"],
                ["Bảo vệ ca đêm", "300.000"]]
        headings = _headings(_render_sheet("PC", rows))
        assert len(headings) == 3
        assert len(set(headings)) == 3, headings
        assert headings[1] == "PC · Bảo vệ ca đêm - 300.000"
        # The third row collides on BOTH cells ⇒ the ordinal label, unique by
        # construction, is the last resort.
        assert headings[2] == f"PC{ROW_SEPARATOR}dòng 3"

    def test_key_cannot_forge_a_heading_level_or_a_path_segment(self):
        assert row_key([("Mục", "## Mục › A · B")]) == "Mục - A - B"
        assert PATH_SEPARATOR.strip() not in row_key([("C", "X › Y")])
        assert ROW_SEPARATOR.strip() not in row_key([("C", "X · Y")])

    def test_a_long_key_is_cut_on_a_word_boundary(self):
        long_question = ("Nhân viên nữ đang mang thai thì được hưởng những chế độ "
                         "nào theo quy định hiện hành của công ty và pháp luật")
        key = row_key([("CÂU HỎI", long_question)])
        assert len(key) <= 90
        assert long_question.startswith(key)
        assert not key.endswith(" ")
        assert key.split()[-1] in long_question.split()

    def test_row_heading_builder_and_renderer_agree(self):
        """One builder, so the CLI and the renderer cannot drift."""
        assert row_heading("Bảo vệ", "Bảo vệ ca đêm", 7) == "Bảo vệ · Bảo vệ ca đêm"
        assert row_heading("Bảo vệ", "", 7) == f"Bảo vệ{ROW_SEPARATOR}dòng 7"


# ``TestRowRecognition`` (v2) pins ``ai/kb_clarify.is_spreadsheet_row`` against the
# row marker ``sheet_markdown`` emits — ported by T-13 (S2) with ``kb_clarify``.


class TestIngestPath:
    def test_an_ingested_workbook_labels_each_row_with_its_key(self):
        md = xlsx_to_markdown(_xlsx({"Bảo vệ": GUARD_ROWS}), "bv.xlsx")
        paths = [s.section_path for s in split_sections(md)]
        leaves = [p.split(PATH_SEPARATOR)[-1] for p in paths]
        assert "Bảo vệ · Bảo vệ ca ngày" in leaves, paths
        assert "Bảo vệ · Bảo vệ ca đêm" in leaves, paths
        assert not any("dòng" in leaf for leaf in leaves), leaves

    def test_rows_are_still_one_section_each(self):
        rows = [["Câu hỏi", "Trả lời"]] + [[f"Hỏi {i}?", f"Đáp {i}."] for i in range(30)]
        md = xlsx_to_markdown(_xlsx({"QA": rows}), "qa.xlsx")
        assert len(split_sections(md)) >= 30


# ``TestCellCoordScrub`` (v2) tests ``ai/kb_cell_coords`` — owned by T-11 (S2), which
# ports it with that module.


class TestRelabelPlan:
    def test_the_plan_replaces_the_ordinal_with_the_key_value(self):
        section = {
            "id": 1, "document_id": 9,
            "section_path": f"Bảng lương{PATH_SEPARATOR}Bảng lương{ROW_SEPARATOR}dòng 4",
            "text": ("### Bảng lương · dòng 4\n- Vị trí: Bảo vệ ca đêm\n"
                     "- Mức: 200.000"),
        }
        plan = sheet_relabel.plan_for(section)
        assert plan.old_path == section["section_path"]
        assert plan.new_path == "Bảng lương › Bảng lương · Bảo vệ ca đêm"
        assert plan.reason == ""
        # v2's kb_cell_coords.has_cell_coords cross-check moves with that module (T-11).

    def test_an_already_relabelled_section_is_left_alone(self):
        """Idempotency: a second run must plan nothing."""
        section = {
            "id": 1, "document_id": 9,
            "section_path": "Bảng lương › Bảng lương · Bảo vệ ca đêm",
            "text": "### Bảng lương · Bảo vệ ca đêm\n- Vị trí: Bảo vệ ca đêm",
        }
        assert sheet_relabel.plan_for(section) is None

    def test_a_row_without_a_readable_key_is_skipped(self):
        section = {"id": 1, "document_id": 9,
                   "section_path": f"S{PATH_SEPARATOR}S{ROW_SEPARATOR}dòng 2",
                   "text": "### S · dòng 2\nkhông có cặp cột: giá trị"}
        plan = sheet_relabel.plan_for(section)
        assert (plan.new_path, plan.reason) == ("", "no_key_value")

    def test_a_row_whose_every_cell_is_punctuation_is_skipped(self):
        section = {"id": 1, "document_id": 9,
                   "section_path": f"S{PATH_SEPARATOR}S{ROW_SEPARATOR}dòng 2",
                   "text": "### S · dòng 2\n- Cột 1: -\n- Cột 2: #"}
        plan = sheet_relabel.plan_for(section)
        assert (plan.new_path, plan.reason) == ("", "no_key_value")

    def test_a_label_already_spoken_for_is_skipped_not_duplicated(self):
        section = {"id": 1, "document_id": 9,
                   "section_path": f"S{PATH_SEPARATOR}S{ROW_SEPARATOR}dòng 2",
                   "text": "### S · dòng 2\n- Vị trí: Bảo vệ"}
        taken = {f"S{PATH_SEPARATOR}S{ROW_SEPARATOR}Bảo vệ".casefold(): 7}
        plan = sheet_relabel.plan_for(section, taken)
        assert (plan.new_path, plan.reason) == ("", "label_collision")

    def test_a_prose_section_is_never_planned(self):
        assert sheet_relabel.plan_for({
            "id": 1, "document_id": 9, "section_path": "Chương II › Điều 5",
            "text": "### Điều 5\n- Khoản 1: nội dung"}) is None

    def test_the_body_is_parsed_back_into_the_rows_cells(self):
        """The CLI re-derives the label from the SAME ``(column, value)`` cells the
        renderer wrote, which is why it cannot drift from ingest. The split is on
        the first ``": "`` — a header cell may carry its own colon (112 production
        rows were labelled ``· : Chỉ tiêu`` by splitting on the first colon) and a
        value may contain more."""
        assert parse_row_block(
            "### X · dòng 1\n- Vị trí: Bảo vệ ca đêm\n- Mức: 200.000") == [
            ("Vị trí", "Bảo vệ ca đêm"), ("Mức", "200.000")]
        assert parse_row_block("### X · dòng 1\n- Chỉ tiêu:: Doanh thu Shop") == [
            ("Chỉ tiêu:", "Doanh thu Shop")]
        assert parse_row_block("### X · dòng 1\n- Ghi chú: xem mục 2: chi tiết") == [
            ("Ghi chú", "xem mục 2: chi tiết")]
        assert parse_row_block("không có gì") == []

    def test_a_header_cell_with_its_own_colon_yields_the_producers_label(self):
        """Both sides of the fix, in one assertion: the row the renderer labels
        ``· Doanh thu Shop`` is re-labelled ``· Doanh thu Shop``, never ``· : …``."""
        rows = [["Chỉ tiêu:", "Mức"], ["Doanh thu Shop", "1.000.000"]]
        rendered = _render_sheet("Ban thuoc", rows)
        assert _headings(rendered) == ["Ban thuoc · Doanh thu Shop"]
        body = "\n".join(b for b in rendered if b.startswith(("###", "- ")))
        plan = sheet_relabel.plan_for({
            "id": 1, "document_id": 9,
            "section_path": f"Ban thuoc{PATH_SEPARATOR}Ban thuoc{ROW_SEPARATOR}dòng 1",
            "text": body.replace("### Ban thuoc · Doanh thu Shop",
                                 "### Ban thuoc · dòng 1")})
        assert plan.new_path == "Ban thuoc › Ban thuoc · Doanh thu Shop"
        assert ROW_SEPARATOR + ":" not in plan.new_path


# ── the CLI over REAL rows ───────────────────────────────────────────────────
#
# PG-only harness (rules.md §5): the three label columns, the uniqueness check and
# the dry-run default are all properties of the SQL, so a double would prove
# nothing. ``PARITY_SHEETS`` reproduces the three shapes the 2026-10-16 dry run on
# the CI DB got wrong — an STT column (436 rows), a header cell carrying its own
# colon (112 rows), and rows that share a key (196 rows → 67 shared paths) — plus
# all three rungs of the tie-break ladder.

TENANT = "t-relabel"

PARITY_SHEETS: dict[str, list[list]] = {
    "Phụ cấp": [["STT", "Loại phụ cấp", "Mức (VNĐ)"],
                [1, "Thuê nhà", 1500000],
                [2, "Xăng xe", 500000]],
    "Trực": [["Vị trí", "Mức"],
             ["Bảo vệ ca đêm", "200.000"],
             ["Bảo vệ ca đêm", "300.000"],
             ["Bảo vệ ca đêm", "300.000"]],
    "Ho so": [["STT", "Chỉ tiêu:", "Ghi chú"],
              [1, "Doanh thu Shop", "theo tháng"],
              [2, "Số CCCD:", "bản sao"]],
}
PARITY_ROW_COUNT = sum(len(rows) - 1 for rows in PARITY_SHEETS.values())


def _row_paths(md: str) -> set[str]:
    """The row ``section_path``\\ s a FRESH ingest of ``md`` stores."""
    return {s.section_path for s in split_sections(md)
            if ROW_SEPARATOR in s.section_path.split(PATH_SEPARATOR)[-1]}


def _legacy_sections(md: str) -> list[tuple[int, str, str]]:
    """``(ord, section_path, text)`` as a PRE-R-3 ingest stored ``md``.

    Same bodies (only the heading format changed in R-3), every row named
    ``<sheet> · dòng N`` — the shape every already-ingested workbook carries and
    the input this CLI has to turn back into the label above.
    """
    out: list[tuple[int, str, str]] = []
    nth: dict[str, int] = {}
    for section in split_sections(md):
        parts = section.section_path.split(PATH_SEPARATOR)
        leaf = parts[-1]
        if ROW_SEPARATOR not in leaf:
            out.append((section.ord, section.section_path, section.text))
            continue
        sheet = leaf.split(ROW_SEPARATOR)[0]
        nth[sheet] = nth.get(sheet, 0) + 1
        legacy = row_heading(sheet, "", nth[sheet])
        out.append((section.ord, PATH_SEPARATOR.join([*parts[:-1], legacy]),
                    section.text.replace(f"### {leaf}", f"### {legacy}", 1)))
    return out


def _seed(conn, sections: list[tuple[int, str, str]]) -> int:
    """One document carrying ``sections`` in ``kb_section`` + ``kb_chunk``."""
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, %s) "
                    "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                    "RETURNING id", (TENANT, "policy"))
        collection_id = int(cur.fetchone()["id"])
        cur.execute("INSERT INTO kb_document (collection_id, title) VALUES (%s, %s) "
                    "RETURNING id", (collection_id, "legacy.xlsx"))
        document_id = int(cur.fetchone()["id"])
        for ord_, path, text in sections:
            cur.execute(
                "INSERT INTO kb_section (document_id, tenant_id, section_path, "
                "content_hash, ord) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (document_id, TENANT, path, f"h{ord_}", ord_))
            section_id = int(cur.fetchone()["id"])
            cur.execute(
                "INSERT INTO kb_chunk (document_id, section_id, section_path, text, ord) "
                "VALUES (%s, %s, %s, %s, 0)", (document_id, section_id, path, text))
    conn.commit()
    return document_id


def _paths(conn, document_id: int, table: str = "kb_section") -> list[str]:
    with conn.cursor() as cur:
        cur.execute(f"SELECT section_path FROM {table} WHERE document_id = %s "
                    "ORDER BY section_path", (document_id,))
        return [r["section_path"] for r in cur.fetchall()]


class TestRelabelOnRealRows:
    def test_a_relabelled_row_lands_on_the_label_ingest_would_have_given_it(self, pg_conn):
        """**Parity.** The CLI does not get its own label heuristic: re-labelling
        the legacy form of a workbook must reproduce, path for path, what ingesting
        that same workbook today produces."""
        md = xlsx_to_markdown(_xlsx(PARITY_SHEETS), "pc.xlsx")
        document_id = _seed(pg_conn, _legacy_sections(md))

        report = sheet_relabel.relabel(pg_conn, document_id=document_id, dry_run=False)

        assert report["scanned"] == PARITY_ROW_COUNT
        final = {p for p in _paths(pg_conn, document_id)
                 if ROW_SEPARATOR in p.split(PATH_SEPARATOR)[-1]}
        assert final == _row_paths(md)
        leaves = [p.split(PATH_SEPARATOR)[-1].split(ROW_SEPARATOR, 1)[1] for p in final]
        assert not [lf for lf in leaves if lf.isdigit()], leaves
        assert not [lf for lf in leaves if lf.startswith(":")], leaves

    def test_two_rows_of_one_document_never_end_up_sharing_a_path(self, pg_conn):
        """The run-wide uniqueness check. Checking only the DB (as the first
        version did) let 196 production rows collapse onto 67 shared paths — and
        ``faq_promote._section_for_path`` takes the FIRST match, so each collapse
        is an FAQ silently attached to the wrong row."""
        md = xlsx_to_markdown(_xlsx({"Trực": PARITY_SHEETS["Trực"]}), "tr.xlsx")
        document_id = _seed(pg_conn, _legacy_sections(md))

        sheet_relabel.relabel(pg_conn, document_id=document_id, dry_run=False)

        paths = _paths(pg_conn, document_id)
        assert len(paths) == len(set(paths)), paths
        assert set(paths) & _row_paths(md) == _row_paths(md)

    def test_the_three_label_columns_move_together(self, pg_conn):
        """§8.5 boundary: a FAQ is matched to its section BY PATH, so ``kb_faq``
        and ``kb_chunk`` must not be left pointing at the old label."""
        md = xlsx_to_markdown(_xlsx({"Trực": PARITY_SHEETS["Trực"]}), "tr.xlsx")
        legacy = _legacy_sections(md)
        document_id = _seed(pg_conn, legacy)
        old_path = legacy[1][1]
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_faq (tenant_id, question, answer, source_document_id, "
                "section_path) VALUES (%s, 'Mức trực?', '200.000', %s, %s) RETURNING id",
                (TENANT, document_id, old_path))
            faq_id = int(cur.fetchone()["id"])
        pg_conn.commit()

        sheet_relabel.relabel(pg_conn, document_id=document_id, dry_run=False)

        with pg_conn.cursor() as cur:
            cur.execute("SELECT section_path FROM kb_faq WHERE id = %s", (faq_id,))
            faq_path = cur.fetchone()["section_path"]
        assert faq_path == "Trực › Trực · Bảo vệ ca đêm"
        assert faq_path not in (old_path,)
        assert sorted(_paths(pg_conn, document_id, "kb_chunk")) == \
            sorted(_paths(pg_conn, document_id))

    def test_the_plan_is_idempotent_and_the_dry_run_predicts_it(self, pg_conn):
        md = xlsx_to_markdown(_xlsx(PARITY_SHEETS), "pc.xlsx")
        document_id = _seed(pg_conn, _legacy_sections(md))

        planned = sheet_relabel.relabel(pg_conn, document_id=document_id, dry_run=True)
        applied = sheet_relabel.relabel(pg_conn, document_id=document_id, dry_run=False)
        again = sheet_relabel.relabel(pg_conn, document_id=document_id, dry_run=True)

        assert [c["new_path"] for c in planned["changes"]] == \
            [c["new_path"] for c in applied["changes"]]
        assert planned["skipped_rows"] == applied["skipped_rows"]
        assert (again["scanned"], again["relabelled"]) == \
            (len(applied["skipped_rows"]), 0)

    def test_the_cli_writes_nothing_until_apply(self, pg_conn, monkeypatch):
        """``--dry-run`` was ``store_true``, so a bare run WROTE while the module
        docstring promised a plan. Writing the labels employees cite must be an
        explicit ask (as in ``faq_clean`` / ``fact_normalize``)."""
        monkeypatch.setattr(sheet_relabel, "connection",
                            lambda: contextlib.nullcontext(pg_conn))
        md = xlsx_to_markdown(_xlsx({"Trực": PARITY_SHEETS["Trực"]}), "tr.xlsx")
        document_id = _seed(pg_conn, _legacy_sections(md))
        before = _paths(pg_conn, document_id)

        assert sheet_relabel.main(["--document-id", str(document_id)]) == 0
        assert _paths(pg_conn, document_id) == before

        assert sheet_relabel.main(["--document-id", str(document_id), "--apply"]) == 0
        assert _paths(pg_conn, document_id) != before
        assert set(_paths(pg_conn, document_id)) & _row_paths(md) == _row_paths(md)

    def test_dry_run_and_apply_cannot_both_be_asked_for(self):
        with pytest.raises(SystemExit):
            sheet_relabel.main(["--dry-run", "--apply"])
