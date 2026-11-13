"""Administrative-unit gazetteer as DATA — ``kb_entity`` type ``admin_area`` (R-4 / T-12).

**The problem this closes.** ``ai/redactor.py`` masks every Title-Case multi-word
Vietnamese span as a person name, so "Cầu Giấy" / "Tân An" became ``«NAME_n»``
*before* the question reached retrieval or the model — the redactor ate the very
lookup key the answer needs, and ``kb_unanswered.question_redacted`` lost the place
the user asked about. The in-code allowlist ``redactor._PLACE_RELIGION_ALLOW`` carries
a comment asking to keep it "a tight, reviewable set, not a gazetteer" — that comment
is RIGHT, so the fix is **not** to widen it.

**The fix is a data layer, not a bigger constant.** Administrative units live in
``kb_entity`` (type ``admin_area``, an ``active`` row of the open ``kb_entity_type``
vocabulary that :func:`ensure_admin_area_type` writes idempotently) and are read
**per tenant**. v3 renamed v2's Vietnamese identifier ``pham_vi`` to ``admin_area``
(kb-v2-port R-18, rules §13.1). A name in the tenant's
gazetteer is not masked. Harness component: **Context** (grounding) wrapped by
**Security** (the rule below), never "teach the model which words are places".

**The rule is deliberately tight (both conditions, always):**

1. the span is **≥ 2 words** (:data:`MIN_PLACE_WORDS`) — a one-word entry can NEVER
   allowlist anything, because one-word toponyms collide head-on with Vietnamese
   given names ("An", "Tân", "Phú", "Hòa", "Bình", "Nam", "Long", "Giang" …) and
   un-masking those would leak real people; and
2. the **whole recognised span**, folded, equals a ``admin_area`` entity of **that same
   tenant** — not a prefix, not a substring. "Nguyễn Hoàng Sa" still masks even
   though "Hoàng Sa" is a place.

Only ``status='published'`` entities allowlist (:data:`GAZETTEER_STATUSES`): a unit
still under review, or one a clash flagged ``needs_review``, must not silently switch
masking off. Every failure mode — migration absent, DB unreachable, cache cold, empty
tenant — yields an **empty** gazetteer, i.e. *more* masking. Fail-closed by
construction.

**One fold authority.** Terms are compared with
:func:`services.runtime.ai.kb_scope.fold`, the same function the DB mirrors in
``kb_entity.name_folded`` (GENERATED STORED) and that ``entity_store`` writes into
``aliases_folded``. Python-side and DB-side can therefore never disagree
(``test_kb_entity_layer::test_db_fold_matches_python_fold`` locks that).

**By-product for T-13's ``tbl_lookup``** (R-4 "dùng cùng ``kb_entity.aliases_folded``
để map tên địa bàn → nhóm"): :func:`resolve_place` is the ONE entry point for
name → ``admin_area`` entity. It pins ``type`` and reuses
``entity_store.resolve_entity``; ``tbl_lookup`` must call it rather than mint a second
piece of SQL over the same columns.

**Catalogue ownership (spec OQ-3/OQ-4, B+BU 2026-10-19):** the official
post-reorganisation catalogue is owned and approved by **BU AF**.
:data:`BOOTSTRAP_CATALOG` here is only the province-level bootstrap (34 units, the
full set at the time of writing — 25 ``tỉnh`` + 9 ``thành phố trực thuộc trung
ương``; source: vi.wikipedia "Đơn vị hành chính cấp tỉnh (Việt Nam)" /
"Tỉnh (Việt Nam)", read 2026-10-19, stated as of 2026-09-20). Ward/commune level
(``phường``/``xã``) is NOT bootstrapped — that is the BU AF deliverable, loaded
through :func:`seed_admin_area` with ``entries=``, which is why the seeder takes a
catalogue instead of hardcoding one.
"""
from __future__ import annotations

import logging
from typing import Any, Iterable, Sequence

from services.runtime.ai.kb_scope import fold

logger = logging.getLogger(__name__)

#: ``kb_entity.type`` of an administrative unit (v2 name: ``pham_vi``). The
#: ``kb_entity_layer`` migration still seeds only the v2 vocabulary, so
#: :func:`seed_admin_area` writes this type row itself (``kb_entity_type`` is an
#: OPEN vocabulary: "admins add more by INSERT").
ADMIN_AREA_TYPE = "admin_area"
ADMIN_AREA_LABEL = "Địa bàn hành chính"

