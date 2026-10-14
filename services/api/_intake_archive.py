"""Safe ZIP auto-extraction for the structured-intake sample uploads (spec
``docs/specs/teams-new-zip-sample-upload.html``).

Accountants routinely keep a month's reconcile sources in ONE ``.zip``. The
teams/new dry-run / column-sampler / join-inference upload paths all operate on a
``(filename, bytes)`` tuple BEFORE ``_intake_sampling.sanitize_sample_filename``
gates the tabular extension. This module sits on that exact seam: it expands a
``.zip`` upload into its constituent tabular members ``(basename, bytes)`` so each
member flows through the UNCHANGED downstream gate + readers as if uploaded on its
own — non-zip uploads pass through untouched.

SECURITY (CLAUDE.md §4.1 — archives are a hostile surface):
  * **Zip-slip is structurally impossible** — extraction is in-memory only
    (``ZipFile.open`` → bounded ``read``); the archive is NEVER written to a
    filesystem path derived from an entry name. Each member keeps only its
    basename (``Path(name).name``), re-validated by ``sanitize_sample_filename``
    downstream.
  * **Zip-bomb defense** — declared sizes are NOT trusted: each entry is read with
    a hard ``cap + 1`` byte ceiling, a running total caps the whole BATCH (threaded
    across every zip in the request), and the central-directory size + entry count
    are capped BEFORE the archive is materialized (a namelist bomb builds a ZipInfo
    per entry inside the ``ZipFile`` constructor — too late for a post-construction
    cap). We deliberately avoid ``shutil.unpack_archive`` (writes to disk by entry
    path — the slip footgun).
  * **Encrypted / nested archives** are rejected / skipped (no recursion = no
    recursive bomb); **duplicate basenames** are rejected (else the stem keyer
    would silently drop a source — the canonical ``jan/data.csv`` + ``feb/data.csv``
    accountant layout).
  * **Detection is by the ``.zip`` extension ONLY, never magic bytes** — an
    ``.xlsx``/``.xlsm`` IS an OOXML zip container (PK magic), so magic-based
    detection would wrongly try to "unzip" every Excel upload.
"""
from __future__ import annotations

import io
import logging
import struct
import zipfile
from pathlib import Path

from fastapi import HTTPException
from prometheus_client import Counter

from ._intake_sampling import SAMPLE_ALLOWED_EXTENSIONS, SAMPLE_MAX_FILE_SIZE

logger = logging.getLogger("agentops.api.routes_intake")

# Informational only — detection is by extension (see is_zip_name), NOT these bytes,
# because .xlsx/.xlsm are themselves PK-zip containers (RZ-06).
ZIP_MAGIC = b"PK\x03\x04"

# ── Bounds (RZ-03). Literal constants, not env reads (config guardrail): they cap a
#    per-request, in-process decompression that runs on the 2 Gi API pod. The per-entry
#    uncompressed cap reuses the sample cap so an extracted member is bounded EXACTLY
#    like a directly-uploaded one.
ZIP_MAX_DIRECTORY_ENTRIES = 200                  # central-directory entry count (namelist-bomb guard)
ZIP_MAX_EXTRACTED = 24                            # max tabular members extracted per request
ZIP_MAX_TOTAL_UNCOMPRESSED = 256 * 1024 * 1024   # 256 MB decompressed across the whole batch
# Central-directory byte budget — CPython builds one ZipInfo per record found in the CD
# bytes, so capping the declared CD size bounds the ZipInfo materialization regardless of
# the (spoofable) entry-count field. 512 B/entry generously covers a 46 B header + a long
# Unicode filename; a legitimate ≤200-member CD is well under this (~100 KB).
ZIP_MAX_CENTRAL_DIR_BYTES = ZIP_MAX_DIRECTORY_ENTRIES * 512

# Junk wrappers macOS/Windows zips carry that are never real sample data (matched
# case-insensitively).
_JUNK_DIR_PREFIXES = ("__macosx/",)

