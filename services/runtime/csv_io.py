"""ONE robust CSV/TSV reader shared by every teams/new tabular entrypoint.

Why this module exists (root-cause fix, CLAUDE.md §4.1 DRY): there used to be THREE
divergent CSV readers with three different robustness levels —

  * ``preview._read_csv_sample``      — FIRST-non-error selection (WEAKEST): a UTF-8
        comma file garbles to ONE column because ``(utf-16,'\\t')`` / ``(utf-8-sig,'\\t')``
        "succeeds" as a single column and wins before comma is ever tried.
  * ``_intake_sampling._read_csv_full`` — MAX-column selection (ROBUST).
  * ``_intake_dry_run_read._read_csv_capped`` — first-with->1-col (MEDIUM).

So the column PICKER could show 1 garbled column while the dry-run/RUN used N columns
on the SAME upload (a latent wrong-column class; the uc10 UTF-16/TAB file only passed
by luck of loop order). This module promotes the MAX-column logic to the single source
of truth so the picker, join-inference, and dry-run/run all agree on encoding+delimiter.

Lives in ``services.runtime`` (the lowest shared layer) so both ``runtime.preview`` and
the ``services.api`` intake modules can import it without an import cycle or a
runtime→api layering inversion.
"""
from __future__ import annotations

import io
import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING

# xlsx zip/xml metadata readers (styles, merges, sheet path) — split out for the LOC budget;
# re-exported so ``from services.runtime.csv_io import read_merged_ranges`` keeps working.
from services.runtime._csv_io_xlsx import (  # noqa: F401
    _A1_CELL_RE,
    _MERGE_BLOCK_RE,
    _MERGE_CHUNK,
    _MERGE_REF_RE,
    _XLSX_META_MAX_BYTES,
    XlsxPartTooLarge,
    _cell_xf_flags,
    _col_letters_to_index,
    _iter_merge_refs,
    _parse_a1_range,
    _parse_meta_xml,
    _resolve_sheet_xml_path,
    _xlsx_opener,
    open_workbook, read_merged_ranges,
    read_row_styles,
)
from services.runtime._csv_io_values import columns_with_values

if TYPE_CHECKING:  # pragma: no cover - typing only
    import pandas as pd

logger = logging.getLogger(__name__)

# Widest encoding+separator grid, ordered most-common-first (UTF-16-LE BI/portal exports,
# UTF-8-with-BOM, plain UTF-8, then Latin-1 as a never-fails fallback). Selection is by
# MAX column count, NOT loop order — so order here is only a tie-breaker.
CSV_ENCODINGS: tuple[str, ...] = ("utf-8-sig", "utf-16", "utf-8", "latin-1")
CSV_SEPARATORS: tuple[str, ...] = (",", "\t", ";", "|")

# When (encoding, delimiter) must be DETECTED, score the 4×4 grid on a bounded SAMPLE of
# rows rather than reading every combo IN FULL (the old behaviour read a large export up to
# 16× → OOM'd a ~600MB portal CSV on the run path). encoding + delimiter are file-wide
# constants and the selection score is fixed by the header + first rows, so a sampled
# detection picks the SAME combo; the winner is then read once in full.
_DETECT_SAMPLE_ROWS: int = 1000

# Sentinel distinguishing "header not passed" (run auto-detection) from an explicit
# ``header=None`` (read the RAW grid — a legitimate, common request the picker/transformer
# make to do their own header detection). A plain ``None`` default cannot tell these apart.
_UNSET = object()


def read_csv_robust(
    source: "str | Path | io.BytesIO | bytes",
    *,
    max_rows: int | None = None,
    dtype: "type | str | None" = None,
    on_bad_lines: str = "error",
    encoding: str | None = None,
    sep: str | None = None,
) -> "pd.DataFrame":
    """Read a CSV/TSV into a DataFrame, auto-detecting encoding + delimiter by picking the
    read that yields the MOST columns (a real table has > 1 column).

    This is the SINGLE robust reader behind the column picker, join-inference, and the
    dry-run/run — they all agree on encoding+delimiter because they all call this.

    NOT tidied. Unlike ``read_excel_robust`` (which trims a trailing footer and drops empty
    unnamed columns on a named-header read), a CSV is returned exactly as parsed: a
    ``TỔNG TIỀN`` total row and blank ``Unnamed: N`` columns SURVIVE here. So the same table
    uploaded as ``.csv`` and as ``.xlsx`` yields different frames — a known, deliberate
    divergence tracked in ``docs/techdebt/TECHDEBT.md`` (TD-0179), not an accident: a CSV has
    no layout metadata (styles, merges) to ground the heuristic, and ``read_csv_robust``
    serves far more callers, so trimming here needs its own spec + blast-radius review.

    Parameters
    ----------
    source
        A filesystem path (``str``/``Path``), an ``io.BytesIO``, or raw ``bytes``. A
        BytesIO/bytes is re-seeked to 0 before every attempt, so the caller need not
        rewind it.
    max_rows
        Row cap (``nrows``). ``None`` reads the whole file (callers cap their own bytes
        and file size upstream).
    dtype
        Passed straight to ``pandas.read_csv``. ``str`` forces every column to string
        (join-key inference, which compares string values); ``None`` keeps native dtypes
        (dry-run golden compare, which needs real numerics).
    on_bad_lines
        ``pandas.read_csv``'s bad-line policy. ``"skip"`` for tolerant reads (join
        inference over messy exports); ``"error"`` (the default) elsewhere.
    encoding, sep
        Optional EXPLICIT format overrides for a caller that already KNOWS the file's
        format (e.g. the tax-reconciliation BI export is always UTF-16-LE/TAB). When BOTH
        are given the detection grid is bypassed and the file is read once with exactly
        that ``(encoding, sep)`` — so a domain's configured behavior is honored, not
        re-guessed. Giving only one narrows the corresponding grid axis to that single
        value while the other axis is still detected by MAX-column selection. ``None``/
        ``None`` (the default) keeps the full auto-detection used by the intake path.

    Raises
    ------
    ValueError
        When no (encoding, separator) combination parses at all.
    """
    import pandas as pd

    # Detection reads a bounded SAMPLE per combo (not the whole file 16×) — see
    # ``_DETECT_SAMPLE_ROWS``. The winning combo is read in full once, below.
    detect_rows = (
        _DETECT_SAMPLE_ROWS if max_rows is None else min(max_rows, _DETECT_SAMPLE_ROWS)
    )
    best, best_combo = _detect_format(
        source,
        encoding=encoding,
        sep=sep,
        detect_rows=detect_rows,
        dtype=dtype,
        on_bad_lines=on_bad_lines,
    )
    # The sample already covered everything the caller asked for → it IS the result.
    if max_rows is not None and max_rows <= detect_rows:
        return best
    # Read the full file ONCE with the detected (encoding, delimiter) — memory holds a
    # single DataFrame instead of up to 16 full parses (the OOM the run path hit).
    # encoding + delimiter are file-wide constants, so the sample-detected combo is the
    # correct format; if the full read still fails (e.g. a bad data row past the sample
    # under on_bad_lines="error"), that error PROPAGATES — fail loud, never silently
    # truncate to the sample — matching the old grid (which also surfaced a bad line).
    det_encoding, det_sep = best_combo
    buf = _rewound(source)
    return pd.read_csv(
        buf,
        encoding=det_encoding,
        sep=det_sep,
        dtype=dtype,
        nrows=max_rows,
        on_bad_lines=on_bad_lines,
    )


