"""Unified persona registry (spec persona-inherits-archetype T-1 / R-3).

ONE resolver for an agent's display name, so the same job surfaces the same
teammate on EVERY build path — ending the two-uncoordinated-tables drift where a
reconcile agent was "An Hoa" when built by the finance bootstrap but "An Đối Soát"
when built by the intake builder.

Resolution priority (most-specific first):
  1. ``capability_id``  → a domain's SPECIFIC named teammate
                          (``reconcile.bi_cqt`` → "An Hoa"). Domain bootstraps
                          PUBLISH these via :func:`register_persona` at registration,
                          so a domain keeps its distinctive persona while sharing the
                          one resolver (no name duplicated into a second table).
  2. ``op_kind``        → the generic ROLE persona (any ``reconcile`` → "An Đối Soát").
  3. ``archetype``      → the archetype persona (any ``fetch`` → "An Tải Xuất").
  4. default            → "An Xử Lý".

This module is the single source for 2 & 3 (moved here from ``_intake_personas``,
now a thin back-compat shim). 1 is populated at runtime by the domain bootstraps.
"""
from __future__ import annotations

import hashlib

#: op-kind → generic role persona (the transform's JOB). The same op always maps
#: to the same named teammate across hand-built + intake teams.
PERSONA_BY_OP: dict[str, str] = {
    "join": "An Gộp Nguồn",
    "merge": "An Gộp Nguồn",
    "filter": "An Lọc",
    "derive": "An Tính Toán",
    "derive_column": "An Tính Toán",
    "aggregate": "An Tổng Hợp",
    "reconcile": "An Đối Soát",
    "pivot": "An Xoay Bảng",
    # unpivot is the inverse of pivot (pandas melt) — a wide table's day/month/kpi
    # columns get "unfolded" into rows. Named its own teammate so the FE/BE
    # op-taxonomy pin resolves deterministically for the ``unpivot`` verb (rather
    # than falling through to the generic "An Chuẩn Hoá" transform-archetype persona).
    "unpivot": "An Bung Bảng",
    # normalize (no-expression column cleanup) lowers to the run-time ``transform`` op;
    # name it explicitly so resolve_persona / persona_name give the SAME teammate the
    # archetype fallback already produces ("An Chuẩn Hoá" via PERSONA_BY_ARCHETYPE
    # ["transform"]) — and so the FE/BE op-taxonomy pin (an editor verb needs a canonical
    # persona) resolves deterministically for the ``normalize`` editor verb.
    "normalize": "An Chuẩn Hoá",
    "report": "An Báo Cáo",
    "extract": "An Trích Xuất",
}

#: archetype → persona (fallback when no distinctive op kind is available).
#:
#: COVERAGE INVARIANT (checked by :func:`archetype_persona_coverage_gaps`, asserted in
#: the test suite): every op-bearing archetype in ``agent_types.ARCHETYPE_OP_FAMILY``
#: MUST have an entry here, so the archetype tier of :func:`resolve_persona` never falls
#: through to ``DEFAULT_PERSONA`` for an agent that actually runs an op but carries no
#: ``op_kind``. ``reconcile`` reuses the SAME
#: "An Đối Soát" the ``reconcile`` op already resolves to (one identity, not a dup);
#: ``transform``/``detect``/``narrative`` get their own role personas. ``form_upload``
#: is an upload node (empty op-family) but still names its teammate.
PERSONA_BY_ARCHETYPE: dict[str, str] = {
    "fetch": "An Tải Xuất",
    "form_upload": "An Nhận Tệp",
    "report": "An Báo Cáo",
    "transform": "An Chuẩn Hoá",
    "detect": "An Phát Hiện",
    "narrative": "An Tường Thuật",
    "reconcile": "An Đối Soát",
    "extractor": "An Trích Xuất",
    # Governance / notification teammates (NON-op archetypes — empty op-family, so exempt
    # from the coverage invariant below). Named here so the classic analysis-lane composer's
    # human-gate + notify cards are role-named through the ONE SoT (teams-wizard-coherence
    # P2b) instead of falling through to the generic ``DEFAULT_PERSONA``.
    "approval": "An Phê Duyệt",
    "notify": "An Thông Báo",
}

DEFAULT_PERSONA = "An Xử Lý"
_MAX_CONTEXT = 32

#: capability_id → specific named teammate. Populated by domain bootstraps via
#: :func:`register_persona` (idempotent upsert). Empty until a bootstrap runs.
_PERSONA_BY_CAPABILITY: dict[str, str] = {}

#: display_name → the ONE capability_id that owns it (the persona's identity key).
#: Reverse index of ``_PERSONA_BY_CAPABILITY``, maintained so the uniqueness guard
#: (R-6) can detect a NAME claimed by a SECOND, different identity in O(1).
_CAPABILITY_BY_NAME: dict[str, str] = {}