# Observability (§4.1): count zip rejections by reason on the hostile archive surface so
# an attack (repeated namelist-bomb / encrypted probes) is visible on /metrics.
INTAKE_ZIP_REJECTED = Counter(
    "agentops_intake_zip_rejected_total",
    "Intake sample .zip uploads rejected during extraction, labelled by reason.",
    ["reason"],
)


def _reject(status: int, reason: str, detail: str) -> HTTPException:
    """Build a user-renderable ``HTTPException`` AND count the rejection. Caller does
    ``raise _reject(...)`` — returning (not raising) keeps the metric increment on the
    same line as the raise and lets ``raise _reject(...) from exc`` chain a cause."""
    INTAKE_ZIP_REJECTED.labels(reason=reason).inc()
    return HTTPException(status, {"error": reason, "detail": detail})


def is_zip_name(name: str | None) -> bool:
    """True iff ``name`` is a ``.zip`` upload — by EXTENSION only (RZ-06). A magic-byte
    check would mis-fire on ``.xlsx``/``.xlsm`` (OOXML zip containers)."""
    return Path(name or "").suffix.lower() == ".zip"


def _is_junk_entry(entry_name: str, base: str) -> bool:
    """Skip directory wrappers + hidden/dotfiles a real sample upload never needs:
    ``__MACOSX/…`` resource forks (any case), ``.DS_Store``, any dot-prefixed basename."""
    if any(entry_name.lower().startswith(p) for p in _JUNK_DIR_PREFIXES):
        return True
    return not base or base.startswith(".")


def _precheck_central_directory(content: bytes, *, max_entries: int, max_cd_bytes: int) -> None:
    """Reject a namelist bomb BEFORE ``zipfile.ZipFile()`` materializes a ZipInfo per
    entry. CPython's constructor eagerly reads the whole central directory and builds the
    full ``filelist``, so the post-construction ``len(infolist())`` cap fires too late to
    stop a hundreds-of-MB heap blowup from a (still ≤64 MB) crafted archive on the 2 Gi pod.

    Parse the End-Of-Central-Directory record (no private stdlib API) and reject when the
    declared entry count OR central-directory size exceeds the bound. A malformed/locatable-
    only-in-data signature is deferred to ``ZipFile`` (which validates thoroughly) — the
    post-construction cap remains as defense-in-depth for that rare case."""
    sig = b"PK\x05\x06"
    window = 22 + 0xFFFF  # EOCD = 22-byte record + up to a 65535-byte trailing comment
    idx = content.rfind(sig, max(0, len(content) - window))
    if idx < 0 or idx + 22 > len(content):
        return  # no parseable EOCD in the window → let ZipFile raise BadZipFile (ZIP_INVALID)
    comment_len = struct.unpack_from("<H", content, idx + 20)[0]
    if idx + 22 + comment_len != len(content):
        return  # signature is inside data/comment, not the real EOCD → defer to ZipFile
    total_entries = struct.unpack_from("<H", content, idx + 10)[0]
    size_cd = struct.unpack_from("<I", content, idx + 12)[0]
    # ZIP64 sentinels (0xFFFF / 0xFFFFFFFF) mean "see the ZIP64 record" — at that scale we
    # reject outright (our cap is 200 entries, far below any ZIP64 threshold).
    if (
        total_entries == 0xFFFF
        or size_cd == 0xFFFFFFFF
        or total_entries > max_entries
        or size_cd > max_cd_bytes
    ):
        raise _reject(
            400, "ZIP_TOO_MANY_ENTRIES", f"Tệp .zip có quá nhiều mục (>{max_entries})."
        )