def _detect_format(
    source: "str | Path | io.BytesIO | bytes",
    *,
    encoding: str | None = None,
    sep: str | None = None,
    detect_rows: int = _DETECT_SAMPLE_ROWS,
    dtype: "type | str | None" = None,
    on_bad_lines: str = "error",
) -> "tuple[pd.DataFrame, tuple[str, str]]":
    """Detect ``(encoding, separator)`` by reading a bounded SAMPLE and picking the read
    that yields the MOST columns (the MAX-column heuristic shared by every entrypoint).

    Returns ``(sample_frame, (encoding, separator))`` — the sampled frame is reused by
    :func:`read_csv_robust` for its ``max_rows <= detect_rows`` shortcut. This is the
    SINGLE place the encoding+delimiter grid is scored, so the pandas reader AND the
    large-file gateway (``perf.table_io``) detect IDENTICALLY — no second guess.
    """
    import pandas as pd

    # Honor an explicit override by collapsing the corresponding grid axis to the one
    # known value; an un-overridden axis keeps the full MAX-column detection grid. This is
    # how a domain that knows its export format (bi_transformer) routes through the SAME
    # reader without re-guessing — instead of duplicating the bare ``pd.read_csv`` call.
    encodings = (encoding,) if encoding is not None else CSV_ENCODINGS
    separators = (sep,) if sep is not None else CSV_SEPARATORS

    best: "pd.DataFrame | None" = None
    best_combo: "tuple[str, str] | None" = None
    best_score: "tuple[int, int, int] | None" = None
    last_error: Exception | None = None
    for encoding in encodings:
        # ``latin-1`` decodes ANY byte stream (never raises), so it is the never-fails
        # FALLBACK — but it MIS-decodes a UTF-16/UTF-8 file (garbled headers like
        # ``ÿþS``, phantom NUL-interleaved rows) while often TYING the correct read on
        # column count. Rank a strict-decoding read ABOVE latin-1 so a tie on columns is
        # broken toward the correctly-decoded parse, not left to grid order (defensive:
        # the correct read already wins today, this makes the guarantee explicit).
        strict_decode = encoding != "latin-1"
        for sep in separators:
            buf = _rewound(source)
            try:
                df = pd.read_csv(
                    buf,
                    encoding=encoding,
                    sep=sep,
                    dtype=dtype,
                    nrows=detect_rows,
                    on_bad_lines=on_bad_lines,
                )
            except (ValueError, UnicodeDecodeError, OSError, pd.errors.ParserError) as exc:
                last_error = exc
                continue
            # Selection key: (clean_header, column_count, strict_decode), compared as a
            # tuple so EACH dimension only breaks a tie in the one above it.
            #
            #   1. clean_header — the PRIMARY guard (P2-B over-split fix). A correctly
            #      split HEADER should NOT still contain another candidate delimiter that
            #      is ITSELF a real structural separator of the file. If a true 2-col
            #      ``Ma;Ten, viet, tat`` header is mis-read under ``sep=','`` (3 garbage
            #      cols: ``Ma;Ten`` / `` viet`` / `` tat``) it would win on raw column
            #      count alone, so we DEMOTE it: a header cell (``Ma;Ten``) still carries
            #      the ``;``, and ``;`` splits the WHOLE file (header + every data row)
            #      consistently — proof ``;`` is the real delimiter and ``,`` over-split.
            #      The clean ``;`` parse keeps ``clean_header=1`` and wins.
            #   2. column_count — MAX columns: the right delimiter splits a real table
            #      into > 1 column, so among equally-clean parses the widest wins.
            #   3. strict_decode — break a full tie toward the correctly-decoded parse
            #      (utf-16/utf-8 over the never-fails latin-1 fallback).
            #
            # ``>`` keeps the FIRST best on a full tie, so the encoding/sep grid order
            # remains the final, stable tie-breaker.
            score = (
                1 if _header_is_clean(df, sep) else 0,
                df.shape[1],
                1 if strict_decode else 0,
            )
            if best_score is None or score > best_score:
                best = df
                best_combo = (encoding, sep)
                best_score = score
    if best is None or best_combo is None:
        raise ValueError(f"cannot read CSV upload (no encoding/delimiter parsed): {last_error}")
    return best, best_combo


def detect_csv_format(
    source: "str | Path | io.BytesIO | bytes",
    *,
    max_rows: int | None = None,
    dtype: "type | str | None" = None,
    on_bad_lines: str = "error",
) -> "tuple[str, str]":
    """Return the DETECTED ``(encoding, separator)`` for ``source`` — the format the
    pandas reader WOULD pick, by the same MAX-column scoring, reading only a bounded
    sample. Factored out so the large-file gateway (``perf.table_io``) reuses the ONE
    detection (it then streams the file to Parquet via polars with this exact format),
    instead of re-implementing or re-guessing encoding/delimiter."""
    detect_rows = (
        _DETECT_SAMPLE_ROWS if max_rows is None else min(max_rows, _DETECT_SAMPLE_ROWS)
    )
    _best, combo = _detect_format(
        source, detect_rows=detect_rows, dtype=dtype, on_bad_lines=on_bad_lines
    )
    return combo