class PersonaNameConflict(ValueError):
    """Fail-closed: a display_name already owned by a DIFFERENT persona identity.

    A persona is one EMPLOYEE — its display_name maps to exactly one identity
    (``capability_id``) + archetype (spec intake-opchain-ux R-6). Re-registering the
    SAME identity (same capability_id → same name) is fine (idempotent re-bootstrap);
    registering a SECOND identity under a name already taken is refused here so two
    different teammates can never share a name.
    """


def register_persona(capability_id: str, name: str) -> None:
    """Publish a domain's capability→persona so the one resolver knows it.

    Called by each domain bootstrap for every agent it registers. Idempotent
    (last write wins) for the SAME identity, so re-running a bootstrap is safe.

    Fail-closed uniqueness (R-6): refuses with :class:`PersonaNameConflict` if
    ``name`` is already owned by a DIFFERENT ``capability_id`` — two distinct
    personas may never share one display_name. A SAME persona (same capability_id)
    reused across teams is allowed; only a name collision between DIFFERENT
    identities is rejected.
    """
    if not capability_id or not name:
        return
    owner = _CAPABILITY_BY_NAME.get(name)
    if owner is not None and owner != capability_id:
        raise PersonaNameConflict(
            f"persona display_name {name!r} is already owned by capability "
            f"{owner!r}; cannot register a different identity {capability_id!r} "
            "under the same name — a persona is one unique employee (R-6)"
        )
    # A capability that previously published a DIFFERENT name is renamed (its old
    # name frees up) — keep the reverse index consistent so a re-bootstrap that
    # changes a roster name does not leave a stale ownership lock.
    prior_name = _PERSONA_BY_CAPABILITY.get(capability_id)
    if prior_name is not None and prior_name != name:
        _CAPABILITY_BY_NAME.pop(prior_name, None)
    _PERSONA_BY_CAPABILITY[capability_id] = name
    _CAPABILITY_BY_NAME[name] = capability_id


def persona_for_capability(capability_id: str | None) -> str | None:
    """The specific persona published for a capability, or None."""
    return _PERSONA_BY_CAPABILITY.get(capability_id or "")


def capability_for_persona(name: str | None) -> str | None:
    """The ONE capability_id that owns a persona display_name, or None if the name
    is not a registered domain persona (R-6 identity lookup)."""
    return _CAPABILITY_BY_NAME.get(name or "")


#: op-kinds that are ALIASES for the same job, so sharing ONE persona name across
#: them is correct identity reuse — NOT a duplicate. (``join``/``merge`` are the same
#: "gộp nguồn" role; ``derive``/``derive_column`` the same "tính toán" role.) The
#: canonical-uniqueness check (R-6) treats each group as a single identity.
_OP_ALIAS_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"join", "merge"}),
    frozenset({"derive", "derive_column"}),
    # ``normalize`` (op-role) and ``transform`` (archetype-role) are the SAME teammate
    # "An Chuẩn Hoá": the normalize no-expression column-cleanup IS the transform
    # archetype's job. Collapsing them to one role-key keeps the R-6 uniqueness check
    # from flagging the shared name as two unrelated identities (mirrors how the
    # like-named op/archetype ``report`` folds into one "An Báo Cáo").
    frozenset({"normalize", "transform"}),
    # The extract operation is the one job owned by the extractor archetype.
    frozenset({"extract", "extractor"}),
)


def _op_role_key(op_kind: str) -> str:
    """A stable identity key for an op-kind: its alias-group representative (the
    alphabetically-first member) so aliases collapse to one role, everything else
    keys to itself."""
    for group in _OP_ALIAS_GROUPS:
        if op_kind in group:
            return min(group)
    return op_kind


def canonical_persona_conflicts() -> dict[str, list[str]]:
    """R-6 invariant on the canonical maps: each persona display_name must denote
    exactly ONE role identity.

    Returns ``{display_name: [conflicting role-keys]}`` for any name that is used by
    TWO OR MORE UNRELATED roles (after collapsing op-aliases). A name shared by an
    op-role and the matching archetype-role (e.g. ``report`` op + ``report`` archetype
    → "An Báo Cáo") is the SAME persona, so the archetype-key folds into the op-key
    when both maps point a name at the like-named role. Empty dict ⇒ the canonical
    registry has unique names.
    """
    roles_by_name: dict[str, set[str]] = {}
    for op_kind, name in PERSONA_BY_OP.items():
        roles_by_name.setdefault(name, set()).add(_op_role_key(op_kind))
    for archetype, name in PERSONA_BY_ARCHETYPE.items():
        # An archetype persona that matches a like-named op role is the SAME teammate
        # (op ``report`` and archetype ``report`` are one "An Báo Cáo"); only count
        # the archetype as a SEPARATE role when no op already claims this name with
        # the same role-key.
        keys = roles_by_name.setdefault(name, set())
        keys.add(_op_role_key(archetype))
    return {name: sorted(keys) for name, keys in roles_by_name.items() if len(keys) > 1}


