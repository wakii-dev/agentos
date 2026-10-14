"""Pins the ONE-robust-CSV-reader invariant (root-cause fix, CLAUDE.md §4.1 DRY).

There used to be divergent CSV readers behind the teams/new tabular flow:

  * the column PICKER          → ``preview._read_csv_sample`` (was FIRST-non-error: a
        UTF-8 comma file garbled to ONE column because a tab-sep read "succeeded" first);
  * join-key INFERENCE         → ``_intake_sampling._read_csv_full`` (MAX-column, robust);
  * the dry-run                → ``_intake_dry_run_read._read_csv_capped`` (first->1-col);
  * the Mode-B/portal RUN      → ``specs.artifact_data.load_download_frame`` (bare
        ``pd.read_csv``/``sep='\\t'``) and the api-fetch RUN →
        ``activities.api_fetch._parse_to_frame`` (bare ``pd.read_csv`` for csv AND tsv).

So the picker could show 1 garbled column while the ACTUAL run read N (or mis-read a
TSV with a comma) on the SAME bytes — a latent wrong-column class. They all now delegate
to ``services.runtime.csv_io.read_csv_robust``.

These tests assert the entrypoints agree (picker == join == dry-run == **RUN**) on a
UTF-16/TAB, a UTF-8/comma, AND a UTF-8/';' fixture — and CRITICALLY the "run" arm pushes
the REAL bytes through the ACTUAL run readers (``load_download_frame`` and
``api_fetch._parse_to_frame``), NOT the dry-run reader, so the test cannot co-author the
seam it is supposed to guard (P1-B: the old "run" arm called the dry-run reader → false
green). It also pins the P2-B over-split guard (a true 2-col ';' file with commas in the
header must NOT read as 3 garbage columns).
"""
from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path

import pytest

from services.api._intake_dry_run_read import _read_csv_capped
from services.api._intake_sampling import _read_csv_full
from services.runtime.activities import api_fetch as _api_fetch
from services.runtime.csv_io import read_csv_robust
from services.runtime.preview import _read_csv_sample, detect_columns
from services.runtime.specs import artifact_data as _artifact_data

# A synthetic 4-column table, encoded three ways, mirroring the real shapes the readers
# must survive: BI/portal exports (UTF-16-LE, TAB), ordinary UTF-8 commas, and the EU/VN
# ';'-delimited CSV (Excel-VN default) that the bare comma reader silently 1-columned.
_HEADERS = ["So hoa don", "Ngay lap", "Tong tien", "Trang thai"]
_ROWS = [
    ["INV-001", "2026-01-02", "1500000", "OK"],
    ["INV-002", "2026-01-03", "2750000", "OK"],
    ["INV-003", "2026-01-04", "990000", "PENDING"],
]


def _utf16_tab_bytes() -> bytes:
    lines = ["\t".join(_HEADERS)] + ["\t".join(r) for r in _ROWS]
    return ("\r\n".join(lines) + "\r\n").encode("utf-16")  # adds the UTF-16-LE BOM


def _utf8_comma_bytes() -> bytes:
    lines = [",".join(_HEADERS)] + [",".join(r) for r in _ROWS]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _utf8_semicolon_bytes() -> bytes:
    lines = [";".join(_HEADERS)] + [";".join(r) for r in _ROWS]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _write_tmp(content: bytes, suffix: str = ".csv") -> Path:
    fd, name = tempfile.mkstemp(suffix=suffix, prefix="csv_io_test_")
    os.write(fd, content)
    os.close(fd)
    return Path(name)


def _run_reader_column_count(content: bytes, monkeypatch) -> int:
    """Push the REAL bytes through the ACTUAL Mode-B/portal RUN reader
    (``artifact_data.load_download_frame``).

    This is the seam P1-B exists to guard: the run path reads MinIO object bytes and
    parses them. We stub ONLY the network read (``resolve_artifact_bytes``) so the real
    dispatch + ``read_csv_robust`` parsing runs unchanged — we author the BYTES, the
    production code authors the COLUMN COUNT. A ``.csv`` key makes ``_kind_for`` pick the
    csv/tsv branch (which now routes both through ``read_csv_robust``)."""
    monkeypatch.setattr(
        _artifact_data, "resolve_artifact_bytes", lambda store, key: (content, None)
    )
    frame = _artifact_data.load_download_frame(store=None, minio_key="run/download.csv")
    return frame.shape[1]


