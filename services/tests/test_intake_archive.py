"""Unit tests for the ZIP auto-extraction of intake sample uploads.

Spec: ``docs/specs/teams-new-zip-sample-upload.html`` (RZ-01..RZ-06).

Covers the extractor's security envelope (zip-slip, zip-bomb, encrypted, nested,
junk, xlsx-is-not-a-generic-zip) + the two public expanders, plus the dry-run wiring
(``read_sample_frames`` expands a zip into per-source frames) WITHOUT needing a full
built definition.
"""
from __future__ import annotations

import io
import struct
import zipfile

import pytest
from fastapi import HTTPException

from services.api import _intake_archive as za
from services.api._intake_archive import (
    expand_zip_single,
    expand_zip_uploads,
    is_zip_name,
)

_CSV = b"a,b,c\n1,2,3\n4,5,6\n"


def _zip(members: dict[str, bytes], *, add_dir: bool = False) -> bytes:
    """Build an in-memory zip from ``{entry_name: bytes}``. ``add_dir`` adds a bare
    directory entry to exercise the is_dir() skip."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if add_dir:
            zf.writestr("sub/", b"")
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _set_encrypted_flag(zb: bytes) -> bytes:
    """Flip the encryption bit (bit 0 of the general-purpose flag) in the FIRST central
    directory header so ``ZipInfo.flag_bits`` reports it encrypted — stdlib zipfile cannot
    WRITE an encrypted entry, but reads detect the flag from the central directory."""
    ba = bytearray(zb)
    idx = ba.find(b"PK\x01\x02")  # central directory file header signature
    assert idx != -1, "no central directory header found"
    flag = struct.unpack_from("<H", ba, idx + 8)[0] | 0x1
    struct.pack_into("<H", ba, idx + 8, flag)
    return bytes(ba)


def _xlsx(columns: list[str], rows: list[list]) -> bytes:
    import pandas as pd

    buf = io.BytesIO()
    pd.DataFrame(rows, columns=columns).to_excel(buf, index=False)
    return buf.getvalue()


# ── is_zip_name (RZ-06) ───────────────────────────────────────────────────────


def test_is_zip_name_by_extension_only():
    assert is_zip_name("month.zip") is True
    assert is_zip_name("MONTH.ZIP") is True
    # An .xlsx IS a PK-zip container but must NEVER be treated as a generic archive.
    assert is_zip_name("cqt.xlsx") is False
    assert is_zip_name("cqt.xlsm") is False
    assert is_zip_name("data.csv") is False
    assert is_zip_name(None) is False


def test_xlsx_passes_through_unzipped():
    xlsx = _xlsx(["So hoa don", "Tien"], [["INV-1", 100]])
    out = expand_zip_uploads([("cqt.xlsx", xlsx)])
    assert out == [("cqt.xlsx", xlsx)]  # untouched — not unzipped despite PK magic


# ── expand_zip_uploads — multi (RZ-01) ────────────────────────────────────────


def test_expand_two_csvs():
    zb = _zip({"bi.csv": _CSV, "cqt.csv": _CSV})
    out = expand_zip_uploads([("month.zip", zb)])
    names = sorted(n for n, _ in out)
    assert names == ["bi.csv", "cqt.csv"]
    assert all(data == _CSV for _, data in out)


def test_non_zip_passthrough_and_mixed_batch():
    zb = _zip({"a.csv": _CSV})
    out = expand_zip_uploads([("plain.csv", _CSV), ("z.zip", zb)])
    names = sorted(n for n, _ in out)
    assert names == ["a.csv", "plain.csv"]


def test_non_tabular_members_skipped_keeps_tabular():
    zb = _zip({"readme.pdf": b"%PDF-1.4", "data.csv": _CSV, "notes.txt": b"col\n1\n"})
    out = expand_zip_uploads([("z.zip", zb)])
    # .pdf skipped; .csv + .txt (both in the tabular allowlist) kept.
    assert sorted(n for n, _ in out) == ["data.csv", "notes.txt"]


def test_zip_with_no_tabular_member_errors():
    zb = _zip({"a.pdf": b"%PDF", "b.docx": b"PK"})
    with pytest.raises(HTTPException) as ei:
        expand_zip_uploads([("z.zip", zb)])
    assert ei.value.status_code == 400
    assert ei.value.detail["error"] == "ZIP_NO_TABULAR"


# ── RZ-02 zip-slip: only the basename survives ────────────────────────────────


def test_zip_slip_entry_name_reduced_to_basename():
    zb = _zip({"../../../../etc/passwd.csv": _CSV})
    out = expand_zip_uploads([("evil.zip", zb)])
    assert [n for n, _ in out] == ["passwd.csv"]  # no path, no traversal


# ── junk + dirs + nested ──────────────────────────────────────────────────────


def test_macosx_dotfiles_and_dirs_skipped():
    zb = _zip(
        {"__MACOSX/._data.csv": b"junk", ".DS_Store": b"junk", "real.csv": _CSV},
        add_dir=True,
    )
    out = expand_zip_uploads([("z.zip", zb)])
    assert [n for n, _ in out] == ["real.csv"]


def test_nested_zip_skipped_not_recursed():
    inner = _zip({"deep.csv": _CSV})
    zb = _zip({"inner.zip": inner, "top.csv": _CSV})
    out = expand_zip_uploads([("z.zip", zb)])
    assert [n for n, _ in out] == ["top.csv"]  # inner.zip skipped, no recursion


# ── RZ-03 bombs + bounds ──────────────────────────────────────────────────────


def test_encrypted_zip_rejected():
    zb = _set_encrypted_flag(_zip({"secret.csv": _CSV}))
    with pytest.raises(HTTPException) as ei:
        expand_zip_uploads([("locked.zip", zb)])
    assert ei.value.status_code == 400
    assert ei.value.detail["error"] == "ZIP_ENCRYPTED"


def test_corrupt_zip_rejected():
    with pytest.raises(HTTPException) as ei:
        expand_zip_uploads([("bad.zip", b"this is definitely not a zip archive")])
    assert ei.value.status_code == 400
    assert ei.value.detail["error"] == "ZIP_INVALID"


def _forge_u16(zb: bytes, sig: bytes, field_off: int, value: int) -> bytes:
    """Forge a little-endian uint16 at ``field_off`` past the first ``sig`` occurrence."""
    ba = bytearray(zb)
    idx = ba.find(sig)
    assert idx != -1, f"signature {sig!r} not found"
    struct.pack_into("<H", ba, idx + field_off, value)
    return bytes(ba)


def test_unsupported_extract_version_at_construction_is_400_not_500():
    # A crafted central-dir "version needed to extract" > MAX_EXTRACT_VERSION makes the
    # ZipFile CONSTRUCTOR raise NotImplementedError ("zip file version 9.9"). It must
    # surface as an honest 400, never a 500 (RZ-04). Central-dir header: version-needed at +6.
    zb = _forge_u16(_zip({"a.csv": _CSV}), b"PK\x01\x02", 6, 99)
    for fn in (lambda: expand_zip_uploads([("v.zip", zb)]),
               lambda: expand_zip_single("v.zip", zb)):
        with pytest.raises(HTTPException) as ei:
            fn()
        assert ei.value.status_code == 400
        assert ei.value.detail["error"] == "ZIP_INVALID"


def test_unsupported_compression_method_at_read_is_400_not_500():
    # A crafted unsupported compression method makes zf.open().read() raise
    # NotImplementedError ("That compression method is not supported") at READ time → 400.
    # Patch both the central-dir (+10) and local (+8) method fields.
    zb = _zip({"a.csv": _CSV})
    zb = _forge_u16(zb, b"PK\x01\x02", 10, 99)
    zb = _forge_u16(zb, b"PK\x03\x04", 8, 99)
    with pytest.raises(HTTPException) as ei:
        expand_zip_uploads([("m.zip", zb)])
    assert ei.value.status_code == 400
    assert ei.value.detail["error"] == "ZIP_INVALID"


def test_per_entry_size_cap_enforced():
    big = b"x," * 50 + b"\n"  # > 10 bytes
    zb = _zip({"big.csv": big})
    with pytest.raises(HTTPException) as ei:
        za._iter_zip_members(zb, per_entry_cap=10)
    assert ei.value.status_code == 413
    assert ei.value.detail["error"] == "ZIP_ENTRY_TOO_LARGE"


def test_total_uncompressed_cap_enforced():
    zb = _zip({"a.csv": _CSV, "b.csv": _CSV, "c.csv": _CSV})
    with pytest.raises(HTTPException) as ei:
        # total_cap below the sum of the three members → reject mid-batch
        za._iter_zip_members(zb, total_cap=len(_CSV) + 1)
    assert ei.value.status_code == 413
    assert ei.value.detail["error"] == "ZIP_TOTAL_TOO_LARGE"


def test_directory_entry_count_cap_enforced():
    zb = _zip({f"f{i}.csv": _CSV for i in range(5)})
    with pytest.raises(HTTPException) as ei:
        za._iter_zip_members(zb, max_entries=3)
    assert ei.value.status_code == 400
    assert ei.value.detail["error"] == "ZIP_TOO_MANY_ENTRIES"


def test_extracted_count_cap_enforced():
    zb = _zip({f"f{i}.csv": _CSV for i in range(5)})
    with pytest.raises(HTTPException) as ei:
        za._iter_zip_members(zb, max_extracted=2)
    assert ei.value.status_code == 413
    assert ei.value.detail["error"] == "ZIP_TOO_MANY_EXTRACTED"


def test_batch_ceiling_across_multiple_zips():
    z1 = _zip({"a.csv": _CSV, "b.csv": _CSV})
    z2 = _zip({"c.csv": _CSV, "d.csv": _CSV})
    with pytest.raises(HTTPException) as ei:
        expand_zip_uploads([("one.zip", z1), ("two.zip", z2)], max_extracted=3)
    assert ei.value.status_code == 413
    assert ei.value.detail["error"] == "ZIP_TOO_MANY_EXTRACTED"


# ── duplicate basenames (would silently drop a source via the stem keyer) ──────


def test_duplicate_basenames_within_one_zip_rejected():
    # The canonical accountant layout: jan/data.csv + feb/data.csv → both basename data.csv.
    zb = _zip({"jan/data.csv": _CSV, "feb/data.csv": _CSV})
    with pytest.raises(HTTPException) as ei:
        expand_zip_uploads([("month.zip", zb)])
    assert ei.value.status_code == 400
    assert ei.value.detail["error"] == "ZIP_DUPLICATE_NAMES"


def test_duplicate_basenames_across_zips_rejected():
    z1 = _zip({"data.csv": _CSV})
    z2 = _zip({"data.csv": _CSV})
    with pytest.raises(HTTPException) as ei:
        expand_zip_uploads([("a.zip", z1), ("b.zip", z2)])
    assert ei.value.status_code == 400
    assert ei.value.detail["error"] == "ZIP_DUPLICATE_NAMES"


# ── batch-wide decompressed-bytes cap threaded across zips (RZ-03) ─────────────


def test_batch_byte_cap_threaded_across_zips():
    z1 = _zip({"a.csv": _CSV})
    z2 = _zip({"b.csv": _CSV})
    # total_cap below the sum of the two zips' members but above either alone → the second
    # zip pushes the BATCH total over and is rejected (proves the budget is threaded, not
    # reset per zip).
    with pytest.raises(HTTPException) as ei:
        expand_zip_uploads([("one.zip", z1), ("two.zip", z2)], total_cap=len(_CSV) + 1)
    assert ei.value.status_code == 413
    assert ei.value.detail["error"] == "ZIP_TOTAL_TOO_LARGE"


# ── central-directory pre-scan fires BEFORE the archive is materialized ────────


def test_precheck_rejects_too_many_declared_entries():
    zb = _zip({f"f{i}.csv": _CSV for i in range(5)})
    with pytest.raises(HTTPException) as ei:
        za._precheck_central_directory(zb, max_entries=3, max_cd_bytes=10**9)
    assert ei.value.status_code == 400
    assert ei.value.detail["error"] == "ZIP_TOO_MANY_ENTRIES"


def test_precheck_rejects_oversized_central_directory():
    zb = _zip({f"f{i}.csv": _CSV for i in range(5)})
    with pytest.raises(HTTPException) as ei:
        za._precheck_central_directory(zb, max_entries=200, max_cd_bytes=10)
    assert ei.value.detail["error"] == "ZIP_TOO_MANY_ENTRIES"


def test_precheck_passes_a_normal_zip():
    zb = _zip({"a.csv": _CSV, "b.csv": _CSV})
    # Returns None (no raise) for a within-bounds archive.
    assert za._precheck_central_directory(zb, max_entries=200, max_cd_bytes=10**6) is None


# ── expand_zip_single (RZ-05) ─────────────────────────────────────────────────


def test_single_zip_of_one_returns_inner():
    zb = _zip({"only.csv": _CSV})
    name, content = expand_zip_single("wrap.zip", zb)
    assert name == "only.csv"
    assert content == _CSV


def test_single_zip_of_many_rejected():
    zb = _zip({"a.csv": _CSV, "b.csv": _CSV})
    with pytest.raises(HTTPException) as ei:
        expand_zip_single("wrap.zip", zb)
    assert ei.value.status_code == 400
    assert ei.value.detail["error"] == "ZIP_MULTIPLE"


def test_single_non_zip_passthrough():
    assert expand_zip_single("data.csv", _CSV) == ("data.csv", _CSV)
    xlsx = _xlsx(["x"], [[1]])
    assert expand_zip_single("c.xlsx", xlsx) == ("c.xlsx", xlsx)


# ── dry-run wiring: read_sample_frames expands a zip into per-source frames ─────


def test_read_sample_frames_expands_zip():
    from services.api._intake_dry_run import read_sample_frames

    bi = b"So HD,Tien\nINV-1,100\nINV-2,200\n"
    cqt = b"So HD,Tien\nINV-1,100\nINV-3,300\n"
    zb = _zip({"bi.csv": bi, "cqt.csv": cqt})
    frames = read_sample_frames([("thang5.zip", zb)])
    # Keyed by inner filename stem (bi.csv -> "bi", cqt.csv -> "cqt").
    assert set(frames) == {"bi", "cqt"}
    assert list(frames["bi"].columns) == ["So HD", "Tien"]
    assert len(frames["cqt"]) == 2


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
