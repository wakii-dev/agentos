"""T-5 of ``docs/specs/kb-harness-wave-3.html`` — the deterministic TABLE gate (R-1).

Red-when-removed map (each class fails if its half of R-1 is reverted):

* ``TestSubstringLaw`` — drop the base law and a cell the parser invented is accepted.
* ``TestDuplicateRun`` — drop rule (a) and the ``|4|4|4|4|4|4|`` row of doc 227 is
  published as six real rates. This is the single rule the 301 → 4 ordering evidence
  was measured on, so it also pins :data:`DUPLICATE_RUN_MIN`.
* ``TestMeasureType`` / ``TestNoiseToken`` — drop rule (b)/(c) and a money column
  holding prose, or a watermark fragment (``600.000<br> ail``), reaches an answer.
* ``TestOrderingConstraint`` — **the ordering constraint itself**. Remove the
  provenance gate and the gate quarantines 27.1 % of the corpus for a defect PyMuPDF
  introduced. These tests are the structural guarantee that "flip ``fill_empty``
  first, arm quarantine second" cannot be got wrong by a later ingest path.
* ``TestVerdictShape`` — the metric/flag contract :mod:`.doc_quality` and the admin
  worklist read.
* ``TestStore`` (real PG) — status comes from the gate and not from the caller, rows
  are replaced wholesale on re-ingest, scope lands in ``kb_applicability``, and the
  serving read spans the visible tenant set and nothing else.
* ``TestDocQualityFlags`` (real PG) — a broken table stops reporting
  ``broken_ratio=0.0``: the measurement gap R-1 names in its first paragraph.

Fixtures are synthetic. The two Vietnamese names that appear (``công tác phí`` style
wording in a title, ``Nhóm 3``) are TEST data on purpose — §3.2 allows a use-case name
in a fixture and forbids it in a production identifier, which is why every
``table_key`` here is a generic ``tbl_*``.
"""
from __future__ import annotations

import json

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import doc_quality, table_verify as tv

TENANT = "fptshop"

#: The doc-227 annex row, as the source document writes it: the rate exists once and
#: the remaining columns are EMPTY (a merged cell). ``fill_empty`` is what turns this
#: into six copies of "4".
SOURCE_227 = (
    "Phụ lục 02 — Mức công tác phí\n"
    "Cấp 4 Nhóm 3 từ 31 ngày 200.000 160.000 180.000 150.000\n"
    "Cấp 7 trở lên Nhóm 1 600.000"
)


def _grid_filled() -> list[list[str | None]]:
    """What ``Table.to_markdown()`` produces today: the key copied across the row."""
    return [["4", "4", "4", "4", "4", "4"]]


def _grid_raw() -> list[list[str | None]]:
    """What ``Table.extract()`` produces: ``None`` stays ``None`` (T-10's source)."""
    return [["Cấp 4", "Nhóm 3", "200.000", None, None, None]]


def _verify(grid, *, source=SOURCE_227, provenance=tv.GRID_SOURCE_RAW, **kw):
    return tv.verify_grid(grid, source_text=source, grid_source=provenance, **kw)


# ── pure rules ───────────────────────────────────────────────────────────────


