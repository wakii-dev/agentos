"""Env home for the v2 → v3 ETL — the **only** place this package reads ``os.environ``.

Why this file is named ``config.py`` and lives here
===================================================
Two constraints meet:

* rules §6.3 — no ``os.environ``/``os.getenv`` outside the config allowlist in
  ``scripts/lint-guardrails.sh::is_config_file``. That allowlist is a filename glob
  (``*config.py|*config_flags.py|…``), so ``services/runtime/etl_v2/config.py``
  satisfies it while ``services/api/config_etl.py`` does **not** (verified by running
  the function itself on both paths — the latter needs a lint-guardrails edit, which
  is outside this agent's file boundary).
* ADR-0069 §4.4 — the ETL reads the v2 connection through **its own keys** (the exact names the ADR names) and must
  not share the core v3 env. Keeping those keys out of ``services/api/config*`` is
  the point: a long-lived v3 process must not be able to pick up a v2 DSN by
  accident.

Source vs destination (one direction only — ADR-0069 §4.3)
----------------------------------------------------------
* source = v2, **read-only**, ``AGENTOS_ETL_SOURCE_DB_URL``
* destination = v3, ``AGENTOS_DB_URL``

Both accessors raise when unset. That is deliberate: an ETL that silently falls back
to a default DSN is the "silent-wrong at a boundary" class rules §0 exists to stop —
in the worst case it would point source and destination at the *same* database.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from services.runtime.etl_v2.errors import EtlError

# ── Keys (named here once, so a typo is a NameError, not a silent default) ───
ENV_SOURCE_DB_URL = "AGENTOS_ETL_SOURCE_DB_URL"
ENV_DEST_DB_URL = "AGENTOS_DB_URL"
ENV_SOURCE_S3_ENDPOINT = "AGENTOS_ETL_SOURCE_S3_ENDPOINT"
ENV_SOURCE_S3_ACCESS_KEY = "AGENTOS_ETL_SOURCE_S3_ACCESS_KEY"
ENV_SOURCE_S3_SECRET_KEY = "AGENTOS_ETL_SOURCE_S3_SECRET_KEY"
ENV_SOURCE_S3_BUCKET = "AGENTOS_ETL_SOURCE_S3_BUCKET"
ENV_SOURCE_S3_REGION = "AGENTOS_ETL_SOURCE_S3_REGION"
ENV_DEST_S3_BUCKET = "AGENTOS_S3_BUCKET"
ENV_RUN_WINDOW_DAYS = "AGENTOS_ETL_RUN_WINDOW_DAYS"
ENV_REPORT_DIR = "AGENTOS_ETL_REPORT_DIR"

#: ADR-0069 §4 — only the most recent 90 days of shift history crosses over; older
#: runs stay in v2 read-only. Overridable per cutover wave, never silently.
DEFAULT_RUN_WINDOW_DAYS = 90


class EtlConfigError(EtlError):
    """Required ETL configuration is missing or self-contradictory. Fail loud."""


def _required(key: str) -> str:
    value = (os.environ.get(key) or "").strip()
    if not value:
        raise EtlConfigError(
            f"{key} is not set. The v2→v3 ETL needs both endpoints explicitly: "
            f"{ENV_SOURCE_DB_URL} (v2 source, read-only) and {ENV_DEST_DB_URL} "
            f"(v3 destination). There is no default — a guessed DSN could point "
            f"source and destination at the same database."
        )
    return value


def get_source_db_url() -> str:
    """v2 DSN, read-only (``AGENTOS_ETL_SOURCE_DB_URL``). Raises when unset."""
    return _required(ENV_SOURCE_DB_URL)


def get_dest_db_url() -> str:
    """v3 DSN (``AGENTOS_DB_URL``). Raises when unset."""
    return _required(ENV_DEST_DB_URL)


def get_run_window_days() -> int:
    """Shift-history window in days (``AGENTOS_ETL_RUN_WINDOW_DAYS``, default 90).

    A non-numeric or negative value raises rather than falling back to 90: a typo in
    the cutover command must not silently migrate a different amount of history than
    the reconciliation report claims.
    """
    raw = (os.environ.get(ENV_RUN_WINDOW_DAYS) or "").strip()
    if not raw:
        return DEFAULT_RUN_WINDOW_DAYS
    try:
        days = int(raw)
    except ValueError as exc:
        raise EtlConfigError(
            f"{ENV_RUN_WINDOW_DAYS}={raw!r} is not an integer number of days."
        ) from exc
    if days <= 0:
        raise EtlConfigError(
            f"{ENV_RUN_WINDOW_DAYS}={days} must be > 0 (ADR-0069 §4 default is "
            f"{DEFAULT_RUN_WINDOW_DAYS})."
        )
    return days


def get_report_dir() -> str:
    """Directory for reconciliation reports (``AGENTOS_ETL_REPORT_DIR``).

    Reports are cutover evidence (ADR-0069 §5.4), so they default to a stable path
    rather than a temp dir that a reboot would erase.
    """
    return (os.environ.get(ENV_REPORT_DIR) or "").strip() or "tmp/etl-reports"


@dataclass(frozen=True)
class SourceObjectStore:
    """v2 object-store coordinates (ADR-0069 §4.4 ``AGENTOS_ETL_SOURCE_S3_*``).

    ``configured`` is False when the endpoint is unset — the job then reports object
    copying as ``skipped`` instead of pretending artifacts moved. Recording rows still
    migrate; the runbook documents the artifact backfill as a separate step.
    """

    endpoint: str | None
    access_key: str | None
    secret_key: str | None
    bucket: str | None
    region: str

    @property
    def configured(self) -> bool:
        return bool(self.endpoint and self.bucket)


def get_source_object_store() -> SourceObjectStore:
    """Read the v2 object-store config. Never falls back to the v3 bucket."""
    return SourceObjectStore(
        endpoint=(os.environ.get(ENV_SOURCE_S3_ENDPOINT) or "").strip() or None,
        access_key=(os.environ.get(ENV_SOURCE_S3_ACCESS_KEY) or "").strip() or None,
        secret_key=(os.environ.get(ENV_SOURCE_S3_SECRET_KEY) or "").strip() or None,
        bucket=(os.environ.get(ENV_SOURCE_S3_BUCKET) or "").strip() or None,
        region=(os.environ.get(ENV_SOURCE_S3_REGION) or "").strip() or "us-east-1",
    )


def get_dest_bucket() -> str | None:
    """v3 destination bucket (``AGENTOS_S3_BUCKET``); ``None`` when unset."""
    return (os.environ.get(ENV_DEST_S3_BUCKET) or "").strip() or None


def assert_distinct_endpoints() -> None:
    """Refuse to run when source and destination DSNs are the same string.

    A same-DSN run would "migrate" a table onto itself: the row counts would match,
    the checksums would match, and the report would look perfect while nothing was
    verified. Cheap check, catches a copy-paste that the reconciliation cannot.
    """
    if get_source_db_url() == get_dest_db_url():
        raise EtlConfigError(
            f"{ENV_SOURCE_DB_URL} and {ENV_DEST_DB_URL} are the same DSN. The ETL is "
            f"one-way v2 → v3 and must address two different databases."
        )


__all__ = [
    "DEFAULT_RUN_WINDOW_DAYS",
    "ENV_DEST_DB_URL",
    "ENV_RUN_WINDOW_DAYS",
    "ENV_SOURCE_DB_URL",
    "EtlConfigError",
    "SourceObjectStore",
    "assert_distinct_endpoints",
    "get_dest_bucket",
    "get_dest_db_url",
    "get_report_dir",
    "get_run_window_days",
    "get_source_db_url",
    "get_source_object_store",
]
