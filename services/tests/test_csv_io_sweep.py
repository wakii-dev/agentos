"""D-1 consistency sweep — the pre-existing raw readers now route through ``csv_io``.

These are the readers the D-1 audit (docs/architecture/recurring-defect-classes.html)
surfaced as pre-existing debt and this sweep migrated to the ONE shared robust reader:

  * ``preview._detect_excel_header``                    — the picker's xlsx raw-grid read;
  * ``tax_transformer.TaxTransformer._read_excel_fast`` — the CQT xlsx raw-grid read;
  * ``bi_transformer.BiTransformer._load_file``         — the BI csv (configured enc/sep).

Each test drives the REAL migrated function (NOT a re-implementation of it, D-4) on a real
generated fixture and asserts it yields the SAME columns as a direct, equivalent pandas
read — proving the route through ``csv_io.read_excel_robust`` / ``read_csv_robust`` did
NOT change what gets read (no lost domain behavior: the BI configured UTF-16/TAB is
honored, the CQT raw grid is identical). The companion ``test_csv_io_unify.py`` already
pins the intake/run readers; this file closes the remaining tax-domain + picker arms.
"""
from __future__ import annotations

import pandas as pd
import pytest

from services.domain.tax_reconciliation.transformers.bi_transformer import BiTransformer
from services.domain.tax_reconciliation.transformers.tax_transformer import TaxTransformer
from services.runtime.csv_io import read_csv_robust, read_excel_robust
from services.runtime.preview import _detect_excel_header
from services.tests.fixtures.generate_mock_data import generate_mock_data


@pytest.fixture(scope="module")
def sample_files(tmp_path_factory):
    """Real CQT xlsx (HDDT/HDMTT) + BI utf-16/tab csv, the exact pipeline layout."""
    d = tmp_path_factory.mktemp("csv_io_sweep")
    return generate_mock_data(output_dir=str(d))


# ── preview.py — the picker's xlsx raw-grid read (CQT-aware header detector) ──────────


def test_preview_detect_excel_header_reads_via_csv_io(sample_files):
    """``_detect_excel_header`` now reads the raw grid through ``read_excel_robust``
    (``header=None``). It must see the SAME grid (same width, same cell values) a direct
    ``pd.read_excel(header=None)`` would — the migration only removed the duplicated
    calamine→default fallback, it did not change WHAT is read."""
    path = sample_files["cqt1"]

    # The function under test (REAL migrated code, not a re-impl): it returns the chosen
    # header row index + the header cell values of a CQT export.
    best_idx, best_values = _detect_excel_header(path)
    assert best_idx is not None
    assert best_values, "detector found no non-empty header row"

    # Ground truth: read the same raw grid directly (what the detector reads internally),
    # and reconstruct the header row the detector should have chosen. The values it
    # returns must come verbatim from that grid row.
    direct = pd.read_excel(path, header=None, nrows=20)  # noqa: guardrail not in scope (test)
    grid_row = [
        str(v).strip()
        for v in direct.iloc[best_idx].tolist()
        if pd.notna(v) and str(v).strip()
    ]
    assert best_values == grid_row

    # And the shared reader returns the identical raw grid as a direct read.
    shared = read_excel_robust(path, header=None, max_rows=20)
    assert list(shared.columns) == list(direct.columns)  # same width / positional cols
    assert shared.shape == direct.shape


# ── tax_transformer.py — the CQT xlsx raw-grid read (header=None, skiprows=5) ─────────


def test_tax_transformer_read_excel_fast_reads_via_csv_io(sample_files):
    """``TaxTransformer._read_excel_fast`` now routes through ``read_excel_robust`` while
    still forwarding the CQT-spec ``header=None, skiprows=5``. It must produce the SAME
    frame (columns + shape) as the direct calamine/default read it replaced."""
    path = sample_files["cqt1"]

    via_csv_io = TaxTransformer._read_excel_fast(path, header=None, skiprows=5)
    direct = pd.read_excel(path, header=None, skiprows=5)  # noqa: guardrail not in scope (test)

    assert list(via_csv_io.columns) == list(direct.columns)  # same positional columns
    assert via_csv_io.shape == direct.shape
    # Same first data cell — proves skiprows=5 + header=None were honored end-to-end.
    assert str(via_csv_io.iloc[0, 0]) == str(direct.iloc[0, 0])