class TestSubstringLaw:
    """Every cell is the source's own characters, whitespace folded — the law
    ``kb_condition_audit.accepted_quotes`` already applies to model output."""

    def test_a_cell_copied_from_the_source_passes(self):
        verdict = _verify([["Cấp 4", "Nhóm 3", "200.000"]])
        assert verdict.ok, verdict.findings
        assert verdict.reasons == ()

    def test_whitespace_is_folded_but_case_and_accents_are_not(self):
        assert _verify([["Cấp   4"]]).ok          # folded ⇒ matches "Cấp 4"
        assert not _verify([["cap 4"]]).ok        # accent/case-folded would pass — must not

    def test_an_empty_cell_is_data_and_never_a_finding(self):
        """R-1: ``None`` stays ``None``. An empty cell is the document saying nothing,
        which is the whole point of turning ``fill_empty`` off."""
        verdict = _verify([[None, "", "   ", "Cấp 4"]])
        assert verdict.ok
        assert verdict.cells == 1, "only the one non-empty cell is counted"

    def test_a_cell_absent_from_the_source_is_reported_without_a_noise_token(self):
        # Every token exists in the source; the COMBINATION does not. That is the
        # shape a cell takes when the parser reassembles a merged cell, so it must be
        # reported as "not in source" rather than as debris.
        verdict = _verify([["Nhóm 3 Cấp 4"]])
        assert verdict.reason == tv.REASON_CELL_NOT_IN_SOURCE

    def test_header_rows_may_be_excluded(self):
        """PyMuPDF can synthesize header names (``Table.header.external``); those are
        the library's words, not the document's."""
        grid = [["Col1", "Col2"], ["Cấp 4", "Nhóm 3"]]
        assert not _verify(grid).ok
        assert _verify(grid, header_rows=1).ok


class TestDuplicateRun:
    """Rule (a) — the ``fill_empty`` fingerprint, and the rule the ordering evidence
    (301 → 4 tables) was measured on."""

    def test_the_doc_227_filled_row_trips_the_rule(self):
        verdict = _verify(_grid_filled(), source="4")
        assert verdict.reason == tv.REASON_DUPLICATE_RUN

    def test_the_same_row_from_the_raw_grid_is_clean(self):
        verdict = _verify(_grid_raw())
        assert verdict.ok, verdict.findings

    def test_the_threshold_is_three_not_two(self):
        """2 repeats are ordinary in a real table (one value across two neighbouring
        brackets); 3 is where ``fill_empty`` becomes the likelier explanation."""
        assert tv.DUPLICATE_RUN_MIN == 3
        assert _verify([["200.000", "200.000"]], source="200.000 200.000").ok
        assert not _verify([["200.000"] * 3], source="200.000").ok

    def test_a_run_anywhere_in_the_row_counts_not_only_one_at_the_key_cell(self):
        """``fill_empty`` copies left→right from whichever cell precedes the gap, so
        the damage starts wherever the first ``None`` sat. The key-anchored reading
        measured 174 of the 301 damaged tables and would leave 127 unflagged."""
        grid = [["Cấp 4", "Nhóm 3", "200.000", "200.000", "200.000"]]
        verdict = _verify(grid)
        assert verdict.reason == tv.REASON_DUPLICATE_RUN
        assert verdict.findings[0].col == 2, "the run starts where the gap was"

    def test_empty_cells_never_form_a_run(self):
        assert _verify([[None, None, None, None, "Cấp 4"]]).ok


class TestMeasureType:
    """Rule (b) — a declared measure column must hold something the VERIFIER can read
    as a number, since that is the only reading an answer can ground a figure on."""

    def test_prose_in_a_money_column_is_reported(self):
        verdict = _verify([["Cấp 4", "Nhóm 3"]], measure_columns=[1],
                          measure_kind="money")
        assert tv.REASON_MEASURE_NOT_NUMERIC in verdict.reasons

    def test_a_grouped_amount_passes(self):
        verdict = _verify([["Cấp 4", "200.000"]], measure_columns=[1],
                          measure_kind="money")
        assert verdict.ok, verdict.findings

    def test_the_rule_does_not_run_without_a_declared_numeric_measure(self):
        """It must never invent a numeric expectation for a text column."""
        for kind in (None, "", "text"):
            assert _verify([["Cấp 4", "Nhóm 3"]], measure_columns=[1],
                           measure_kind=kind).ok, kind

    def test_a_long_note_in_a_measure_column_is_not_a_defect(self):
        note = "Nhóm 3 " * 20                       # > MEASURE_CELL_MAX_CHARS
        verdict = _verify([["Cấp 4", note.strip()]], source="Cấp 4 " + note,
                          measure_columns=[1], measure_kind="money")
        assert tv.REASON_MEASURE_NOT_NUMERIC not in verdict.reasons