#: A gazetteer term shorter than this many words can never suppress masking. The
#: single most important constant in this module: one-word Vietnamese toponyms are
#: also extremely common given names, so a one-word allowlist entry is a person-name
#: leak. Entries below the floor are DROPPED from the allowlist (and counted), which
#: is the fail-closed direction — they keep being masked.
MIN_PLACE_WORDS = 2

#: Only these ``kb_entity.status`` values allowlist a name. Narrower on purpose than
#: ``entity_store._RESOLVABLE_STATUSES`` (which includes ``candidate`` /
#: ``needs_review`` so a clash keeps surfacing): switching masking OFF is a security
#: decision and must be an approved, published row.
GAZETTEER_STATUSES = ("published",)

#: ``sot_cache`` namespace. ``redaction`` is a SECURITY namespace (shorter TTL
#: backstop, never caches a failed load) — the same namespace the redactor already
#: uses for ``domain_redaction_policies``.
CACHE_NAMESPACE = "redaction"
_CACHE_PREFIX = "admin_area_gazetteer"

#: Province-level bootstrap. Canonical names ONLY — every extra alias widens the
#: un-masked surface, so aliases are left to BU AF with evidence. Diacritic- and
#: case-insensitivity come free from folding, so no "no-diacritic" aliases are needed.
#:
#: Deliberately EXCLUDED: toponyms that are literally a person's name
#: ("Hồ Chí Minh", "Hai Bà Trưng", "Ngô Quyền", "Lê Chân", "Nguyễn Thái Bình", …).
#: Allowlisting those would un-mask a person-name pattern; the centrally-governed city
#: is therefore seeded under its official full form "Thành phố Hồ Chí Minh", which the
#: whole-span rule will not match against a bare "Hồ Chí Minh". Adding a
#: person-derived toponym is a BU AF decision and must be measured on the held-out set
#: first (``services/tests/fixtures/pii_heldout/places.json``).
BOOTSTRAP_CATALOG: tuple[str, ...] = (
    # 9 thành phố trực thuộc trung ương
    "Hà Nội", "Thành phố Hồ Chí Minh", "Hải Phòng", "Đà Nẵng", "Cần Thơ", "Huế",
    "Đồng Nai", "Quảng Ninh", "Bắc Ninh",
    # 25 tỉnh
    "An Giang", "Cà Mau", "Cao Bằng", "Điện Biên", "Đắk Lắk", "Đồng Tháp", "Gia Lai",
    "Hà Tĩnh", "Hưng Yên", "Khánh Hòa", "Lai Châu", "Lâm Đồng", "Lạng Sơn", "Lào Cai",
    "Nghệ An", "Ninh Bình", "Phú Thọ", "Quảng Ngãi", "Quảng Trị", "Sơn La", "Tây Ninh",
    "Thái Nguyên", "Thanh Hóa", "Tuyên Quang", "Vĩnh Long",
)


class PlaceGazetteer:
    """Immutable, tenant-bound allowlist of administrative-unit names.

    ``allows(span)`` is the WHOLE rule from the module docstring in one place: a span
    is spared iff it has ≥ :data:`MIN_PLACE_WORDS` words AND its folded form is a
    published ``admin_area`` term of this tenant. Terms that fail the word floor are
    dropped at construction, so a bad catalogue row cannot widen the allowlist at
    lookup time either (the rule is enforced on both sides, not trusted once).
    """

    __slots__ = ("tenant_id", "_terms", "dropped_short")

    def __init__(self, tenant_id: str, terms: Iterable[str]) -> None:
        kept: set[str] = set()
        dropped = 0
        for raw in terms or ():
            folded = fold(raw)
            if not folded:
                continue
            if len(folded.split()) < MIN_PLACE_WORDS:
                dropped += 1
                continue
            kept.add(folded)
        self.tenant_id = tenant_id or ""
        self._terms = frozenset(kept)
        self.dropped_short = dropped

    def allows(self, value: str) -> bool:
        """True iff ``value`` is an administrative unit of this tenant (≥2 words)."""
        if not value:
            return False
        if len(str(value).split()) < MIN_PLACE_WORDS:
            return False
        return fold(value) in self._terms

    @property
    def terms(self) -> frozenset[str]:
        return self._terms

    def __len__(self) -> int:
        return len(self._terms)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"PlaceGazetteer(tenant_id={self.tenant_id!r}, terms={len(self._terms)})"


#: Shared empty gazetteer — what every failure path returns (nothing allowlisted).
EMPTY_GAZETTEER = PlaceGazetteer("", ())