def _header_is_clean(df: "pd.DataFrame", chosen_sep: str) -> bool:
    """True unless this parse OVER-SPLIT a real ``other``-delimited table (P2-B guard).

    "Most columns wins" mis-fires when a column NAME contains commas: a true 2-col
    ``Ma;Ten, viet, tat`` file read under ``sep=','`` yields THREE cols
    (``['Ma;Ten', ' viet', ' tat']``) and would beat the correct ``;`` parse (2 cols) on
    raw column count. The over-split has two tells; this guard fires when tell #1 holds
    together with EITHER tell #2 or tell #3 (so an innocent wide table is never demoted):

      1. A HEADER cell still contains another candidate delimiter (``'Ma;Ten'`` keeps the
         ``;``) — a correctly split header would have consumed it. (The task's rule.)
      2. The over-split is RAGGED: the data don't carry the chosen delimiter, so every
         row is crammed into the first column and the trailing columns are NaN. A genuine
         N-column table fills its columns; an over-split one leaves phantom empty columns.
      3. A competing delimiter splits the whole file CONSISTENTLY into a NARROWER table:
         the FIRST parsed column still contains that delimiter on the header AND on (a
         strong majority of) the data rows, i.e. the chosen delimiter ignored a real
         structural separator and over-split everything past it. This catches the case
         where the data ALSO carry commas (so the over-split is well-filled, not ragged).

    Requiring tell #1 plus (#2 or #3) means: a header name that legitimately contains the
    other delimiter but whose table is a true, well-filled wide table is NOT penalised —
    only the narrow-real-table-blown-wide case is. Returns True (clean) otherwise; a
    1-column or header-only frame is clean by construction (column-count handles those)."""
    others = [s for s in CSV_SEPARATORS if s != chosen_sep]
    columns = [str(c) for c in df.columns]
    chosen_cols = len(columns)
    if chosen_cols <= 1:
        return True

    # Tell #1: which OTHER delimiters survive in some HEADER cell? (None → clean split.)
    surviving = [o for o in others if any(o in c for c in columns)]
    if not surviving:
        return True

    body = df.head(50)
    n_rows = len(body)
    if n_rows == 0:
        return True  # header-only: can't judge ragged/consistency → treat as clean

    # Tell #2: ragged over-split — phantom columns are mostly NaN. A real N-column table
    # fills most cells; the chosen delimiter stranding data in column 0 leaves the rest
    # empty. ``> 0.5`` empty sits well above any genuinely-sparse-but-real table.
    n_cells = n_rows * chosen_cols
    empty_cells = int(body.isna().to_numpy().sum())
    if empty_cells > 0.5 * n_cells:
        return False

    # Tell #3: a surviving delimiter is the REAL separator — it appears in the first
    # column's header AND a strong majority of the first column's data cells, i.e. the
    # chosen delimiter under-split a narrower table. (Well-filled over-split case.)
    first_header = columns[0]
    first_col = [str(v) for v in body.iloc[:, 0].tolist()]
    threshold = max(2, int(0.8 * (n_rows + 1)))  # header + rows; ≥80% must keep it
    for o in surviving:
        if o not in first_header:
            continue
        present = 1 + sum(1 for v in first_col if o in v)  # +1 for the header cell
        if present >= threshold:
            return False
    return True


def _rewound(source: "str | Path | io.BytesIO | bytes") -> "str | Path | io.BytesIO":
    """Return a fresh, position-0 readable for one ``read_csv`` attempt.

    A path passes through unchanged (pandas opens it fresh each call). A ``BytesIO`` is
    seeked to 0 and reused (so a single buffer survives the whole detection grid). Raw
    ``bytes`` are wrapped in a fresh ``BytesIO`` per call (cheap, no shared cursor)."""
    if isinstance(source, (str, Path)):
        return source
    if isinstance(source, (bytes, bytearray)):
        return io.BytesIO(bytes(source))
    # io.BytesIO (or any seekable file-like): rewind so the next attempt reads from the top.
    source.seek(0)
    return source