class TestNoiseToken:
    """Rule (c) — watermark / OCR debris that the source does not contain. The three
    examples are the ones observed on the real corpus."""

    @pytest.mark.parametrize("cell", ["600.000<br> ail", "FP P2 2", "200.000 :04"])
    def test_observed_debris_is_reported_as_noise(self, cell):
        verdict = _verify([[cell]])
        assert verdict.reason == tv.REASON_NOISE_TOKEN, (cell, verdict.findings)

    def test_the_finding_names_the_foreign_tokens_and_not_the_whole_cell(self):
        verdict = _verify([["600.000<br> ail"]])
        detail = verdict.findings[0].detail
        assert "ail" in detail and "600.000" not in detail

    def test_a_single_character_difference_is_not_treated_as_debris(self):
        """A 1-char fragment occurs inside too many legitimate words for its absence
        from the source to mean anything — it falls back to the base law."""
        verdict = _verify([["Cấp 4 x"]])
        assert verdict.reason == tv.REASON_CELL_NOT_IN_SOURCE


class TestOrderingConstraint:
    """**The constraint itself.** T-1 measured the duplicate-run rule tripping
    301/1 112 tables (27.1 %) on today's ``fill_empty`` rendering and 4/1 112 (0.36 %)
    on the raw grid. Quarantine must therefore be unreachable until the flip lands."""

    def test_a_filled_grid_can_never_be_quarantined(self):
        verdict = _verify(_grid_filled(), source="4",
                          provenance=tv.GRID_SOURCE_FILLED)
        assert verdict.findings, "the finding is still MEASURED"
        assert verdict.report_only is True
        assert verdict.status() == tv.STATUS_CANDIDATE

    def test_the_same_findings_quarantine_once_the_grid_source_is_raw(self):
        """Same grid, same rules, different provenance — so T-10 arms the gate by
        changing where the grid comes from, not by changing this module."""
        filled = _verify(_grid_filled(), source="4", provenance=tv.GRID_SOURCE_FILLED)
        raw = _verify(_grid_filled(), source="4", provenance=tv.GRID_SOURCE_RAW)
        assert filled.reasons == raw.reasons
        assert (filled.status(), raw.status()) == (tv.STATUS_CANDIDATE,
                                                   tv.STATUS_QUARANTINED)

    def test_a_filled_grid_can_never_be_published_either(self):
        """Report-only is not "trust it": a clean verdict on a rendering that invents
        cells is not evidence the table is right, so nothing serves from it."""
        verdict = _verify(_grid_raw(), provenance=tv.GRID_SOURCE_FILLED)
        assert verdict.ok
        assert verdict.status() == tv.STATUS_CANDIDATE

    def test_a_clean_raw_grid_auto_publishes(self):
        """OQ-5: a table has no human edit round-trip; HITL is the quarantined rows."""
        assert _verify(_grid_raw()).status() == tv.STATUS_PUBLISHED

    def test_an_undeclared_provenance_is_refused_loudly(self):
        """A caller that cannot say where its grid came from gets no verdict at all —
        the answer is what decides whether quarantine is reachable (§0.4)."""
        with pytest.raises(ValueError, match="provenance"):
            tv.verify_grid([["Cấp 4"]], source_text=SOURCE_227, grid_source="markdown")

    def test_terminal_status_refuses_a_hand_built_verdict_with_a_bad_provenance(self):
        forged = tv.TableVerdict(grid_source="whatever", findings=(), cells=0, rows=0)
        with pytest.raises(ValueError, match="provenance"):
            tv.terminal_status(forged)