def _api_fetch_run_column_count(content: bytes) -> int:
    """Push the REAL bytes through the ACTUAL api-fetch RUN reader
    (``api_fetch._parse_to_frame``) — pure (no network), so we call it directly. ``csv``
    format now routes through ``read_csv_robust`` (was a bare comma ``pd.read_csv``)."""
    frame = _api_fetch._parse_to_frame(content, response_format="csv", record_path=None)
    return frame.shape[1]


def _entrypoint_column_counts(content: bytes, monkeypatch) -> dict[str, int]:
    """Run the SAME bytes through EVERY real entrypoint; return each column count.

    * picker  → ``detect_columns`` (column picker) and ``_read_csv_sample`` (row preview);
    * join    → ``_read_csv_full`` (join-key inference, ``dtype=str``);
    * dry_run → ``_read_csv_capped`` (dry-run, native dtypes, BytesIO);
    * run     → ``load_download_frame`` AND ``api_fetch._parse_to_frame`` — the ACTUAL
                run readers, fed REAL bytes (P1-B: NOT the dry-run reader).
    """
    path = _write_tmp(content)
    try:
        picker_detect = len(detect_columns(path)["columns"])
        picker_sample = _read_csv_sample(path).shape[1]
        join = _read_csv_full(path, 5_000).shape[1]
        dry_run = _read_csv_capped(io.BytesIO(content)).shape[1]
        run = _run_reader_column_count(content, monkeypatch)
        api_run = _api_fetch_run_column_count(content)
    finally:
        path.unlink(missing_ok=True)
    return {
        "picker_detect": picker_detect,
        "picker_sample": picker_sample,
        "join": join,
        "dry_run": dry_run,
        "run": run,
        "api_run": api_run,
    }


@pytest.mark.parametrize(
    "content_fn",
    [_utf16_tab_bytes, _utf8_comma_bytes, _utf8_semicolon_bytes],
    ids=["utf16_tab", "utf8_comma", "utf8_semicolon"],
)
def test_picker_join_dryrun_run_agree_on_columns(content_fn, monkeypatch):
    """picker == join == dry-run == RUN column detection on ALL three encodings/delimiters.

    The "run" arm goes through the ACTUAL run readers (``load_download_frame`` and
    ``api_fetch._parse_to_frame``) on REAL bytes, so this can't false-green by calling the
    dry-run reader (P1-B). Covers a UTF-16/TAB, a UTF-8/comma, AND a UTF-8/';' fixture."""
    counts = _entrypoint_column_counts(content_fn(), monkeypatch)
    assert (
        counts["picker_detect"]
        == counts["picker_sample"]
        == counts["join"]
        == counts["dry_run"]
        == counts["run"]
        == counts["api_run"]
        == len(_HEADERS)
    ), counts


def test_utf8_comma_not_garbled_to_one_column(monkeypatch):
    """The regression this fix closes: a UTF-8 comma file must NOT collapse to 1 column
    (the old FIRST-non-error picker returned 1 because a tab-sep read 'succeeded')."""
    counts = _entrypoint_column_counts(_utf8_comma_bytes(), monkeypatch)
    for entry, n in counts.items():
        assert n == len(_HEADERS), f"{entry} garbled UTF-8 comma to {n} cols (expected 4)"