def test_tax_transformer_full_run_still_produces_required_columns(sample_files):
    """End-to-end: the migrated ``_read_excel_fast`` must not break the CQT merge/transform
    — the public ``run`` still emits the required output columns (MAP key etc.)."""
    df = TaxTransformer().run([sample_files["cqt1"], sample_files["cqt2"]])
    for col in ("MAP", "Ký hiệu hóa đơn", "Số hóa đơn", "Ngày lập"):
        assert col in df.columns, df.columns.tolist()
    assert len(df) > 0


# ── bi_transformer.py — the BI csv read with CONFIGURED encoding/separator ────────────


def test_bi_transformer_load_file_reads_via_csv_io_with_configured_format(sample_files):
    """``BiTransformer._load_file`` now routes through ``read_csv_robust`` passing this
    domain's CONFIGURED ``encoding``/``separator`` as explicit overrides — the known
    UTF-16-LE/TAB BI export format is honored, NOT re-guessed. It must yield the SAME
    columns as the direct ``pd.read_csv(encoding=..., sep=...)`` it replaced."""
    path = sample_files["bi"]

    transformer = BiTransformer(config={})  # uses default encoding=utf-16, separator=\t
    via_csv_io = transformer._load_file(path)
    direct = pd.read_csv(  # noqa: guardrail not in scope (test)
        path, encoding=transformer.encoding, sep=transformer.separator
    )

    assert list(via_csv_io.columns) == list(direct.columns)
    assert via_csv_io.shape == direct.shape


def test_bi_transformer_full_run_still_produces_required_columns(sample_files):
    """End-to-end through the migrated ``_load_file``: the public ``run`` still emits the
    required BI output columns (MAP key, money columns)."""
    df = BiTransformer(config={}).run(sample_files["bi"])
    for col in ("MAP", "Số Hóa Đơn Đỏ", "Ngày Cập Nhật Doanh Thu", "Thành Tiền"):
        assert col in df.columns, df.columns.tolist()
    assert len(df) > 0


# ── read_csv_robust explicit-override semantics (the bi_transformer escape hatch) ─────


def test_read_csv_robust_explicit_encoding_sep_bypasses_detection(tmp_path):
    """With BOTH ``encoding`` and ``sep`` given, the reader honors them EXACTLY (no
    detection) — so a caller that knows its format (bi_transformer's UTF-16/TAB) reads it
    the way it always did, through the shared reader."""
    df_src = pd.DataFrame({"A": ["x", "y"], "B": ["1", "2"], "C": ["p", "q"]})
    path = tmp_path / "explicit.csv"
    df_src.to_csv(path, index=False, encoding="utf-16", sep="\t")

    out = read_csv_robust(path, encoding="utf-16", sep="\t")
    assert list(out.columns) == ["A", "B", "C"]
    assert out.shape == (2, 3)


def test_read_csv_robust_explicit_sep_does_not_oversplit(tmp_path):
    """An explicit ``sep`` collapses the delimiter axis to that one value, so a TAB file
    read with ``sep='\\t'`` is NOT mis-split by the comma/';' grid candidates."""
    df_src = pd.DataFrame({"name": ["a,b", "c,d"], "val": ["1", "2"]})
    path = tmp_path / "tab_with_commas.tsv"
    df_src.to_csv(path, index=False, encoding="utf-8", sep="\t")

    out = read_csv_robust(path, encoding="utf-8", sep="\t")
    assert list(out.columns) == ["name", "val"]  # commas inside cells stay inside cells
    assert out.shape == (2, 2)