class TestVerdictShape:
    """The contract ``doc_quality``, the metric and the admin worklist read."""

    def test_the_reason_written_to_the_row_is_the_most_actionable_one(self):
        verdict = _verify([["4", "4", "4"], ["600.000<br> ail"]], source="4")
        assert set(verdict.reasons) == {tv.REASON_DUPLICATE_RUN, tv.REASON_NOISE_TOKEN}
        assert verdict.reason == tv.REASON_DUPLICATE_RUN
        assert list(verdict.reasons) == [r for r in tv.QUARANTINE_REASONS
                                         if r in verdict.reasons]

    def test_every_reason_is_in_the_bounded_vocabulary(self):
        """``quarantine_reason`` reaches a Prometheus label and a CHECK, so it can
        never be free text."""
        for grid, source in (([["4", "4", "4"]], "4"), ([["zzz"]], "Cấp 4"),
                             ([["600.000<br> ail"]], SOURCE_227)):
            for reason in _verify(grid, source=source).reasons:
                assert reason in tv.QUARANTINE_REASONS

    def test_findings_are_capped_so_one_table_cannot_fill_a_jsonb_column(self):
        grid = [["zz%d" % i for i in range(50)] for _ in range(10)]
        verdict = _verify(grid)
        assert len(verdict.findings) == tv.MAX_FINDINGS
        assert verdict.truncated is True

    def test_the_flags_fragment_is_json_serialisable_and_bounded(self):
        verdict = _verify(_grid_filled(), source="4",
                          provenance=tv.GRID_SOURCE_FILLED)
        flags = verdict.flags()
        assert flags["grid_source"] == tv.GRID_SOURCE_FILLED
        assert flags["report_only"] is True
        assert len(flags["findings"]) <= 5
        json.dumps(flags, ensure_ascii=False)        # must not raise


# ── store (real Postgres) ────────────────────────────────────────────────────


def _collection(conn, tenant: str = TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_collection (tenant_id, name) VALUES (%s, 'policy') "
            "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
            "RETURNING id", (tenant,))
        return int(cur.fetchone()["id"])


def _section(conn, tenant: str = TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_document (collection_id, content, title) "
            "VALUES (%s, %s, 'Quy dinh di cong tac') RETURNING id",
            (_collection(conn, tenant), SOURCE_227))
        document_id = int(cur.fetchone()["id"])
        cur.execute(
            "INSERT INTO kb_section (document_id, tenant_id, section_path, "
            "content_hash, ord) VALUES (%s, %s, 'Phụ lục 02', 'h1', 0) RETURNING id",
            (document_id, tenant))
        return int(cur.fetchone()["id"])


def _scope(conn, tenant: str = TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) "
            "VALUES (%s, 'dien_may', 'Điện máy') "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id", (tenant,))
        return int(cur.fetchone()["id"])


_ROWS = [{"keys": {"cap": "Cấp 4", "nhom": "Nhóm 3"}, "value_text": "200.000",
          "evidence_span": "Cấp 4 Nhóm 3 từ 31 ngày 200.000", "row_ord": 0}]