def test_read_csv_robust_max_column_selection_on_tab_vs_comma():
    """The shared reader picks the delimiter that yields the MOST columns regardless of
    grid order — proving MAX-column (not first-non-error) selection."""
    # UTF-8 comma: comma must win over tab (1 col) → 4 cols.
    df_comma = read_csv_robust(io.BytesIO(_utf8_comma_bytes()))
    assert df_comma.shape[1] == len(_HEADERS)
    # UTF-16 tab: tab must win over comma → 4 cols.
    df_tab = read_csv_robust(io.BytesIO(_utf16_tab_bytes()))
    assert df_tab.shape[1] == len(_HEADERS)


def test_read_csv_robust_accepts_path_bytes_and_bytesio():
    """One reader, three source shapes (path / raw bytes / BytesIO) all parse the same."""
    content = _utf8_comma_bytes()
    path = _write_tmp(content)
    try:
        assert read_csv_robust(path).shape[1] == len(_HEADERS)
    finally:
        path.unlink(missing_ok=True)
    assert read_csv_robust(content).shape[1] == len(_HEADERS)  # raw bytes
    assert read_csv_robust(io.BytesIO(content)).shape[1] == len(_HEADERS)  # BytesIO


def test_read_csv_robust_dtype_str_stringifies():
    """``dtype=str`` (the join-inference path) keeps numeric-looking cells as strings."""
    df = read_csv_robust(io.BytesIO(_utf8_comma_bytes()), dtype=str)
    assert df["Tong tien"].iloc[0] == "1500000"  # not the int 1500000


def test_read_csv_robust_raises_on_unparseable():
    """A genuinely unreadable blob raises ValueError (callers map it to a 400)."""
    with pytest.raises(ValueError):
        # latin-1 parses ANY bytes, but an empty buffer yields no columns → ValueError.
        read_csv_robust(io.BytesIO(b""))


def test_read_csv_robust_prefers_strict_decode_over_latin1_on_tie():
    """A UTF-16/TAB file: ``utf-16`` and the never-fails ``latin-1`` fallback BOTH parse
    to the same column count, but only ``utf-16`` decodes the headers correctly (latin-1
    mangles them to ``ÿþ…`` + phantom NUL rows). The tie MUST break toward the strict
    decode, so the chosen frame's headers are the REAL column names — not grid-order luck.
    """
    df = read_csv_robust(io.BytesIO(_utf16_tab_bytes()))
    assert list(df.columns) == _HEADERS          # correctly-decoded headers, not 'ÿþ…'
    assert len(df) == len(_ROWS)                  # no phantom latin-1 NUL-interleaved rows
    assert df.iloc[0, 0] == _ROWS[0][0]           # first cell is the real value, not bytes


# ── P1-A: the ACTUAL run readers route through read_csv_robust ───────────────────────


def test_load_download_frame_tsv_routes_through_robust_reader(monkeypatch):
    """A UTF-16/TAB download read through the Mode-B/portal RUN reader must surface ALL
    columns — the old bare ``pd.read_csv(sep='\\t')`` (and the csv branch's bare
    ``pd.read_csv``) mis-read encoding. We stub only the network read; the real dispatch +
    ``read_csv_robust`` runs. A ``.tsv`` key drives the tsv branch (now unified)."""
    content = _utf16_tab_bytes()
    monkeypatch.setattr(
        _artifact_data, "resolve_artifact_bytes", lambda store, key: (content, None)
    )
    frame = _artifact_data.load_download_frame(store=None, minio_key="run/download.tsv")
    assert frame.shape[1] == len(_HEADERS)
    assert list(frame.columns) == _HEADERS  # real headers, not a latin-1-garbled single col


def test_api_fetch_tsv_not_misparsed_as_one_comma_column():
    """The api-fetch RUN reader read BOTH ``fmt='csv'`` and ``fmt='tsv'`` with a bare comma
    ``pd.read_csv`` — a TSV response collapsed to ONE column (tabs kept inside it). It now
    routes through ``read_csv_robust``, so a TAB-delimited response yields all columns."""
    tsv = ("\t".join(_HEADERS) + "\n" + "\n".join("\t".join(r) for r in _ROWS)).encode("utf-8")
    frame = _api_fetch._parse_to_frame(tsv, response_format="tsv", record_path=None)
    assert frame.shape[1] == len(_HEADERS)
    assert list(frame.columns) == _HEADERS