def resolve_persona(
    archetype: str | None = None,
    *,
    op_kind: str | None = None,
    capability_id: str | None = None,
    context: str | None = None,
) -> str:
    """Resolve a persona name by priority capability → op → archetype → default.

    ``context`` (a source/output name) is appended in parens only when it is short
    and not already persona-shaped, so the label stays readable and never
    double-prefixes "An An …".
    """
    base = (
        _PERSONA_BY_CAPABILITY.get((capability_id or "").strip())
        or PERSONA_BY_OP.get((op_kind or "").strip().lower())
        or PERSONA_BY_ARCHETYPE.get((archetype or "").strip().lower())
        or DEFAULT_PERSONA
    )
    ctx = (context or "").strip()
    if ctx and not ctx.startswith("An ") and len(ctx) <= _MAX_CONTEXT:
        return f"{base} ({ctx})"
    return base


def agent_name_for(
    archetype: str | None = None,
    *,
    op_kind: str | None = None,
    capability_id: str | None = None,
    context: str | None = None,
    taken: set[str] | None = None,
) -> str:
    """Resolve a UNIQUE agent display name for ONE team, via the one persona SoT.

    Thin wrapper over :func:`resolve_persona` (the single resolver — NO second persona
    table) that additionally guarantees uniqueness WITHIN a team: the R-6 invariant
    ("one display_name ⇒ one teammate") applied per-composition. The composer (P2)
    keeps a running ``taken`` set and calls this once per agent; the SAME role appearing
    twice (e.g. two ``filter`` agents with no distinguishing ``context``) gets a
    deterministic numeric suffix ("An Lọc", "An Lọc 2") instead of a silent duplicate.

    ``taken`` is the accumulator of names already assigned in this team; the chosen name
    is ADDED to it before returning, so the next call sees it (pass the SAME set across a
    team's agents). Omit ``taken`` for a one-off resolution (a fresh set is used).

    Reuses the full :func:`resolve_persona` priority (capability → op → archetype →
    default) + its readable ``context`` suffix, so a domain's specific persona / a
    source-anchored label is preferred; the numeric suffix is only the last-resort
    disambiguator when the resolved base is still taken.
    """
    if taken is None:
        taken = set()
    base = resolve_persona(
        archetype, op_kind=op_kind, capability_id=capability_id, context=context
    )
    name = base
    n = 2
    while name in taken:
        name = f"{base} {n}"
        n += 1
    taken.add(name)
    return name


# ── Personal display-name layer (teams-wizard-coherence P6a) ───────────────────────
#
# WHY a SECOND naming tier on top of resolve_persona: naming every agent by its ROLE
# (resolve_persona → "An Đối Soát", "An Chuẩn Hoá") made two same-role agents COLLIDE
# (R-6 uniqueness) and lost the personal-teammate feel. P6a restores the LLM-style
# PERSONAL display name (An Hải, An Linh, …) but makes it CONSISTENT — deterministic,
# stable and unique per team (NO LLM call: a curated pool + a stable hash IS the
# consistency). The ROLE survives as the agent's ``archetype`` (the FE maps archetype →
# "Tổ" badge + lineage), so the role bridge is unchanged; only the display NAME moves
# from a role title to a personal name. ``resolve_persona`` stays the role-LABEL resolver
# (governance cards, the canonical R-6 maps) — it is no longer the agent display name.

#: Curated Vietnamese GIVEN-NAME pool (distinct given names, title-case, diacritics).
#: Joined with the "An " prefix to form a personal display name ("An Hải"). Order is part
#: of the deterministic mapping (a stable hash of the agent_id indexes into it), so it is
#: APPEND-only in spirit — reordering/removing a name re-maps existing agents (acceptable:
#: P6a authorizes wiping old role-named teams, no migration). Kept free of the role-title
#: words ``resolve_persona`` emits so a personal name never reads like a role.
GIVEN_NAMES: tuple[str, ...] = (
    "Hải", "Linh", "Phúc", "Bảo", "Trung", "Khoa", "Duyên", "Quang", "Thu", "Minh",
    "Nam", "Hà", "Vy", "Khánh", "Sơn", "Tú", "Nhi", "Trâm", "Phương", "Hương",
    "Lan", "Mai", "Cường", "Dũng", "Huy", "Kiên", "Lâm", "Long", "Nghĩa", "Phong",
    "Quân", "Tài", "Thành", "Tiến", "Tuấn", "Việt", "Yến", "Châu", "Giang", "Hoàng",
    "Khải", "Ngân", "Như", "Thảo", "Trí", "Uyên", "Vân", "Đạt",
)


