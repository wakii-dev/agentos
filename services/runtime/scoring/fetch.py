"""D5 — config-driven conversation fetch + deterministic sampling.

The INPUT config surface of the generic QA-scoring feature. An ``InputConfig`` is
DATA (no use-case logic): it names WHERE the conversations live (``source`` +
``conn``/``query``), WHICH columns carry the id / text / owner / group
(``fields``), and HOW to sample them (``sampling``). The pharmacist chat is just
one Input config pointing at an xlsx — a call-centre / contract-review source
flows through the identical reader.

Supported sources:
    * ``xlsx``  — read a workbook (shared ``csv_io.read_excel_robust``: calamine +
                  header-row detection), map ``fields`` → records.
    * ``pg``    — run the config's ``query`` (the caller owns that SQL) and map the
                  result columns by ``fields``. Parameterised connection; the query
                  text is the user's own (never string-built from untrusted values).
    * ``s3`` / ``api`` — declared but not yet wired (clear ``NotImplementedError``).

Sampling is DETERMINISTIC (seeded ``random.Random``) so the same config over the
same data always yields the same subset — a scoring run is reproducible:
    * ``census``      — every record (stable order by id).
    * ``random``      — a seeded fraction (``rate`` 0..1) of the whole set.
    * ``stratified``  — the seeded fraction WITHIN each stratum (``strata`` key), so
                        every owner/group/intent bucket is represented proportionally.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

# Sampling modes (the ``sampling.mode`` enum).
SAMPLE_CENSUS = "census"
SAMPLE_RANDOM = "random"
SAMPLE_STRATIFIED = "stratified"
_SAMPLE_MODES = (SAMPLE_CENSUS, SAMPLE_RANDOM, SAMPLE_STRATIFIED)

# Fetch sources (the ``source`` enum). xlsx + pg are wired; s3/api are stubs.
SOURCE_XLSX = "xlsx"
SOURCE_PG = "pg"
SOURCE_S3 = "s3"
SOURCE_API = "api"
_SOURCES = (SOURCE_XLSX, SOURCE_PG, SOURCE_S3, SOURCE_API)

_DEFAULT_SEED = 42


class FetchConfigError(ValueError):
    """A malformed Input config (fail-loud — a bad config must never ship silently)."""


@dataclass(frozen=True)
class ConversationRecord:
    """One conversation to score. ``id``/``text`` are required; ``owner``/``group_key``
    are the grouping dimensions (a supporter / their team-lead, a call-centre agent /
    queue, …); ``intent`` is optional (usually the LLM classifies it). ``raw`` keeps the
    untouched source row so a stratify key can reference any original column."""
    id: str
    text: str
    owner: str = ""
    group_key: str = ""
    intent: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def strata_value(self, key: str) -> str:
        """The stratify bucket for ``key`` — the mapped attribute (``owner`` / ``group``
        / ``intent``) or, failing that, the raw source column of that name."""
        if key in ("owner",):
            return self.owner or ""
        if key in ("group", "group_key"):
            return self.group_key or ""
        if key == "intent":
            return self.intent or ""
        return str(self.raw.get(key, "") or "")


@dataclass(frozen=True)
class SamplingConfig:
    mode: str = SAMPLE_CENSUS
    rate: float = 1.0
    strata: str = ""
    seed: int = _DEFAULT_SEED

    def validate(self) -> None:
        if self.mode not in _SAMPLE_MODES:
            raise FetchConfigError(f"sampling.mode must be one of {_SAMPLE_MODES}, got {self.mode!r}")
        if not (0.0 <= float(self.rate) <= 1.0):
            raise FetchConfigError(f"sampling.rate must be in [0,1], got {self.rate!r}")
        if self.mode == SAMPLE_STRATIFIED and not self.strata:
            raise FetchConfigError("sampling.mode=stratified requires a 'strata' key")


@dataclass(frozen=True)
class InputConfig:
    """The INPUT config surface. ``fields`` maps the logical role → source column name:
    ``{"id": ..., "text": ..., "owner"?: ..., "group"?: ...}`` (id + text required)."""
    source: str
    fields: dict[str, str]
    conn: dict[str, Any] = field(default_factory=dict)
    query: str = ""
    sampling: SamplingConfig = field(default_factory=SamplingConfig)

    def validate(self) -> None:
        if self.source not in _SOURCES:
            raise FetchConfigError(f"source must be one of {_SOURCES}, got {self.source!r}")
        for req in ("id", "text"):
            if not self.fields.get(req):
                raise FetchConfigError(f"fields.{req} is required (maps a source column)")
        if self.source == SOURCE_PG and not self.query:
            raise FetchConfigError("source=pg requires a 'query' (the SELECT to run)")
        self.sampling.validate()

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "InputConfig":
        s = d.get("sampling") or {}
        sampling = SamplingConfig(
            mode=s.get("mode", SAMPLE_CENSUS),
            rate=float(s.get("rate", 1.0)),
            strata=str(s.get("strata", "") or ""),
            seed=int(s.get("seed", _DEFAULT_SEED)),
        )
        cfg = cls(
            source=str(d.get("source", "")),
            fields=dict(d.get("fields") or {}),
            conn=dict(d.get("conn") or {}),
            query=str(d.get("query", "") or ""),
            sampling=sampling,
        )
        cfg.validate()
        return cfg


# ── source readers ────────────────────────────────────────────────────────────


def _row_to_record(row: dict[str, Any], fields: dict[str, str]) -> ConversationRecord:
    """Map ONE raw source row (dict of column→value) into a ``ConversationRecord`` via
    the ``fields`` role→column map. Missing optional columns degrade to ``""``."""
    def _get(role: str) -> str:
        col = fields.get(role)
        if not col:
            return ""
        val = row.get(col)
        return "" if val is None else str(val)

    return ConversationRecord(
        id=_get("id"),
        text=_get("text"),
        owner=_get("owner"),
        group_key=_get("group"),
        raw={str(k): v for k, v in row.items()},
    )


def _read_xlsx(cfg: InputConfig) -> list[ConversationRecord]:
    """Read an xlsx via the shared robust reader and map ``fields`` → records.
    ``conn.path`` is the workbook path; ``conn.sheet`` (optional) selects a sheet."""
    path = cfg.conn.get("path")
    if not path:
        raise FetchConfigError("source=xlsx requires conn.path (the workbook path)")
    from services.runtime.csv_io import read_excel_robust

    df = read_excel_robust(path, dtype=str)
    df = df.where(df.notna(), None)  # NaN → None so mapping yields "" not "nan"
    records: list[ConversationRecord] = []
    for row in df.to_dict(orient="records"):
        records.append(_row_to_record(row, cfg.fields))
    return records


def _read_pg(cfg: InputConfig, *, dsn: str | None) -> list[ConversationRecord]:
    """Run the config's ``query`` and map result columns by ``fields``.

    The DSN comes from ``conn.dsn`` → ``dsn`` arg → ``config.get_db_url()``. The query
    is the CALLER'S OWN SQL (they own that trust boundary); it is executed verbatim via
    a parameterised ``cursor.execute`` — NEVER string-built from untrusted values here.
    Optional ``conn.params`` (a sequence) binds ``%s`` placeholders in the query."""
    from services.runtime.db_pool import pooled_connection

    resolved = cfg.conn.get("dsn") or dsn
    if not resolved:
        from services.api.config import get_db_url

        resolved = get_db_url()
    if not resolved or not resolved.startswith(("postgresql://", "postgres://")):
        raise FetchConfigError("source=pg requires a postgresql:// DSN (conn.dsn / AGENTOPS_DB_URL)")

    params = cfg.conn.get("params")
    bind = tuple(params) if isinstance(params, (list, tuple)) else None
    records: list[ConversationRecord] = []
    with pooled_connection(resolved) as conn:
        with conn.cursor() as cur:
            cur.execute(cfg.query, bind)  # dict_row factory → each row is a mapping
            for row in cur.fetchall():
                records.append(_row_to_record(dict(row), cfg.fields))
    return records


def fetch_conversations(cfg: InputConfig, *, dsn: str | None = None) -> list[ConversationRecord]:
    """Read conversations per the Input ``cfg`` then apply deterministic sampling.

    Wired sources: ``xlsx`` (workbook path) and ``pg`` (config query). ``s3`` / ``api``
    are declared but not implemented (clear ``NotImplementedError`` — never a silent
    empty result). Returns the sampled list of :class:`ConversationRecord`."""
    cfg.validate()
    if cfg.source == SOURCE_XLSX:
        records = _read_xlsx(cfg)
    elif cfg.source == SOURCE_PG:
        records = _read_pg(cfg, dsn=dsn)
    elif cfg.source in (SOURCE_S3, SOURCE_API):
        raise NotImplementedError(
            f"fetch source={cfg.source!r} is declared but not yet wired "
            "(Stage-2 implements xlsx + pg; s3/api are a follow-up connector)."
        )
    else:  # pragma: no cover - validate() already gates this
        raise FetchConfigError(f"unknown source {cfg.source!r}")
    return sample_records(records, cfg.sampling)


# ── deterministic sampling ─────────────────────────────────────────────────────


def _pick(items: list[ConversationRecord], rate: float, rng: random.Random) -> list[ConversationRecord]:
    """Seeded pick of ``ceil(rate*n)`` items from ``items`` (already id-sorted for a
    stable base order). ``rate>=1`` returns all; ``rate<=0`` returns none. Deterministic:
    the same (items, rate, seed) always yields the same subset, in id order."""
    n = len(items)
    if n == 0 or rate <= 0.0:
        return [] if rate <= 0.0 else list(items)
    if rate >= 1.0:
        return list(items)
    k = min(n, max(1, math.ceil(rate * n)))
    chosen_idx = sorted(rng.sample(range(n), k))
    return [items[i] for i in chosen_idx]


def sample_records(records: list[ConversationRecord], sampling: SamplingConfig) -> list[ConversationRecord]:
    """Apply the sampling policy DETERMINISTICALLY (seeded). ``census`` → all;
    ``random`` → a seeded fraction of the whole; ``stratified`` → the seeded fraction
    within each ``strata`` bucket (buckets processed in sorted key order)."""
    sampling.validate()
    ordered = sorted(records, key=lambda r: r.id)
    if sampling.mode == SAMPLE_CENSUS:
        return ordered
    if sampling.mode == SAMPLE_RANDOM:
        return _pick(ordered, sampling.rate, random.Random(sampling.seed))
    # stratified — per bucket, each with its own seeded RNG derived from (seed, key) so
    # a bucket's pick is independent of iteration order yet fully reproducible.
    buckets: dict[str, list[ConversationRecord]] = {}
    for r in ordered:
        buckets.setdefault(r.strata_value(sampling.strata), []).append(r)
    out: list[ConversationRecord] = []
    for key in sorted(buckets):
        rng = random.Random(f"{sampling.seed}:{key}")
        out.extend(_pick(buckets[key], sampling.rate, rng))
    return out


__all__ = [
    "ConversationRecord", "InputConfig", "SamplingConfig", "FetchConfigError",
    "fetch_conversations", "sample_records",
    "SAMPLE_CENSUS", "SAMPLE_RANDOM", "SAMPLE_STRATIFIED",
    "SOURCE_XLSX", "SOURCE_PG", "SOURCE_S3", "SOURCE_API",
]