# ── reads ────────────────────────────────────────────────────────────────────

def place_terms(conn: Any, tenant_id: str) -> list[str]:
    """Folded canonical + alias terms of this tenant's published ``admin_area`` rows.

    Reads the folded columns the DB/``entity_store`` already wrote
    (``name_folded`` GENERATED, ``aliases_folded``) rather than re-folding raw text,
    so the allowlist is byte-identical to what the entity layer resolves. Returns
    ``[]`` (never raises) when the entity layer is absent — the caller then masks
    everything.
    """
    tenant = (tenant_id or "").strip()
    if not tenant:
        return []
    from services.runtime.knowledge import entity_store

    if not entity_store.entity_layer_present(conn):
        logger.warning("kb_entity absent; admin_area gazetteer empty (masking place names)")
        return []
    statuses = ", ".join(f"'{s}'" for s in GAZETTEER_STATUSES)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT name_folded, aliases_folded FROM kb_entity "
            "WHERE tenant_id = %(tenant)s AND type = %(type)s "
            f"  AND status IN ({statuses}) "
            "ORDER BY id",
            {"tenant": tenant, "type": ADMIN_AREA_TYPE})
        rows = cur.fetchall()
    terms: list[str] = []
    for row in rows:
        name = row["name_folded"] if isinstance(row, dict) else row[0]
        aliases = (row["aliases_folded"] if isinstance(row, dict) else row[1]) or []
        for term in (name, *aliases):
            if term and term not in terms:
                terms.append(term)
    return terms


def _load_terms(tenant_id: str) -> list[str]:
    """Durable read on this module's OWN connection. FAIL-CLOSED to ``[]``.

    The redactor has no connection in hand (it is called from prompt-building code
    deep inside a turn), so the gazetteer owns its read — the same shape as
    ``domain_redaction_store`` already used by ``redactor._load_policy_from_store``.
    """
    try:
        from services.api.config import get_db_url
        from services.runtime._store_base import is_postgres_dsn
        from services.runtime.db_pool import pooled_connection

        dsn = get_db_url()
        if not is_postgres_dsn(dsn):
            return []
        # NO ``conn.read_only = True`` here: it is SESSION-level on a SHARED pooled
        # connection and leaked to the next borrower (ReadOnlySqlTransaction on every
        # INSERT/UPDATE after it). place_terms only SELECTs.
        with pooled_connection(dsn) as conn:
            return place_terms(conn, tenant_id)
    except Exception as exc:  # noqa: BLE001 - fail-CLOSED: no terms ⇒ mask everything
        logger.warning("admin_area gazetteer read failed for tenant %r: %s", tenant_id, exc)
        return []


def gazetteer_for(tenant_id: str) -> PlaceGazetteer:
    """This tenant's :class:`PlaceGazetteer`, cached via ``sot_cache``.

    Cached in the SECURITY namespace (short TTL backstop, failed loads never cached)
    because the value gates masking: a stale-permissive entry is a leak, so doubt must
    re-read the DB soon. Degrades to a direct read when the cache is unavailable, and
    to :data:`EMPTY_GAZETTEER` when the read itself fails.
    """
    tenant = (tenant_id or "").strip()
    if not tenant:
        return EMPTY_GAZETTEER
    try:
        from services.runtime.sot_cache import cached_get

        terms = cached_get(CACHE_NAMESPACE, f"{_CACHE_PREFIX}\x1f{tenant}",
                           lambda: _load_terms(tenant))
    except Exception as exc:  # noqa: BLE001 - cache fault ⇒ direct read
        logger.warning("admin_area gazetteer cache unavailable (%s); reading directly", exc)
        terms = _load_terms(tenant)
    gaz = PlaceGazetteer(tenant, terms or ())
    if gaz.dropped_short:
        logger.warning(
            "admin_area gazetteer tenant=%r: bỏ %d mục < %d từ (một từ sẽ lọt tên người)",
            tenant, gaz.dropped_short, MIN_PLACE_WORDS)
    return gaz


def invalidate_gazetteer(tenant_id: str | None = None) -> None:
    """Drop the cached gazetteer after a write. Call AFTER the commit."""
    try:
        from services.runtime.sot_cache import invalidate

        key = (f"{_CACHE_PREFIX}\x1f{tenant_id.strip()}"
               if (tenant_id or "").strip() else None)
        invalidate(CACHE_NAMESPACE, key)
    except Exception as exc:  # noqa: BLE001 - invalidation is best-effort (TTL backstops)
        logger.warning("admin_area gazetteer invalidate failed: %s", exc)