# ── P2-B: the "most columns wins" over-split guard ───────────────────────────────────


def test_read_csv_robust_does_not_oversplit_semicolon_file_with_commas():
    """A TRUE 2-column ';' file whose second column NAME and VALUES carry commas must NOT
    read as 3+ garbage columns under ``sep=','`` (the old MAX-column rule would have
    preferred the wider-but-wrong parse). The header-cleanliness/over-split guard demotes
    the ',' parse so the clean 2-col ';' parse wins."""
    # Header 'Ma;Ten, viet, tat' over-splits to 3 cols under ',' (['Ma;Ten',' viet',' tat']);
    # values ALSO carry commas, so the over-split is well-filled (not ragged) — the guard
    # must still catch it via the surviving-';'-in-column-0 consistency signal.
    data = (
        "Ma;Ten, viet, tat\n"
        "001;Cong ty, ABC, HN\n"
        "002;Cong ty, XYZ, SG\n"
        "003;Cong ty, DEF, DN\n"
    ).encode("utf-8")
    df = read_csv_robust(io.BytesIO(data))
    assert df.shape[1] == 2, list(df.columns)
    assert df.columns[0] == "Ma"               # split on ';', the real delimiter
    assert ";" not in str(df.columns[0])       # no leftover ';' stuck inside a column name


def test_read_csv_robust_keeps_genuine_wide_table_when_name_has_other_delimiter():
    """Guard must NOT over-fire: a GENUINELY wide comma table whose one column name happens
    to contain a ';' (a real, well-filled N-column table) keeps all its columns."""
    data = (
        "id,a;b,c\n"
        "1,x,y\n"
        "2,p,q\n"
    ).encode("utf-8")
    df = read_csv_robust(io.BytesIO(data))
    assert df.shape[1] == 3, list(df.columns)
    assert list(df.columns) == ["id", "a;b", "c"]


# ── OOM fix: bounded-sample detection must match full-grid + fail loud (not silent-wrong) ──


def test_sample_detection_matches_full_for_file_larger_than_detect_window():
    """The OOM fix detects (encoding, delimiter) on a bounded ``_DETECT_SAMPLE_ROWS`` sample,
    then reads the winner ONCE in full. The selection score is fixed by the header + the
    first rows (all inside the sample), so a file MUCH larger than the sample window must
    still pick the SAME columns/rows the old full-grid would have — over the comma, the TAB,
    AND the ';' shapes, with the over-split trap (a comma in a ';'-header) at scale."""
    from services.runtime.csv_io import _DETECT_SAMPLE_ROWS

    n = _DETECT_SAMPLE_ROWS * 3  # well past the sample window
    cases = {
        "comma": (
            "id,name,amount\n" + "\n".join(f"{i},nm{i},{i*10}" for i in range(n))
        ),
        "tab": (
            "id\tname\tamount\n" + "\n".join(f"{i}\tnm{i}\t{i*10}" for i in range(n))
        ),
        # over-split trap at scale: a true 2-col ';' file whose 2nd col carries commas.
        "semicolon_trap": (
            "Ma;Ten, viet, tat\n" + "\n".join(f"{i:05d};Cong ty, ABC {i}, HN" for i in range(n))
        ),
    }
    for label, text in cases.items():
        data = text.encode("utf-8")
        df = read_csv_robust(io.BytesIO(data))
        if label == "semicolon_trap":
            assert df.shape == (n, 2), (label, list(df.columns))
            assert list(df.columns) == ["Ma", "Ten, viet, tat"], (label, list(df.columns))
        else:
            assert df.shape == (n, 3), (label, list(df.columns))
            assert list(df.columns) == ["id", "name", "amount"], (label, list(df.columns))