def read_excel_robust(
    source: "str | Path | io.BytesIO | bytes",
    *,
    max_rows: int | None = None,
    dtype: "type | str | None" = None,
    detect_header: bool = True,
    header: "int | list[int] | None | object" = _UNSET,
    skiprows: int | None = None,
    sheet_name: "int | str" = 0,
):
    """Read an XLSX/XLS into a DataFrame the SAME way every teams/new entrypoint should.

    Two robustness guarantees shared by the picker, join-inference, dry-run, and the
    Mode-B/portal RUN reader so they never diverge on the SAME upload:

    * **Streaming calamine engine** (Rust) keeps a 40 MB+ workbook off the heap on the
      2 Gi api/worker pod, with the default openpyxl engine as the fallback where calamine
      is unavailable (e.g. local dev) — the established pattern across the intake readers.
    * **Header-row detection** (``detect_header``): CQT/tax exports carry blank/title rows
      ABOVE the real column header (validated: CQT data starts at row 6). When enabled
      (default) the reader locates the first "full" row and uses it as the header so the
      column names are real — consistent with ``read_frame_from_bytes`` (join-inference).
      Pass ``detect_header=False`` to force ``header=0`` (a caller that already knows the
      header is at row 0, or that needs the raw grid).

    Parameters
    ----------
    header
        Explicit pandas ``header`` (e.g. ``None`` for a RAW GRID where the caller does its
        OWN header detection — the tax-reconciliation picker + transformer read the
        unnamed grid and place columns themselves). When supplied it WINS over
        ``detect_header`` (no auto-detection runs). Left unset → the ``detect_header``
        behavior above applies.
    skiprows
        Forwarded to ``pandas.read_excel`` (the CQT transformer skips 5 title rows). Only
        meaningful with an explicit ``header`` (raw-grid read); ``None`` omits it.
    sheet_name
        The sheet to read — position or exact name (spec excel-multi-sheet-selection). Header
        detection, merges and styles all run on THIS sheet. A name the workbook lacks raises
        ``ValueError`` (never a silent first-sheet read); resolve a user/pattern choice to an
        exact name with ``services.runtime.excel_sheets`` first.

    A multi-row header (a LIST of row indices — either caller-supplied or auto-detected
    from vertical-merge metadata) is flattened to plain string column names via a
    TWO-PASS read: pass 1 reads only the header rows with ``dtype=str`` (so a
    date-looking header cell like ``"06/07/2026"`` never becomes a ``Timestamp``); pass 2
    reads the data rows with the caller's ``dtype``. The N header cells at each column
    are joined by a single space, ``NaN``/empty cells are skipped (a vertical-merge
    lower cell reads as ``NaN``, so ``"STT"``/``NaN`` collapses to ``"STT"``), and a
    fully-empty column becomes ``"Unnamed: <index>"`` (pandas convention).

    ``source`` may be a path, raw ``bytes``, or a ``BytesIO`` (rewound per read)."""
    import pandas as pd

    if header is not _UNSET:
        header_row: "int | list[int] | None" = header  # caller-controlled
    elif detect_header:
        header_row = detect_excel_header_row(source, sheet_name=sheet_name)
    else:
        header_row = 0

    # A list-header of length 1 is equivalent to the single-row path — normalise so the
    # two-pass path is only taken when it earns its keep (avoid a pointless extra read).
    if isinstance(header_row, (list, tuple)) and len(header_row) == 1:
        header_row = int(header_row[0])
    multi = isinstance(header_row, (list, tuple)) and len(header_row) > 1

    def _read(engine: str | None):
        if multi:
            # PASS 1: read ONLY the header rows with NATIVE dtypes (NO ``dtype=str``) so a
            # real Excel DATE header cell stays a ``datetime``/``Timestamp`` — ``_flatten_
            # header_grid`` (via ``_header_cell_text``) then renders it as the human
            # ``dd/MM/yyyy`` (a weekly-schedule ``"Thứ 2 06/07/2026"``), NOT the ISO
            # ``str(Timestamp)`` ``"2026-07-06 00:00:00"``. Forcing ``dtype=str`` here would
            # stringify the date to ISO BEFORE the flatten could format it (the bug the
            # schedule E2E exposed). A text-date header ("06/07/2026") stays a string and
            # passes through unchanged.
            assert isinstance(header_row, (list, tuple))  # for mypy; multi ⇒ list/tuple
            hend = max(int(r) for r in header_row)
            hkwargs: dict = {"header": None, "nrows": hend + 1, "sheet_name": sheet_name}
            if engine is not None:
                hkwargs["engine"] = engine
            hdf = pd.read_excel(_rewound(source), **hkwargs)
            hgrid = [hdf.iloc[int(r)].tolist() for r in header_row]
            names = _flatten_header_grid(hgrid)

            # PASS 2: read the data rows (header=None so pandas does not consume
            # another row as header). Skip past the header block via ``skiprows`` plus
            # any caller-supplied ``skiprows`` (keeps the CQT raw-grid caller happy).
            dkwargs: dict = {
                "header": None,
                "skiprows": (skiprows or 0) + hend + 1,
                "sheet_name": sheet_name,
            }
            if max_rows is not None:
                dkwargs["nrows"] = max_rows
            if dtype is not None:
                dkwargs["dtype"] = dtype
            if engine is not None:
                dkwargs["engine"] = engine
            ddf = pd.read_excel(_rewound(source), **dkwargs)
            # Column-count mismatch is a fail-loud condition (a caller-supplied
            # header list that names FEWER columns than the sheet has would silently
            # drop trailing columns via a Python assignment — reject explicitly).
            if len(names) != len(ddf.columns):
                raise ValueError(
                    f"multi-row header produced {len(names)} names but data has "
                    f"{len(ddf.columns)} columns"
                )
            ddf.columns = names
            return ddf

        # Single-row (or explicit ``None``) header — the original path, unchanged.
        buf = _rewound(source)
        kwargs: dict = {"nrows": max_rows, "header": header_row, "sheet_name": sheet_name}
        if dtype is not None:
            kwargs["dtype"] = dtype
        if skiprows is not None:
            kwargs["skiprows"] = skiprows
        if engine is not None:
            kwargs["engine"] = engine
        return pd.read_excel(buf, **kwargs)

    try:
        df = _read("calamine")
    except (ImportError, ValueError):
        # calamine missing (ImportError) or it rejected this workbook (ValueError) →
        # fall back to the default engine. A genuinely corrupt file re-raises here and
        # the caller maps it to its own user-facing error.
        df = _read(None)
    # A RAW grid (``header=None``) is positional — the CQT transformer places columns by
    # index — so only a named-header read is tidied. A read cut short by ``max_rows`` never
    # reached the end of the table, so the footer is only trimmed on a complete read.
    if header_row is None:
        return df
    filled = _filled_mask(df)
    # TD-0173: which columns hold data is judged over the WHOLE data region of the sheet
    # (before the footer trim), the same for a row-capped read and a full one — so the
    # picker (capped) and the run (full) keep the SAME ``Unnamed: N`` columns.
    has_value = filled.any(axis=0)
    trimmed = 0
    if max_rows is None or len(df) < max_rows:
        end = _table_end(filled, df)
        if end < len(df):
            # The trim is a HEURISTIC on a heuristically-detected header, so never let it
            # drop rows silently: log the count (never cell values — an upload is untrusted
            # customer data) and report it on the frame (TD-0174, ``TRIMMED_ROWS_ATTR``).
            trimmed = len(df) - end
            logger.info("excel tidy: trimmed %d trailing footer row(s)", trimmed)
            df = df.iloc[:end]
    else:
        has_value = _whole_sheet_has_value(
            source, df, has_value, header_row=header_row, skiprows=skiprows,
            sheet_name=sheet_name,
        )
    tidy = _drop_empty_unnamed_columns(df, has_value)
    if len(tidy.columns) < len(df.columns):
        logger.info(
            "excel tidy: dropped %d empty unnamed column(s)",
            len(df.columns) - len(tidy.columns),
        )
    tidy.attrs[TRIMMED_ROWS_ATTR] = trimmed
    return tidy


#: ``DataFrame.attrs`` key: footer rows ``read_excel_robust`` cut under the table (TD-0174)
#: — read with ``trimmed_rows(frame)``; the dry-run surfaces it so a wrong trim is visible.
TRIMMED_ROWS_ATTR = "csv_io.trimmed_rows"


def trimmed_rows(frame) -> int:
    """Footer rows the tidy pass cut from ``frame`` (0 for a CSV / raw grid / no trim)."""
    attrs = getattr(frame, "attrs", None)
    return int(attrs.get(TRIMMED_ROWS_ATTR, 0)) if isinstance(attrs, dict) else 0


def _is_unnamed(name) -> bool:
    return isinstance(name, str) and name.startswith("Unnamed: ")


def _whole_sheet_has_value(source, df, has_value, *, header_row, skiprows, sheet_name):
    """``has_value`` for a ROW-CAPPED read, completed from the rest of the sheet for every
    ``Unnamed: N`` column the capped rows left blank (TD-0173). xlsx: one streamed scan
    (``columns_with_values``); otherwise a column-limited pandas read. Unknowable → keep the
    capped judgement, with a WARNING (the picker may then hide a column the run keeps)."""
    import pandas as pd

    blank = {i for i, name in enumerate(df.columns) if not has_value[i] and _is_unnamed(name)}
    if not blank:
        return has_value
    last_header = max(header_row) if isinstance(header_row, (list, tuple)) else int(header_row)
    first_row = (skiprows or 0) + last_header + 1
    found = columns_with_values(source, sheet_name=sheet_name, first_row=first_row, columns=blank)
    if found is None:
        try:
            rest = pd.read_excel(
                _rewound(source), header=None, skiprows=first_row, usecols=sorted(blank),
                sheet_name=sheet_name, dtype=str,
            )
            found = {
                sorted(blank)[j] for j, filled in enumerate(_filled_mask(rest).any(axis=0))
                if filled
            }
        except (ImportError, ValueError, OSError) as exc:
            logger.warning("excel tidy: cannot judge %d blank unnamed column(s) past the "
                           "row cap (%s) — judged on the capped rows only", len(blank), exc)
            return has_value
    out = has_value.copy()
    for i in found:
        out[i] = True
    return out


