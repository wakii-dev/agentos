"""Legacy composite-role → (domain, skill_type) map (role-parameterization P0,
spec ``docs/specs/role-parameterization.html`` §D-6 — approved 2026-06-10).

THE ONLY PLACE (outside tests and the realm artifacts) where composite
``<domain>.<skill_type>`` role literals are allowed to live once the migration
completes (enforced by the R-11 lint gate at P3). Everything else must speak
either permission keys or (domain, skill_type) pairs.

The map is deliberately a SUPERSET of ``auth.VALID_ROLES``: it also carries
roles that exist on other branches / future packs (e.g. ``ecommerce.*`` while
this branch predates that pack) so the dual-read translation never depends on
which branch the code shipped from. A completeness test asserts
``VALID_ROLES − GLOBAL_ROLES ⊆ LEGACY_ROLE_MAP``.

Decisions (user-approved 2026-06-10):
  * Q-2: ``builder.tax`` → ``(finance, builder)`` (tax_reconciliation is a thin
    finance sub-domain; every builder.tax user works finance).
  * Q-3: ``workflow.publish`` is a permission wearing a role costume — users
    carrying ONLY it translate to ``(general, builder)``; the capability itself
    is the ``builder.publish`` permission key.

Removed at P4 together with the dual-read path.
"""
from __future__ import annotations

from services.runtime._engine_stub import EngineRemovedClass
GLOBAL_ROLES = EngineRemovedClass
ROLE_SKILL_TYPES = EngineRemovedClass

# composite role → (domain_id, skill_type)
LEGACY_ROLE_MAP: dict[str, tuple[str, str] | None] = {
    # finance — "tax_lead" is a domain-flavoured lead, NOT a distinct skill_type.
    "finance.tax_lead": ("finance", "lead"),
    "finance.operator": ("finance", "operator"),
    "finance.approver": ("finance", "approver"),
    "finance.auditor": ("finance", "auditor"),
    # bank_ops operates the bank_reconciliation sub-domain.
    "finance.bank_ops": ("bank_reconciliation", "operator"),
    # hr / legal / ecommerce — straight decomposition.
    "hr.lead": ("hr", "lead"),
    "hr.operator": ("hr", "operator"),
    "hr.approver": ("hr", "approver"),
    "hr.auditor": ("hr", "auditor"),
    "legal.lead": ("legal", "lead"),
    "legal.operator": ("legal", "operator"),
    "legal.approver": ("legal", "approver"),
    "legal.auditor": ("legal", "auditor"),
    "ecommerce.lead": ("ecommerce", "lead"),
    "ecommerce.operator": ("ecommerce", "operator"),
    "ecommerce.approver": ("ecommerce", "approver"),
    "ecommerce.auditor": ("ecommerce", "auditor"),
    # marketing (W6 pack) — content roles decompose onto the 5 base skill_types:
    # editor + planner are operator-rank content workers; publisher is the approver
    # that gates the risky_action publish (An Đăng Bài); analyst is read-only (auditor).
    "marketing.lead": ("marketing", "lead"),
    "marketing.editor": ("marketing", "operator"),
    "marketing.planner": ("marketing", "operator"),
    "marketing.publisher": ("marketing", "approver"),
    "marketing.analyst": ("marketing", "auditor"),
    "marketing.approver": ("marketing", "approver"),  # MKT-03 approvals (#2209)
    # ams (spec approver-executor-split D-5) — straight decomposition.
    "ams.lead": ("ams", "lead"),
    "ams.operator": ("ams", "operator"),
    "ams.approver": ("ams", "approver"),
    "ams.auditor": ("ams", "auditor"),
    # KB lifecycle levels (spec kb-doc-faq-lifecycle D-3/D-5): department-agnostic, so
    # they decompose onto a ``kb`` domain; the department a holder acts for comes
    # from the identity token (ADR-0097), not from the role.
    "kb.author": ("kb", "operator"),
    "kb.lead": ("kb", "lead"),
    # builders (Q-2): authoring rank scoped to finance.
    # ⚠ DELIBERATELY LOSSY (user-approved): builder.finance and builder.tax are
    # INDISTINGUISHABLE in the parameterized model. An admin matrix override
    # that grants exactly ONE of them widens to the other once the cutover flag
    # flips (the shadow metric surfaces this pre-cutover; the R-11 lint at P3
    # must flag override rows that split this pair).
    "builder.finance": ("finance", "builder"),
    "builder.tax": ("finance", "builder"),
    # Q-3: publish-only users translate to a general-domain builder.
    "workflow.publish": ("general", "builder"),
    # platform.admin is GLOBAL — deliberately NOT in this map (see GLOBAL_ROLES).
    # tenant.member is IMPLICIT (server-derived baseline, spec
    # v3-identity-access-layer D-3): it carries NO (domain, skill_type) scope — a
    # tenant member is not an operator of any domain. ``None`` = covered (the
    # completeness guard is satisfied) but grants nothing in the parameterized model.
    "tenant.member": None,
}


def to_domain_skill_type(composite_role: str) -> tuple[str, str] | None:
    """Translate one legacy composite role; ``None`` for global/implicit/unknown roles."""
    return LEGACY_ROLE_MAP.get(composite_role)


def virtual_assignments(roles: list[str]) -> set[tuple[str, str]]:
    """The (domain, skill_type) pairs a legacy JWT implies — used by the dual-read
    evaluator so a token-only user (no DB assignment rows yet) gets EXACTLY the
    scope their composite roles always meant. Global roles contribute nothing
    here (they are checked separately)."""
    out: set[tuple[str, str]] = set()
    for role in roles:
        pair = LEGACY_ROLE_MAP.get(role)
        if pair is not None:
            out.add(pair)
    return out


def _assert_map_valid() -> None:
    """Fail on import if the map speaks an unknown skill_type or shadows a global
    role — same fail-on-boot posture as the permission registry."""
    if isinstance(ROLE_SKILL_TYPES, type) or isinstance(GLOBAL_ROLES, type):
        return  # engine stubbed (donor skeleton): registries absent, nothing to validate
    bad: list[str] = []
    for role, pair in LEGACY_ROLE_MAP.items():
        if pair is None:  # implicit role: covered, no parameterized grant
            continue
        domain, skill_type = pair
        if skill_type not in ROLE_SKILL_TYPES:
            bad.append(f"{role}: unknown skill_type {skill_type!r}")
        if not domain:
            bad.append(f"{role}: empty domain")
        if role in GLOBAL_ROLES:
            bad.append(f"{role}: global role must not be mapped")
    if bad:
        raise ValueError("legacy_role_map invalid: " + "; ".join(bad))


_assert_map_valid()