def test_full_read_failure_past_sample_propagates_not_silently_truncated():
    """A bad data row PAST the detection sample (under the default ``on_bad_lines='error'``)
    must RAISE from the single full read — never silently truncate to the sample, and never
    fall back to a garbled lower-column parse (the silent-wrong class this module exists to
    kill). With ``on_bad_lines='skip'`` (the join path) the bad row is dropped and every good
    row past the sample is still read."""
    from services.runtime.csv_io import _DETECT_SAMPLE_ROWS

    n = _DETECT_SAMPLE_ROWS + 50  # good rows extend past the sample window
    good = "a,b,c\n" + "\n".join(f"{i},{i},{i}" for i in range(n))
    bad = (good + "\nX,Y,Z,EXTRA\n").encode("utf-8")  # ragged row only at the very end

    with pytest.raises(Exception):  # ParserError — fail loud, not a 1-col latin-1 fallback
        read_csv_robust(io.BytesIO(bad), on_bad_lines="error")

    skipped = read_csv_robust(io.BytesIO(bad), on_bad_lines="skip")
    assert skipped.shape == (n, 3), list(skipped.columns)  # all good rows past the sample
    assert list(skipped.columns) == ["a", "b", "c"]


def test_row_cap_at_and_past_sample_boundary_honored():
    """``max_rows <= _DETECT_SAMPLE_ROWS`` returns the sample directly (no second read);
    ``max_rows`` larger triggers the single full read and reads exactly that many rows —
    neither path may truncate to the sample window."""
    from services.runtime.csv_io import _DETECT_SAMPLE_ROWS

    n = _DETECT_SAMPLE_ROWS * 2
    data = ("p,q\n" + "\n".join(f"{i},{i}" for i in range(n))).encode("utf-8")
    at = read_csv_robust(io.BytesIO(data), max_rows=_DETECT_SAMPLE_ROWS)
    past = read_csv_robust(io.BytesIO(data), max_rows=_DETECT_SAMPLE_ROWS + 1)
    uncapped = read_csv_robust(io.BytesIO(data))
    assert len(at) == _DETECT_SAMPLE_ROWS                 # sample-return path
    assert len(past) == _DETECT_SAMPLE_ROWS + 1           # full-read path, not truncated to sample
    assert len(uncapped) == n                             # whole file, not the sample
    assert list(at.columns) == list(past.columns) == list(uncapped.columns) == ["p", "q"]


# ── Optional: the REAL uc10 fixture (UTF-16-LE / TAB, 37 cols) when present ──────────
_UC10 = Path("docs/requirements/af/fptshop/uc10/BaoCaoBHCT_FAF001.csv")


@pytest.mark.skipif(not _UC10.exists(), reason="real uc10 BI export not present (65MB, gitignored)")
def test_real_uc10_all_entrypoints_return_37_columns(monkeypatch):
    """The real BI export (UTF-16-LE, TAB) must surface its 37 columns identically across
    the picker, join-inference, the dry-run, AND the ACTUAL run readers
    (``load_download_frame`` + ``api_fetch._parse_to_frame``) — fed the REAL bytes (P1-B)."""
    content = _UC10.read_bytes()
    picker_detect = len(detect_columns(_UC10)["columns"])
    picker_sample = _read_csv_sample(_UC10).shape[1]
    join = _read_csv_full(_UC10, 5_000).shape[1]
    dry_run = _read_csv_capped(io.BytesIO(content)).shape[1]

    monkeypatch.setattr(
        _artifact_data, "resolve_artifact_bytes", lambda store, key: (content, None)
    )
    run = _artifact_data.load_download_frame(
        store=None, minio_key="run/BaoCaoBHCT_FAF001.csv"
    ).shape[1]
    api_run = _api_fetch._parse_to_frame(
        content, response_format="csv", record_path=None
    ).shape[1]

    assert picker_detect == picker_sample == join == dry_run == run == api_run == 37, {
        "picker_detect": picker_detect,
        "picker_sample": picker_sample,
        "join": join,
        "dry_run": dry_run,
        "run": run,
        "api_run": api_run,
    }