def _filled_mask(df):
    """``numpy`` bool grid: the cell holds a value (not NaN/None, not a blank string)."""
    import pandas as pd

    # copy=True: under pandas copy-on-write ``to_numpy`` can hand back a READ-ONLY view,
    # and the blank-string pass below writes into the grid in place.
    mask = df.notna().to_numpy(copy=True)
    for i in range(df.shape[1]):
        col = df.iloc[:, i]
        if pd.api.types.is_object_dtype(col) or pd.api.types.is_string_dtype(col):
            mask[:, i] &= col.astype(str).str.strip().ne("").to_numpy()
    return mask


#: Below this many body rows a footer cannot be told apart from data — only blanks go.
_FOOTER_MIN_ROWS = 5
#: A column filled in at least this share of rows is a CORE column of the table body. A
#: majority, not ~all: the footer and subtotal rows being judged are themselves counted,
#: which on a small table pulls even the STT column well under 90%.
_CORE_FILL_RATE = 0.5


#: Normalized (accent/case/space-stripped) PREFIXES a footer line opens with. Matching the
#: START keeps ``Nội dung tổng hợp`` (a data cell) from reading as a total.
_FOOTER_MARKERS = (
    "tong", "cong", "sodu", "luyke", "tichluy",              # totals / balances
    "nguoilap", "nguoiduyet", "ketoan", "giamdoc", "truongphong", "phutrach",  # signatures
    "chungtu", "ghichu", "luuy", "closingbalance", "total", "subtotal", "grandtotal",
)


def _is_footer_row(filled, df, row: int, key_col: int) -> bool:
    """A SPARSE row is footer only with a REASON, never on fill-rate alone (fill-rate alone
    silently deletes a real but thin data row):

      • its KEY column — the first core column, the ``STT`` / ``Mã`` a data row always
        carries — is empty, so it is not a record; or
      • one of its cells opens with a footer marker (``TỔNG``, ``Số dư``, ``Người lập``…).

    A thin row that still has its key and says nothing footer-like STAYS data."""
    if not filled[row, key_col]:
        return True
    if df is None:
        return False
    from services.runtime.text_utils import alnum_key_vi

    for col in range(df.shape[1]):
        if not filled[row, col]:
            continue
        if alnum_key_vi(str(df.iloc[row, col])).startswith(_FOOTER_MARKERS):
            return True
    return False


def _table_end(filled, df=None) -> int:
    """Rows to keep: cut the trailing FOOTER under the table body — blank rows and rows
    filling under half of the CORE columns (filled in most rows): a ``TỔNG TIỀN |
    23,829,159,358 | …`` total, ``Số dư cuối kỳ``, signature / "chứng từ được xuất tự
    động" lines. Only the trailing block goes (a mid-table subtotal stays), never more than
    half the rows, and a table under ``_FOOTER_MIN_ROWS`` rows or with <2 core columns
    only loses trailing blank rows. The block is scanned as a WHOLE up to the first row that
    fills every core column (that row is data) — a footer line spread over exactly half the
    core columns must not shield the rows above it. Being sparse is NOT enough to be cut:
    ``_is_footer_row`` also wants a reason (no key cell, or a footer marker), so a real but
    thin data row is not silently deleted. ``df`` supplies the cell text for the marker
    test; without it only the key-cell test applies."""
    end = len(filled)
    row_any = filled.any(axis=1)
    while end > 0 and not row_any[end - 1]:
        end -= 1
    if end < _FOOTER_MIN_ROWS:
        return end
    core = filled[:end].mean(axis=0) >= _CORE_FILL_RATE
    n_core = int(core.sum())
    if n_core < 2:
        return end
    core_filled = filled[:end][:, core].sum(axis=1)
    floor = end // 2
    # Scan the whole trailing BLOCK, do not stop at the first row that meets the fill bar:
    # a signature line spread over exactly half the core columns (``Người lập biểu`` +
    # ``Kế toán trưởng``) would otherwise SHIELD the ``TỔNG`` row above it and leave the
    # footer inside the table — a downstream sum/join then double-counts it (measured on a
    # real overtime sheet: core_filled ``[4, 1, 2]`` with ``n_core=4`` trimmed NOTHING).
    # A row that fills EVERY core column is data, and the footer cannot reach above it, so
    # that is where the scan stops. Rows in between only go when the block also holds a row
    # clearly under the bar — a lone half-filled LAST row stays data (it is the other
    # failure mode: trimming a real but sparse row).
    key_col = int(core.argmax())  # first core column — the key a data row always carries
    cut: "int | None" = None
    i = end
    while i > floor:
        row_fill = int(core_filled[i - 1])
        if row_fill == n_core:
            break
        if row_fill * 2 < n_core and _is_footer_row(filled, df, i - 1, key_col):
            cut = i - 1
        i -= 1
    return cut if cut is not None else end


def _drop_empty_unnamed_columns(df, has_value):
    """Drop header-less ``Unnamed: N`` columns with no value — the blank left margin of a
    table indented to column B/C, and the spacer columns a horizontally merged cell leaves
    behind (a bank statement merges ``NGÀY GIAO DỊCH`` over D–F on the header AND every data
    row). A named column, or an unnamed one holding data, stays; ≥1 column always survives.
    ``has_value`` covers the whole data region of the sheet (``read_excel_robust``), so a
    ``max_rows`` sample keeps exactly the columns the full read keeps (TD-0173)."""
    if len(df.columns) == 0:
        return df
    keep = [
        i for i, name in enumerate(df.columns) if has_value[i] or not _is_unnamed(name)
    ] or [0]
    return df if len(keep) == len(df.columns) else df.iloc[:, keep]


HEADER_SCAN_ROWS = 50
"""Rows scanned for the header. Document-style sheets (quốc hiệu, kính gửi, căn cứ…)
routinely put 15-25 prose rows above the table, so the old 12-row window missed it."""