class TestStore:
    """``kb_table`` / ``kb_table_row`` writes. The status is the GATE's, never the
    caller's, and scope goes through ``kb_applicability`` like a fact."""

    def test_a_clean_raw_table_is_written_published_with_its_rows(self):
        with kb_connection() as conn:
            table_id = tv.upsert_table(
                conn, TENANT, table_key="tbl_rate_a", title="Mức công tác phí",
                verdict=_verify(_grid_raw()), section_id=_section(conn),
                measure="rate", unit="VND", axes=[{"name": "cấp", "key": "cap"}],
                rows=_ROWS, source_hash="h1")
            with conn.cursor() as cur:
                cur.execute("SELECT status, quarantine_reason, row_count, axes "
                            "FROM kb_table WHERE id = %s", (table_id,))
                table = dict(cur.fetchone())
                cur.execute("SELECT keys, keys_folded, value_text, value_num, row_ord "
                            "FROM kb_table_row WHERE table_id = %s", (table_id,))
                row = dict(cur.fetchone())
        assert (table["status"], table["quarantine_reason"]) == ("published", None)
        assert table["row_count"] == 1
        assert row["value_text"] == "200.000"
        assert int(row["value_num"]) == 200000, "the verifier's own numeric reading"
        assert row["keys"]["cap"] == "Cấp 4"
        assert row["keys_folded"]["cap"] == "cap 4", "accent-folded for lookup"

    def test_a_dirty_raw_table_is_quarantined_with_a_reason(self):
        with kb_connection() as conn:
            table_id = tv.upsert_table(
                conn, TENANT, table_key="tbl_rate_b", title="Mức",
                verdict=_verify(_grid_filled(), source="4"), rows=_ROWS,
                source_hash="h2")
            with conn.cursor() as cur:
                cur.execute("SELECT status, quarantine_reason FROM kb_table "
                            "WHERE id = %s", (table_id,))
                table = dict(cur.fetchone())
                cur.execute("SELECT count(*) AS n FROM kb_table_row "
                            "WHERE table_id = %s", (table_id,))
                kept = int(cur.fetchone()["n"])
        assert table["status"] == "quarantined"
        assert table["quarantine_reason"] == tv.REASON_DUPLICATE_RUN
        assert kept == 1, "HITL has to see what the parser produced (OQ-5)"

    def test_a_filled_grid_lands_candidate_so_nothing_serves_before_the_flip(self):
        with kb_connection() as conn:
            table_id = tv.upsert_table(
                conn, TENANT, table_key="tbl_rate_c", title="Mức",
                verdict=_verify(_grid_filled(), source="4",
                                provenance=tv.GRID_SOURCE_FILLED),
                rows=_ROWS, source_hash="h3")
            served = tv.served_rows(conn, TENANT, table_key="tbl_rate_c")
            with conn.cursor() as cur:
                cur.execute("SELECT status, quarantine_reason FROM kb_table "
                            "WHERE id = %s", (table_id,))
                table = dict(cur.fetchone())
        assert (table["status"], table["quarantine_reason"]) == ("candidate", None)
        assert served == [], "candidate never serves"

    def test_a_reingest_replaces_the_rows_wholesale(self):
        """Rows are DERIVED: a re-ingest that produced fewer of them must not leave
        the old ones behind to be found by a lookup."""
        with kb_connection() as conn:
            section = _section(conn)
            first = tv.upsert_table(
                conn, TENANT, table_key="tbl_rate_d", title="Mức",
                verdict=_verify(_grid_raw()), section_id=section,
                rows=[*_ROWS, {**_ROWS[0], "value_text": "160.000", "row_ord": 1}],
                source_hash="h4")
            again = tv.upsert_table(
                conn, TENANT, table_key="tbl_rate_d", title="Mức v2",
                verdict=_verify(_grid_raw()), section_id=section, rows=_ROWS,
                source_hash="h5")
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) AS n FROM kb_table_row "
                            "WHERE table_id = %s", (again,))
                rows = int(cur.fetchone()["n"])
                cur.execute("SELECT title, row_count, source_hash FROM kb_table "
                            "WHERE id = %s", (again,))
                table = dict(cur.fetchone())
        assert first == again, "same (tenant, key, section) ⇒ one row, not two"
        assert rows == 1
        assert (table["title"], table["row_count"], table["source_hash"]) == (
            "Mức v2", 1, "h5")

    def test_scope_is_recorded_in_kb_applicability_and_narrows_the_read(self):
        with kb_connection() as conn:
            scope_id = _scope(conn)
            table_id = tv.upsert_table(
                conn, TENANT, table_key="tbl_rate_e", title="Mức",
                verdict=_verify(_grid_raw()), section_id=_section(conn), rows=_ROWS,
                source_hash="h6", scope_ids=[scope_id])
            with conn.cursor() as cur:
                cur.execute("SELECT subject_kind, tenant_id FROM kb_applicability "
                            "WHERE subject_id = %s AND scope_id = %s",
                            (table_id, scope_id))
                applicability = dict(cur.fetchone())
            in_scope = tv.served_rows(conn, TENANT, table_key="tbl_rate_e",
                                      scope_ids=[scope_id])
            out_of_scope = tv.served_rows(conn, TENANT, table_key="tbl_rate_e",
                                          scope_ids=[scope_id + 9999])
        assert applicability == {"subject_kind": "table", "tenant_id": TENANT}
        assert len(in_scope) == 1
        assert out_of_scope == [], "no second scope path — kb_applicability decides"

    def test_the_read_never_crosses_to_another_tenant(self):
        """Same predicate as ``fact_store.served_facts``: identity is server-side and
        filtered in SQL, so a bug cannot fail open (ADR-0047 D-6)."""
        with kb_connection() as conn:
            tv.upsert_table(conn, TENANT, table_key="tbl_rate_f", title="Mức",
                            verdict=_verify(_grid_raw()), rows=_ROWS, source_hash="h7")
            mine = tv.served_rows(conn, TENANT, table_key="tbl_rate_f")
            theirs = tv.served_rows(conn, "longchau", table_key="tbl_rate_f")
        assert len(mine) == 1 and mine[0]["tenant_id"] == TENANT
        assert theirs == []

    def test_an_empty_tenant_is_refused_rather_than_read_as_everyone(self):
        with kb_connection() as conn, pytest.raises(ValueError):
            tv.served_rows(conn, "")