def _iter_zip_members(
    content: bytes,
    *,
    per_entry_cap: int = SAMPLE_MAX_FILE_SIZE,
    total_cap: int = ZIP_MAX_TOTAL_UNCOMPRESSED,
    max_entries: int = ZIP_MAX_DIRECTORY_ENTRIES,
    max_extracted: int = ZIP_MAX_EXTRACTED,
    max_cd_bytes: int = ZIP_MAX_CENTRAL_DIR_BYTES,
) -> tuple[list[tuple[str, bytes]], list[str]]:
    """Extract the tabular members of an in-memory zip ``content`` → ``(extracted,
    skipped)`` where ``extracted`` is a list of ``(basename, bytes)`` and ``skipped``
    names the entries deliberately ignored (non-tabular / junk / nested archive).

    Bounds (RZ-03) are parameters so tests + the batch caller can exercise them with tiny
    limits. Raises a user-renderable ``HTTPException`` (4xx, metered) on a hostile /
    unusable archive — never a 500.
    """
    _precheck_central_directory(content, max_entries=max_entries, max_cd_bytes=max_cd_bytes)
    try:
        zf = zipfile.ZipFile(io.BytesIO(content))
    except (zipfile.BadZipFile, OSError, EOFError, NotImplementedError) as exc:
        raise _reject(400, "ZIP_INVALID", "Tệp .zip hỏng hoặc không đọc được.") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > max_entries:  # defense-in-depth (the precheck is the primary guard)
            raise _reject(
                400, "ZIP_TOO_MANY_ENTRIES", f"Tệp .zip có quá nhiều mục (>{max_entries})."
            )

        extracted: list[tuple[str, bytes]] = []
        skipped: list[str] = []
        running_total = 0
        for info in infos:
            entry_name = info.filename
            base = Path(entry_name).name  # RZ-02: basename only — no archive-supplied path
            if info.is_dir() or _is_junk_entry(entry_name, base):
                continue
            # RZ-03: a per-file encryption flag means we cannot read it without a password.
            if info.flag_bits & 0x1:
                raise _reject(
                    400, "ZIP_ENCRYPTED",
                    "Tệp .zip có mật khẩu — chưa hỗ trợ. Hãy giải nén rồi tải lại.",
                )
            ext = Path(base).suffix.lower()
            # Skip nested archives (no recursion = no recursive bomb) + non-tabular members.
            if ext == ".zip" or ext not in SAMPLE_ALLOWED_EXTENSIONS:
                skipped.append(base)
                continue

            # RZ-03: bounded decompress — read cap+1 so an oversized/declared-huge member is
            # caught WITHOUT pulling an unbounded amount into RAM (do NOT trust info.file_size).
            try:
                with zf.open(info) as fh:
                    data = fh.read(per_entry_cap + 1)
            except (zipfile.BadZipFile, OSError, EOFError, RuntimeError, NotImplementedError) as exc:
                # RuntimeError: encrypted-entry read without a password; NotImplementedError:
                # an unsupported compression method — both are a bad upload (400), not a crash.
                raise _reject(
                    400, "ZIP_INVALID", f"Không giải nén được '{base}' trong .zip."
                ) from exc
            if len(data) > per_entry_cap:
                raise _reject(
                    413, "ZIP_ENTRY_TOO_LARGE",
                    f"Tệp '{base}' trong .zip vượt giới hạn 64MB sau giải nén.",
                )
            running_total += len(data)
            if running_total > total_cap:
                raise _reject(
                    413, "ZIP_TOTAL_TOO_LARGE",
                    "Tổng dung lượng sau giải nén vượt giới hạn 256MB.",
                )
            extracted.append((base, data))
            if len(extracted) > max_extracted:
                raise _reject(
                    413, "ZIP_TOO_MANY_EXTRACTED",
                    f"Tệp .zip chứa quá nhiều tệp dữ liệu (>{max_extracted}).",
                )

    return extracted, skipped


def _no_tabular_error(skipped: list[str]) -> HTTPException:
    """A zip with zero usable tabular members is an HONEST error (RZ-04), never a silent
    empty run — name a few of the skipped entries so the user knows why."""
    sample = ", ".join(skipped[:5]) if skipped else "(trống)"
    return _reject(
        400, "ZIP_NO_TABULAR",
        "Tệp .zip không có tệp dữ liệu hợp lệ (.csv/.tsv/.txt/.xlsx/.xls). "
        f"Đã bỏ qua: {sample}",
    )