def detect_excel_header_row(
    source: "str | Path | io.BytesIO | bytes", max_scan: int = HEADER_SCAN_ROWS,
    *, sheet_name: "int | str" = 0,
) -> "int | list[int]":
    """Header row(s) of an xlsx — an ``int`` for a single-row header (the normal case) or
    a ``list[int]`` for a multi-row header (a Vietnamese business-form pattern: vertical
    merges on identifier columns + separate label/date rows for pivot dimensions).

    Many sheets are laid out like a DOCUMENT above the table (title, quốc hiệu, a
    ``Nhãn: giá trị`` info block, notes) — CQT exports included (data starts at row 6).
    The header START is the first row that opens a TABLE REGION (``_locate_table_start``):
    ≥2 filled cells, no ``label:`` cells, and followed by consecutive rows whose cells sit
    inside its column span; among the first few rows of that region the most header-like
    one wins (no number/date cells, bordered, bold/filled — so an info row laid out like a
    table yields to the real header). Width alone is not trusted — an info block can be
    wider than the table, and a header with a blank cell is narrower than its data rows. When no row
    qualifies we fall back to the FIRST 'full' row with only sparser rows above it. Then, if the
    xlsx merged-range metadata contains a VERTICAL merge starting at that start row
    (``r0 == start AND r1 > start``), the header block is treated as spanning ``start``
    through the maximum such ``r1`` and a LIST of row indices is returned. Otherwise a
    plain ``int`` is returned (single-row header, backwards-compatible).

    The end index is capped by both ``max_scan-1`` and the last row actually read, so a
    malformed workbook (e.g. an entire column merged full-height) cannot drag data rows
    into the header block. A read error (unsupported engine, corrupt file, .xls without
    merge XML) degrades to ``0`` — header detection must never be the thing that raises.

    Accepts a path / bytes / BytesIO so the run reader (which holds raw object bytes)
    and the api readers share one detector."""
    import pandas as pd

    def _read(engine: str | None):
        buf = _rewound(source)
        kwargs: dict = {"header": None, "nrows": max_scan, "dtype": str, "sheet_name": sheet_name}
        if engine is not None:
            kwargs["engine"] = engine
        return pd.read_excel(buf, **kwargs)

    try:
        raw = _read("calamine")
    except (ImportError, ValueError):
        try:
            raw = _read(None)
        except (ValueError, OSError):
            return 0
    except OSError:
        return 0

    def _filled_cols(idx: int) -> "set[int]":
        row = raw.iloc[idx]
        out: "set[int]" = set()
        for c in range(len(row)):
            v = row.iloc[c]
            if v is None:
                continue
            if isinstance(v, float) and v != v:  # NaN
                continue
            if str(v).strip() == "":
                continue
            out.add(c)
        return out

    n = len(raw)
    if n == 0:
        return 0
    cols_at = [_filled_cols(i) for i in range(n)]
    widths = [len(cs) for cs in cols_at]
    full = max(widths)
    if full < 2:
        return 0
    texts = [
        [str(raw.iloc[i].iloc[c]).strip() for c in sorted(cols_at[i])] for i in range(n)
    ]
    table_start = _locate_table_start(
        cols_at, texts, read_row_styles(source, n, sheet_name=sheet_name)
    )
    if table_start is not None:
        header_start = table_start
    else:
        first_full = next((i for i, w in enumerate(widths) if w >= full), 0)
        # Only treat it as an offset header when the rows ABOVE are clearly sparser
        # (title/blank) — otherwise a normal header-at-row-0 file keeps header=0.
        if first_full > 0 and all(widths[i] < full for i in range(first_full)):
            header_start = first_full
        else:
            header_start = 0

    # (1) Multi-row header via merged-range metadata: a VERTICAL merge starting AT
    # ``header_start`` and ending BELOW it means the header block spans rows
    # ``header_start`` → ``max(r1 among such merges)``. DETERMINISTIC (the workbook's own
    # xml) — a single-row header stays single-row.
    header_end = header_start
    for r0, _c0, r1, _c1 in read_merged_ranges(source, sheet_name=sheet_name, max_row=max_scan):
        if r0 == header_start and r1 > header_end:
            header_end = r1

    # (2) NO-MERGE sub-header fallback (the Vietnamese business-form pattern the merge path
    # misses): identity columns are VISUALLY centred across two rows (blank row-2 cell, NOT
    # a real merge), while a subset of columns (e.g. the weekday columns) carry a second
    # header line (the date). Extend the header block over consecutive rows below
    # ``header_start`` that are a SPARSE SUB-HEADER, GATED tightly so a normal first data
    # row never qualifies. A row ``s`` is a sub-header when ALL hold:
    #   • its filled columns are a NON-EMPTY PROPER SUBSET of the header-start columns
    #     (a sub-header sits UNDER the top headers; it never introduces a new column);
    #   • it is strictly sparser than the header start (``width(s) < full``);
    #   • a row below it RE-FILLS the columns the sub-header left blank (proving those are
    #     real data columns spanning two header lines — the identity cols). The row need
    #     NOT be denser than ``s``: in a SPARSE wide pivot (an overtime log — identity cols
    #     plus a few filled day cells) every data row is narrower than the date sub-header,
    #     and requiring density left the date row in the DATA (phantom rows on unpivot);
    #   • it READS DIFFERENTLY from the row below it (``_reads_differently``). Without this
    #     last gate, a table whose LAST column is filled only now and then (an optional
    #     ``Ghi chú``) has its first data rows eaten as a sub-header: each is a proper,
    #     sparser subset of the header, and the next row that DOES fill the note column
    #     satisfies "denser below" — so the column names come back as
    #     ``'STT 1 2' | 'Số hóa đơn HD00001 HD00002'`` and those data rows are GONE. A real
    #     sub-header line (``06/07/2026`` over shift codes) reads differently from the data
    #     under it; a sparse data row reads exactly like the next data row.
    # Only runs when the merge path found NO extension (``header_end == header_start``) so
    # the authoritative merge signal always wins.
    if header_end == header_start:
        top = cols_at[header_start]
        cell = _cell_text_maps(cols_at, texts)
        s = header_start + 1
        while s < n:
            sub = cols_at[s]
            # A sub-header fills ≥2 columns (a single stray cell is far more likely a section
            # label / sparse data row than a second header line) that are a PROPER SUBSET of
            # the top-row columns (it never introduces a new column).
            if len(sub) < 2 or not (sub < top):
                break
            blanks = top - sub  # header-start columns this sub-row leaves empty
            if not blanks:
                break
            # A row below must re-fill those blanks (⇒ they are data columns, and ``s`` is
            # a header line — not the last row). A sparse DATA row is rejected by the
            # ``_reads_differently`` gate below, not by density.
            refilled_below = any(blanks <= cols_at[d] for d in range(s + 1, n))
            if not refilled_below:
                break
            # A header LINE reads differently from the rows under it; a data row that just
            # left a sparse note column empty does not.
            if not _reads_differently(cell, cols_at, s):
                break
            header_end = s
            s += 1

    # Cap: never let the header block swallow rows we didn't scan (a full-height merged
    # column would otherwise report the whole sheet as header). ``n - 1`` is the last raw
    # index we actually inspected; ``max_scan - 1`` is the invariant safety cap.
    header_end = min(header_end, max_scan - 1, n - 1)
    if header_end > header_start:
        return list(range(header_start, header_end + 1))
    return header_start