class TestDocQualityFlags:
    """The measurement gap R-1 opens with: doc 227 reported ``broken_ratio=0.0``
    while four of its annex grids carried invented rates."""

    def test_a_broken_table_lands_on_the_document_row(self):
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO kb_document (collection_id, content, title) "
                    "VALUES (%s, %s, 'd') RETURNING id",
                    (_collection(conn), SOURCE_227))
                document_id = int(cur.fetchone()["id"])
            written = doc_quality.record_table_flags(conn, document_id, verdicts=[
                _verify(_grid_filled(), source="4",
                        provenance=tv.GRID_SOURCE_FILLED),
                _verify(_grid_raw(), provenance=tv.GRID_SOURCE_FILLED)])
            with conn.cursor() as cur:
                cur.execute("SELECT quality_flags, broken_space_ratio FROM kb_document "
                            "WHERE id = %s", (document_id,))
                stored = dict(cur.fetchone())
        tables = stored["quality_flags"][doc_quality.TABLES_FLAG]
        assert written[doc_quality.TABLES_FLAG]["flagged"] == 1
        assert (tables["total"], tables["flagged"]) == (2, 1)
        assert tables["reasons"] == {tv.REASON_DUPLICATE_RUN: 1}
        assert tables["report_only"] is True, "these counts measure the PARSER"
        assert tables["findings"], "the row says WHY, not just how many"

    def test_the_flags_merge_instead_of_replacing_the_content_measurements(self):
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO kb_document (collection_id, content, title) "
                    "VALUES (%s, %s, 'd') RETURNING id",
                    (_collection(conn), SOURCE_227))
                document_id = int(cur.fetchone()["id"])
            doc_quality.write_terminal_status(conn, document_id, base_status="ready",
                                              provenance=None)
            doc_quality.record_table_flags(
                conn, document_id,
                verdicts=[_verify(_grid_filled(), source="4",
                                  provenance=tv.GRID_SOURCE_FILLED)])
            with conn.cursor() as cur:
                cur.execute("SELECT quality_flags, status FROM kb_document "
                            "WHERE id = %s", (document_id,))
                stored = dict(cur.fetchone())
        flags = stored["quality_flags"]
        assert "body_chars" in flags and doc_quality.TABLES_FLAG in flags
        assert stored["status"] == "ready", (
            "a table finding is a FLAG, not a hold: 27.1 % of the corpus trips the "
            "rule on today's rendering and 98.7 % of that is the parser's doing")

    def test_no_tables_means_no_write(self):
        with kb_connection() as conn:
            assert doc_quality.record_table_flags(conn, 1, verdicts=[]) == {}