def expand_zip_uploads(
    files: list[tuple[str | None, bytes]],
    *,
    max_extracted: int = ZIP_MAX_EXTRACTED,
    total_cap: int = ZIP_MAX_TOTAL_UNCOMPRESSED,
) -> list[tuple[str | None, bytes]]:
    """Expand any ``.zip`` upload in ``files`` into its tabular members (RZ-01); pass
    non-zip uploads through unchanged.

    The extracted-file COUNT and the decompressed-BYTES total are both threaded across ALL
    zips in the batch (so N zips cannot multiply past either ceiling). A zip that yields
    zero tabular members raises ``ZIP_NO_TABULAR``; two extracted members sharing a
    basename raise ``ZIP_DUPLICATE_NAMES`` (else the downstream stem keyer would silently
    drop one source). Each emitted name is a safe basename; the downstream
    ``sanitize_sample_filename`` re-validates it (defense-in-depth)."""
    out: list[tuple[str | None, bytes]] = []
    extracted_count = 0
    batch_bytes = 0
    seen_basenames: set[str] = set()
    for name, content in files:
        if not is_zip_name(name):
            out.append((name, content))
            continue
        remaining_count = max_extracted - extracted_count
        if remaining_count <= 0:
            raise _reject(
                413, "ZIP_TOO_MANY_EXTRACTED",
                f"Tổng số tệp sau giải nén vượt giới hạn ({max_extracted}).",
            )
        members, skipped = _iter_zip_members(
            content, max_extracted=remaining_count, total_cap=total_cap - batch_bytes
        )
        if not members:
            raise _no_tabular_error(skipped)
        for base, data in members:
            if base in seen_basenames:
                raise _reject(
                    400, "ZIP_DUPLICATE_NAMES",
                    f"Tệp .zip có nhiều tệp trùng tên '{base}' — mỗi tệp dữ liệu phải có tên khác nhau.",
                )
            seen_basenames.add(base)
            out.append((base, data))
            batch_bytes += len(data)
        extracted_count += len(members)
        if skipped:
            logger.info(
                "intake: zip '%s' expanded to %d member(s), skipped %d non-tabular",
                name, len(members), len(skipped),
            )
    return out


def expand_zip_single(
    name: str | None,
    content: bytes,
    *,
    per_entry_cap: int = SAMPLE_MAX_FILE_SIZE,
    total_cap: int = ZIP_MAX_TOTAL_UNCOMPRESSED,
) -> tuple[str | None, bytes]:
    """Single-file surfaces (sample-columns, each side of infer-join, the R-10 expected
    output) accept a ``.zip`` iff it holds EXACTLY ONE tabular member (RZ-05).

    Returns the inner ``(basename, bytes)`` for a zip-of-one; ``(name, content)``
    unchanged for a non-zip (the downstream sanitize still gates it). Raises
    ``ZIP_NO_TABULAR`` (0 members) or ``ZIP_MULTIPLE`` (>1 — the user must pick one).

    ``per_entry_cap`` / ``total_cap`` default to the *sample-upload* bounds (the 2 Gi API
    pod surface). A non-upload caller that legitimately handles a larger single member
    (e.g. the runtime replaying a portal recording whose export is a month of reconcile
    data — :func:`services.runtime.specs.artifact_data._unwrap_single_zip_member`) passes a
    larger, still-bounded cap so the member is not rejected as ``ZIP_ENTRY_TOO_LARGE``."""
    if not is_zip_name(name):
        return (name, content)
    members, skipped = _iter_zip_members(
        content, per_entry_cap=per_entry_cap, total_cap=total_cap
    )
    if not members:
        raise _no_tabular_error(skipped)
    if len(members) > 1:
        names = ", ".join(m[0] for m in members[:5])
        raise _reject(
            400, "ZIP_MULTIPLE",
            "Tệp .zip chứa nhiều tệp — ô này chỉ nhận 1 tệp. "
            f"Hãy chọn 1 trong: {names}",
        )
    return members[0]