#: Rows after the first table-opening row still considered for the header (info rows
#: laid out like a table can sit directly above the real header).
_HEADER_LOOKAHEAD = 3
_NUMBER_RE = re.compile(r"^[+-]?\(?\d[\d.,\s]*\)?%?$")
_DATE_RE = re.compile(r"^\d{1,4}[-/.]\d{1,4}([-/.]\d{1,4})?(\s.*)?$")
#: A bare year (``2025``) is a common pivot header label, not a data value.
_YEAR_RE = re.compile(r"^(19|20)\d\d(\.0)?$")


def _is_numeric_cell(text: str) -> bool:
    """The cell holds a NUMBER or a DATE (as opposed to prose). Purely about SHAPE — a bare
    year counts, unlike ``_is_value_like`` — so two rows can be compared cell-shape-wise."""
    return bool(_NUMBER_RE.match(text) or _DATE_RE.match(text))


def _is_value_like(text: str) -> bool:
    """A number / date cell — typical of data and info rows, rare in a column header. A
    bare year (``2025``) is excluded: it is a common pivot COLUMN LABEL, not a value.

    Only for judging ONE row on its own. Comparing two rows uses ``_is_numeric_cell``:
    the year carve-out would otherwise class a money column as "different" from itself
    (``1000`` numeric vs ``2000`` year) and wreck any row-to-row comparison."""
    if _YEAR_RE.match(text):
        return False
    return _is_numeric_cell(text)


def _year_valued_columns(cell: "list[dict[int, str]]") -> "set[int]":
    """Columns where bare years are MOST of the number/date cells of the scanned window
    (and at least two) — a column of year VALUES (``Năm``, or amounts that happen to sit in
    1900–2099), where a year is data, not a header label (TD-0183). A lone year over other
    numbers (``2025`` above its amounts) is the minority shape there and stays a label."""
    numeric: "dict[int, list[bool]]" = {}
    for row in cell:
        for c, text in row.items():
            if _is_numeric_cell(text):
                numeric.setdefault(c, []).append(bool(_YEAR_RE.match(text)))
    return {c for c, years in numeric.items() if sum(years) >= 2 and sum(years) * 2 > len(years)}


def _cell_text_maps(
    cols_at: "list[set[int]]", texts: "list[list[str]]"
) -> "list[dict[int, str]]":
    """``column index → text`` per row, so two rows can be compared COLUMN BY COLUMN
    (``texts`` alone is positional within each row and cannot be aligned across rows)."""
    return [dict(zip(sorted(cols_at[i]), texts[i])) for i in range(len(cols_at))]


def _reads_differently(
    cell: "list[dict[int, str]]", cols_at: "list[set[int]]", i: int
) -> bool:
    """Row ``i`` reads differently from the row under it — on the columns they SHARE, the
    number/date pattern is not identical.

    This is the one signal that separates a HEADER LINE from a DATA ROW without trusting
    width, style or wording:
      • a header differs from its first data row (labels over numbers);
      • one data row does NOT differ from the next data row;
      • a genuine sub-header line differs from the data under it (``06/07/2026`` over
        shift codes ``Ca 1``/``OFF``), while a data row that merely leaves a sparse
        ``Ghi chú`` column empty reads exactly like the row below it.
    Compares SHAPE (``_is_numeric_cell``), NOT ``_is_value_like``: the latter's bare-year
    carve-out makes a money column differ from itself (``1000`` vs ``2000``), which would
    silently defeat every comparison here.
    ``False`` for the last row (nothing below to compare against)."""
    j = i + 1
    if j >= len(cols_at):
        return False
    return any(
        _is_numeric_cell(cell[i][c]) != _is_numeric_cell(cell[j][c])
        for c in cols_at[i] & cols_at[j]
    )