def resolve_place(conn: Any, tenant_id: str, name: str) -> Any:
    """Resolve ``name`` to a ``admin_area`` entity — the ONE lookup T-13 must reuse.

    Returns an ``entity_store.EntityResolution`` (``resolved`` / ``none`` /
    ``ambiguous``); an ambiguous name is NOT elected, exactly as elsewhere in the
    entity layer. This is R-4's by-product: ``tbl_lookup`` maps a locality name to its
    group through the same ``name_folded`` / ``aliases_folded`` columns the redactor
    reads, instead of a second lookup path with its own folding.
    """
    from services.runtime.knowledge import entity_store

    return entity_store.resolve_entity(conn, tenant_id, type=ADMIN_AREA_TYPE, name=name)


# ── seeding ──────────────────────────────────────────────────────────────────

def ensure_admin_area_type(conn: Any) -> None:
    """Insert the ``admin_area`` row of ``kb_entity_type`` if absent. Caller commits.

    ``kb_entity.type`` is a FK to that vocabulary, so without the row every insert
    below fails loud (ForeignKeyViolation) instead of seeding anything. Idempotent;
    an existing row (even ``deprecated``) is left exactly as an admin set it.
    """
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_entity_type (type, label) VALUES (%s, %s) "
            "ON CONFLICT (type) DO NOTHING",
            (ADMIN_AREA_TYPE, ADMIN_AREA_LABEL))


def seed_admin_area(
    conn: Any, tenant_id: str, *,
    entries: Sequence[str | tuple[str, Sequence[str]]] | None = None,
    status: str = "published",
) -> dict[str, int]:
    """Load administrative units into ``kb_entity`` / ``admin_area``. Caller commits.

    ``entries`` is the catalogue: either plain canonical names, or
    ``(canonical_name, aliases)`` pairs. Defaults to :data:`BOOTSTRAP_CATALOG`; BU AF's
    fuller catalogue is passed in, NOT pasted into this file.

    Idempotent through ``entity_store.ensure_entity`` (resolve-or-create on the folded
    canonical UNIQUE, aliases merged additively), so it is safe to re-run on every
    boot. Returns counts; an ``EntityClash`` (a name already used by a DIFFERENT
    entity, e.g. a ``chuc_danh``) is counted as ``clashed`` and left for a human —
    this seeder never merges entities.

    Names below :data:`MIN_PLACE_WORDS` words are still STORED (``Huế`` is a real
    unit that ``tbl_lookup`` must resolve) but can never allowlist — the floor lives
    in :class:`PlaceGazetteer`, so storage and redaction policy stay separate.
    """
    tenant = (tenant_id or "").strip()
    if not tenant:
        raise ValueError("seed_admin_area requires a tenant_id")
    from services.runtime.knowledge import entity_store

    catalogue = entries if entries is not None else BOOTSTRAP_CATALOG
    ensure_admin_area_type(conn)
    counts = {"seen": 0, "stored": 0, "clashed": 0, "short": 0}
    for entry in catalogue:
        if isinstance(entry, str):
            canonical, aliases = entry, ()
        else:
            canonical, aliases = entry[0], tuple(entry[1] or ())
        canonical = " ".join(str(canonical or "").split())
        if not canonical:
            continue
        counts["seen"] += 1
        if len(fold(canonical).split()) < MIN_PLACE_WORDS:
            counts["short"] += 1
        try:
            entity_store.ensure_entity(
                conn, tenant, type=ADMIN_AREA_TYPE, canonical_name=canonical,
                aliases=aliases, status=status)
            counts["stored"] += 1
        except entity_store.EntityClash as clash:
            counts["clashed"] += 1
            logger.warning(
                "admin_area %r đụng thực thể khác %s — đã gắn needs_review, cần người xử",
                canonical, clash.candidate_ids)
    return counts


__all__ = [
    "BOOTSTRAP_CATALOG", "CACHE_NAMESPACE", "EMPTY_GAZETTEER", "GAZETTEER_STATUSES",
    "ADMIN_AREA_LABEL", "ADMIN_AREA_TYPE", "MIN_PLACE_WORDS", "PlaceGazetteer",
    "ensure_admin_area_type", "gazetteer_for", "invalidate_gazetteer", "place_terms", "resolve_place",
    "seed_admin_area",
]