def _stable_index(key: str, modulo: int) -> int:
    """A PROCESS-STABLE index in ``range(modulo)`` from a string key.

    Uses BLAKE2b (NOT Python's salted ``hash()`` — that varies per process via
    ``PYTHONHASHSEED``, which would break determinism + the "re-run twice equal"
    contract) so the SAME ``agent_id`` always maps to the SAME base name across runs,
    re-renders and re-proposes. ``modulo`` must be > 0."""
    digest = hashlib.blake2b(key.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % modulo


def assign_team_display_names(agent_specs: list[dict]) -> None:
    """Assign each agent a UNIQUE personal display name in place (P6a — the ONE place a
    composer turns its built ``agent_specs`` into personal teammates).

    For each spec, in list order, sets ``spec["name"] = "An " + GIVEN_NAMES[i]`` where the
    starting index ``i`` is the stable hash of the spec's ``agent_id`` modulo the pool size
    — so the SAME agent_id always resolves to the SAME name (deterministic, stable across
    re-render/re-propose). A name already taken by an EARLIER agent in THIS team is skipped
    (linear-probe the pool from the stable start) so two same-archetype agents get two
    DISTINCT names — ending the R-6 collision the role-title naming had. The agent's
    ``archetype`` (its role/Tổ) is left untouched.

    Idempotent shape: re-running over the same list re-derives the same names (each spec's
    name is recomputed from its agent_id, not from its prior name). A team LARGER than the
    pool deterministically suffixes the stable base name ("An Hải 2", …) so uniqueness still
    holds. Specs without an ``agent_id`` are skipped (defensive)."""
    if not agent_specs:
        return
    pool = GIVEN_NAMES
    n = len(pool)
    taken: set[str] = set()
    for spec in agent_specs:
        if not isinstance(spec, dict):
            continue
        agent_id = str(spec.get("agent_id") or "").strip()
        if not agent_id:
            continue
        start = _stable_index(agent_id, n)
        chosen: str | None = None
        # Linear-probe the pool from the stable start: the FIRST untaken "An <given>" wins,
        # so the base (no-collision) case is the agent_id's own hash slot and a collision
        # deterministically advances to the next free name (R-6 uniqueness within the team).
        for offset in range(n):
            candidate = f"An {pool[(start + offset) % n]}"
            if candidate not in taken:
                chosen = candidate
                break
        if chosen is None:
            # Team bigger than the pool — suffix the stable base name deterministically.
            base = f"An {pool[start]}"
            k = 2
            chosen = f"{base} {k}"
            while chosen in taken:
                k += 1
                chosen = f"{base} {k}"
        taken.add(chosen)
        spec["name"] = chosen


def archetype_persona_coverage_gaps() -> list[str]:
    """Op-bearing archetypes that LACK a :data:`PERSONA_BY_ARCHETYPE` entry (spec
    persona-inherits-archetype R-3). Empty list ⇒ every archetype that runs ≥1 op names
    a teammate, so the archetype tier of :func:`resolve_persona` never falls through to
    ``DEFAULT_PERSONA`` for an op agent that carries no ``op_kind``.

    ``ARCHETYPE_OP_FAMILY`` (``agent_types``) is the authoritative archetype→op-family
    table; an archetype with a NON-empty family must have a persona here. Non-op
    archetypes (empty family — approval/notify/sentinel/…) are exempt.

    The check is a callable (asserted in the test suite, not at import) on purpose: the
    ``agent_types`` package is import-order-sensitive in some harnesses, so resolving the
    coverage lazily avoids coupling this module's import to that ordering.
    """
    # noqa: PLC0415 — local import: agent_types does NOT import persona_registry, and a
    # lazy import keeps this module loadable independent of agent_types' init ordering.
    from services.runtime.agent_types import ARCHETYPE_OP_FAMILY

    return sorted(
        archetype
        for archetype, family in ARCHETYPE_OP_FAMILY.items()
        if family and archetype not in PERSONA_BY_ARCHETYPE
    )


__all__ = [
    "PERSONA_BY_OP",
    "PERSONA_BY_ARCHETYPE",
    "DEFAULT_PERSONA",
    "PersonaNameConflict",
    "register_persona",
    "persona_for_capability",
    "capability_for_persona",
    "resolve_persona",
    "agent_name_for",
    "GIVEN_NAMES",
    "assign_team_display_names",
    "canonical_persona_conflicts",
    "archetype_persona_coverage_gaps",
]