def _locate_table_start(
    cols_at: "list[set[int]]",
    texts: "list[list[str]]",
    styles: "dict[tuple[int, int], tuple[bool, bool]] | None" = None,
) -> "int | None":
    """Header row index of the first table region, or ``None`` when none qualifies.

    A row ``i`` opens a table when (top-down, first match wins):
      • it fills ≥2 cells and is not a LABEL row — at least half of its cells being
        ``label:`` cells (``Kính gửi:``, ``Mã số thuế:``) is the document preamble /
        info-block pattern. The test is a MAJORITY, not a single cell: a real header may
        carry one ``Ghi chú:`` label, and disqualifying the whole row for it hands the
        header slot to the first DATA row (column names become values — silent corruption);
      • it is at least HALF as wide as the widest row FROM ITSELF DOWN. A colon-less info
        block (``Tên đơn vị | FPT Retail`` / ``Mã số thuế | … `` / ``Kỳ | 08/2026``) is a
        run of 2-cell rows that would otherwise "continue" each other into a table region
        and steal the header slot from the real, wider header below. The bound is the
        SUFFIX max, not the max over the whole window: a narrow table sitting under a wide
        info block is still its own widest thing and must stay openable;
      • the rows directly below CONTINUE it — each fills ≥2 cells, ≥1/3 of row ``i``'s
        width, with ≥80% of its cells inside row ``i``'s column span. A single cell
        inside the span (a section label like ``Chi nhánh HN``) is skipped; a blank row
        or anything else ends the run, which is what separates a preamble from the table;
      • that run is ≥2 rows, or covers every remaining scanned row COMPARABLE IN WIDTH to
        row ``i`` (≥ half its cells) — a small sheet with a single data row, a header at the
        end of the scan window, or a table whose only data row sits above a narrow footer.
    Using the SPAN (not the exact cell set) lets a header with a blank cell match data
    rows that fill it.

    An info row with no ``label:`` cells and the table's span (``Đơn vị | FRT | Kỳ |
    08/2026``) also opens the region, so the header is the most header-like row among the
    opener and the next ``_HEADER_LOOKAHEAD`` rows that open it too: +1 no number/date
    cell, +1 it READS DIFFERENTLY from the row beneath it (a header does; one data row
    among others does not), and — only for a row that reads differently — +1 mostly
    bordered, +1 mostly bold/filled (``styles`` from ``read_row_styles``; ``None`` scores
    values only). Style is gated that way because a fully bordered table gives EVERY row
    the same bonus, so it must never be the thing that promotes a data row over the
    header. A tie keeps the earliest row, so a plain header above plain data is never
    skipped."""
    n = len(cols_at)
    cell = _cell_text_maps(cols_at, texts)
    # Widest row from ``i`` down — the yardstick for "is this row wide enough to BE the
    # table" (see the width bound in ``opens_table``).
    widest_from = [0] * n
    for i in range(n - 1, -1, -1):
        widest_from[i] = max(len(cols_at[i]), widest_from[i + 1] if i + 1 < n else 0)

    def opens_table(i: int) -> bool:
        top = cols_at[i]
        labels = sum(1 for t in texts[i] if t.endswith(":"))
        if len(top) < 2 or labels * 2 >= len(texts[i]) or len(top) * 2 < widest_from[i]:
            return False
        lo, hi = min(top), max(top)
        run = 0
        for j in range(i + 1, n):
            row = cols_at[j]
            inside = sum(1 for c in row if lo <= c <= hi)
            if len(row) == 1 and inside == 1:
                continue
            if len(row) < 2 or len(row) * 3 < len(top) or inside * 5 < len(row) * 4:
                break
            run += 1
        # Rows below COMPARABLE IN WIDTH — narrow footer rows must not count (TD-0201).
        wide = sum(1 for j in range(i + 1, n) if len(cols_at[j]) > 1 and len(cols_at[j]) * 2 >= len(top))
        # TD-0180: with scanned rows below that it does not continue into, a row opens
        # nothing — ``min(2, 0)`` used to let ANY trailing 2-cell preamble line (``Người
        # lập | Nguyễn A`` over a closing line) open a "table" vacuously. Only the LAST
        # scanned row (a header at the end of the window) may open with no run.
        return run >= min(2, wide) and (run > 0 or i == n - 1)

    # TD-0183: a bare year is a pivot LABEL only when its column is not a column OF years —
    # a money column whose amounts all fall in 1900–2099 must keep its data rows value-like.
    year_cols = _year_valued_columns(cell)

    def header_score(i: int) -> int:
        # Without ``_reads_differently`` an all-text data row outscores a header that
        # carries a date/number cell (a dated pivot column: ``Mã CH | Tên CH | 01/2026``
        # over text rows) and BECOMES the header — columns turn into values.
        value_like = any(
            _is_numeric_cell(t) if c in year_cols else _is_value_like(t)
            for c, t in cell[i].items()
        )
        score = 0 if value_like else 1
        stands_out = _reads_differently(cell, cols_at, i)
        score += stands_out
        if styles is not None and stands_out:
            flags = [styles.get((i, c), (False, False)) for c in cols_at[i]]
            score += sum(1 for b, _ in flags if b) * 2 >= len(flags)
            score += sum(1 for _, e in flags if e) * 2 >= len(flags)
        return score

    start = next((i for i in range(n) if opens_table(i)), None)
    if start is None:
        return None
    window = [start] + [
        k for k in range(start + 1, min(start + _HEADER_LOOKAHEAD + 1, n)) if opens_table(k)
    ]
    return max(window, key=lambda k: (header_score(k), -k))


def _header_cell_text(cell: "object") -> str:
    """Render ONE header cell to its display string.

    A DATE/DATETIME header cell (a real Excel date — the calamine/openpyxl engines parse
    ``06/07/2026`` into a ``datetime``/``pandas.Timestamp`` even when ``dtype=str`` is
    requested for the read, because the value was stored as a date in the workbook) must
    become the human ``dd/MM/yyyy`` string, NOT the ``str(Timestamp)`` ISO form
    ``2026-07-06 00:00:00`` — otherwise a weekly-schedule header ``"Thứ 2 06/07/2026"``
    would flatten to ``"Thứ 2 2026-07-06 00:00:00"`` and both the user's column pick and a
    ``dd/MM/yyyy`` date-extract would miss it. A midnight time is dropped (a pure date); a
    non-midnight time is appended so no information is lost. Everything else → ``str``."""
    # pandas.Timestamp is a datetime subclass, so the datetime branch covers it; guard the
    # NaT case first (a Timestamp NaT is-a datetime but must render blank).
    try:
        import pandas as _pd  # local: keep module import-light

        if cell is _pd.NaT or (isinstance(cell, float) and cell != cell):  # NaT / NaN
            return ""
    except Exception:  # noqa: BLE001 - pandas always present in this runtime; be safe
        pass
    import datetime as _dt

    if isinstance(cell, _dt.datetime):
        if cell.hour or cell.minute or cell.second:
            return cell.strftime("%d/%m/%Y %H:%M:%S")
        return cell.strftime("%d/%m/%Y")
    if isinstance(cell, _dt.date):  # a pure date (no time component)
        return cell.strftime("%d/%m/%Y")
    return str(cell).strip()


def _flatten_header_grid(rows: "list[list]") -> "list[str]":
    """Merge N header rows into ONE flat list of column names.

    Each column position ``j`` collects the non-empty cell values ``rows[0][j],
    rows[1][j], …``; ``None``/``NaN``/empty-string cells (the natural read of a merged
    lower cell) are skipped, then consecutive duplicates are collapsed, then the parts
    are joined by a single space. A column with NO non-empty part becomes
    ``"Unnamed: <index>"`` — the pandas convention for a nameless header cell, so a
    downstream ``df[name]`` KeyError is precisely diagnostic instead of accidentally
    hitting an anonymous column.

    Determinism: the join is stable (row order, then dedup, then a single space) so the
    SAME workbook always produces the SAME column names on every read.
    """
    import math

    if not rows:
        return []
    n_cols = max(len(r) for r in rows) if rows else 0
    names: "list[str]" = []
    for j in range(n_cols):
        parts: "list[str]" = []
        for r in rows:
            cell = r[j] if j < len(r) else None
            if cell is None:
                continue
            if isinstance(cell, float) and math.isnan(cell):
                continue
            s = _header_cell_text(cell)
            if not s or s.lower() in ("nan", "none", "nat"):
                continue
            parts.append(s)
        deduped: "list[str]" = []
        for p in parts:
            if not deduped or deduped[-1] != p:
                deduped.append(p)
        names.append(" ".join(deduped) if deduped else f"Unnamed: {j}")
    return names
