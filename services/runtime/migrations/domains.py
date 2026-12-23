"""Migration: domain / governance source-of-truth tables (config-sot P1, §3A).

Moves domain + governance config that was hardcoded / in-memory / file-based into
Postgres as the source of truth. Five tables (idempotent DDL + idempotent seed):

  * ``domains``                   — flat domain catalog with a ``vertical`` column
                                    (DomainRegistry + the inline tax/bank/revenue
                                    seed + the verticals finance/hr/cskh/general).
  * ``nist_profiles``             — per-vertical NIST AI RMF compliance profile
                                    (from ``nist_profile_loader._PROFILES``) + a
                                    ``nist_profiles_history`` append-on-edit table.
  * ``tenant_domains``            — which domains a tenant MAY use (declaration,
                                    NOT the security boundary — that stays the JWT
                                    chain claim). No seed: absence = may use any.
  * ``domain_redaction_policies`` — per-domain×feature PII redaction policy (from
                                    ``redactor.py`` / ``redactor_hr.py`` registries)
                                    + a ``domain_redaction_policies_history`` table.

SECURITY (spec §4.1 + decisions): ``tenant_domains`` is a *declaration* of which
domains a tenant may use, NOT the request→tenant binding (that remains the verified
JWT ``chain`` claim via ``auth.tenant_of``). Governance reads (NIST / redaction /
vertical) are fail-SAFE: a missing row falls back to the in-code seed / the
strictest ('general') profile — the seed here is the SAME data as the in-code
fallback constants, so behaviour is identical whether the read hits the DB or the
fallback.

Mirrors the ``tenants`` / ``multi_tenant`` migrations: one ``apply_postgres(conn)``
wired into ``migrations/__init__.apply``. All seed values mirror the authoritative
in-code constants; Vietnamese strings are i18n display labels (allowed in seed).
"""
from __future__ import annotations

import json

# ── Seed source (mirrors the authoritative in-code constants) ─────────────────
# Keep these aligned with:
#   - DomainRegistry registrations + routes_runs_cross_domain inline seed
#   - governance.vertical_detector._VERTICAL_KEYWORDS
#   - governance.nist_profile_loader._PROFILES
#   - ai.redactor.register_finance_policies + ai.redactor_hr.register_hr_policies

# Vertical detection keywords (from _VERTICAL_KEYWORDS). 'general' carries no
# keywords (it is the implicit fallback vertical).
_VERTICAL_KEYWORDS: dict[str, list[str]] = {
    "finance": ["tax", "bank", "reconciliation", "invoice", "payment",
                "loss_detection", "financial"],
    "hr": ["recruitment", "payroll", "performance_review", "onboarding",
           "employee", "hiring"],
    "cskh": ["complaint", "customer", "support", "inquiry", "satisfaction",
             "escalation", "cskh"],
}

# Flat domain catalog. A "vertical" row (finance/hr/cskh/general) carries the
# detection keywords; a "domain pack" row (tax/bank/revenue reconciliation)
# carries owner/approver roles for cross-domain RBAC. The ``vertical`` column ties
# a pack to its governing vertical (drives NIST profile + redaction lookups).
_DOMAIN_SEED: tuple[dict, ...] = (
    # ── Verticals (governing buckets; keywords power detect_vertical) ──────────
    {"slug": "finance", "name": "Tài chính", "vertical": "finance",
     "owner_role": "finance.tax_lead", "default_approver_role": "finance.approver",
     "status": "active", "template_ids": [], "keywords": _VERTICAL_KEYWORDS["finance"]},
    {"slug": "hr", "name": "Nhân sự", "vertical": "hr",
     "owner_role": "hr.lead", "default_approver_role": "hr.approver",
     "status": "active", "template_ids": [], "keywords": _VERTICAL_KEYWORDS["hr"]},
    {"slug": "cskh", "name": "Chăm sóc khách hàng", "vertical": "cskh",
     "owner_role": "platform.admin", "default_approver_role": "platform.admin",
     "status": "active", "template_ids": [], "keywords": _VERTICAL_KEYWORDS["cskh"]},
    {"slug": "general", "name": "Chung", "vertical": "general",
     "owner_role": "platform.admin", "default_approver_role": "platform.admin",
     "status": "active", "template_ids": [], "keywords": []},
    # ── Domain packs (cross-domain RBAC owner/approver roles) ──────────────────
    {"slug": "tax_reconciliation", "name": "Tax Reconciliation", "vertical": "finance",
     "owner_role": "finance.tax_lead", "default_approver_role": "finance.director",
     "status": "active", "template_ids": [], "keywords": []},
    {"slug": "bank_reconciliation", "name": "Bank Reconciliation", "vertical": "finance",
     "owner_role": "finance.bank_ops", "default_approver_role": "finance.director",
     "status": "active", "template_ids": [], "keywords": []},
    {"slug": "revenue_aggregation", "name": "Revenue Aggregation", "vertical": "finance",
     "owner_role": "finance.controller", "default_approver_role": "finance.director",
     "status": "active", "template_ids": [], "keywords": []},
)

# NIST profiles (mirror nist_profile_loader._PROFILES). Structured columns hold
# the enforced fields; ``extra`` holds the vertical-specific extras
# (bias_check_required / max_ai_turns / csat_minimum…). version starts at 1.
_NIST_SEED: tuple[dict, ...] = (
    {"vertical": "finance", "name": "NIST AI RMF — Finance",
     "mandatory_controls": ["human_approval_above_threshold", "audit_trail_immutable",
                            "accuracy_threshold_99_5", "data_retention_7_years",
                            "dual_agent_validation"],
     "delegation_max": "L3", "confidence_threshold": 0.995,
     "amount_threshold_vnd": 100_000_000, "extra": {}},
    {"vertical": "hr", "name": "NIST AI RMF — HR",
     "mandatory_controls": ["human_approval_all_decisions", "bias_monitoring_active",
                            "pii_redaction_enforced", "right_to_explanation",
                            "protected_attribute_exclusion"],
     "delegation_max": "L2", "confidence_threshold": 0.90,
     "amount_threshold_vnd": None, "extra": {"bias_check_required": True}},
    {"vertical": "cskh", "name": "NIST AI RMF — Customer Support",
     "mandatory_controls": ["transparency_disclosure", "human_escalation_guarantee",
                            "sentiment_detection_active", "max_ai_turns_before_human",
                            "csat_monitoring"],
     "delegation_max": "L3", "confidence_threshold": None,
     "amount_threshold_vnd": None, "extra": {"max_ai_turns": 2, "csat_minimum": 4.0}},
    {"vertical": "general", "name": "NIST AI RMF — General",
     "mandatory_controls": ["audit_trail", "human_escalation_available"],
     "delegation_max": "L4", "confidence_threshold": 0.80,
     "amount_threshold_vnd": None, "extra": {}},
)

# Per-domain×feature redaction policies (mirror register_finance_policies +
# register_hr_policies). ⚠ PII-critical: the seed IS the authoritative fallback.
_REDACTION_SEED: tuple[dict, ...] = (
    # Platform-owned policy for persisted period datasets. The UI selects columns;
    # this stable policy key drives fail-closed write/read enforcement.
    {"domain": "platform", "feature": "period_dataset", "mask_identity": True,
     "mask_sample_values": True, "preserve_deidentified_amounts": False, "extra": {}},
    # finance r1-r6
    {"domain": "finance", "feature": "r1_nl_to_dsl", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": False, "extra": {}},
    {"domain": "finance", "feature": "r2_sample", "mask_identity": True,
     "mask_sample_values": True, "preserve_deidentified_amounts": False, "extra": {}},
    {"domain": "finance", "feature": "r3_explain_validation", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": False, "extra": {}},
    {"domain": "finance", "feature": "r4_anomaly", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": True, "extra": {}},
    {"domain": "finance", "feature": "r5_summary", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": True, "extra": {}},
    {"domain": "finance", "feature": "r6_approval", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": True, "extra": {}},
    # hr r7-r12 + hr_full
    {"domain": "hr", "feature": "r7_salary_numeric", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": False, "extra": {}},
    {"domain": "hr", "feature": "r8_health_medical", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": False, "extra": {}},
    {"domain": "hr", "feature": "r9_contract_clauses", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": False, "extra": {}},
    {"domain": "hr", "feature": "r10_national_id", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": False, "extra": {}},
    {"domain": "hr", "feature": "r11_home_address", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": False, "extra": {}},
    {"domain": "hr", "feature": "r12_family_info", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": False, "extra": {}},
    {"domain": "hr", "feature": "hr_full", "mask_identity": True,
     "mask_sample_values": False, "preserve_deidentified_amounts": False, "extra": {}},
)


POSTGRES_DDL = [
    # ── domains (flat catalog + vertical column) ──────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS domains (
        slug                   TEXT PRIMARY KEY,
        name                   TEXT NOT NULL,
        vertical               TEXT NOT NULL DEFAULT 'general',
        owner_role             TEXT NOT NULL DEFAULT 'platform.admin',
        default_approver_role  TEXT NOT NULL DEFAULT 'platform.admin',
        status                 TEXT NOT NULL DEFAULT 'active'
                               CHECK (status IN ('active', 'inactive')),
        template_ids           JSONB NOT NULL DEFAULT '[]',
        keywords               JSONB NOT NULL DEFAULT '[]',
        created_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at             TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_domains_vertical ON domains(vertical)",
    "CREATE INDEX IF NOT EXISTS idx_domains_status ON domains(status)",
    # ── nist_profiles (+ history) ─────────────────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS nist_profiles (
        vertical             TEXT PRIMARY KEY,
        name                 TEXT NOT NULL,
        mandatory_controls   JSONB NOT NULL DEFAULT '[]',
        delegation_max       TEXT NOT NULL DEFAULT 'L4',
        confidence_threshold DOUBLE PRECISION,
        amount_threshold_vnd BIGINT,
        extra                JSONB NOT NULL DEFAULT '{}',
        version              INTEGER NOT NULL DEFAULT 1,
        updated_by           TEXT NOT NULL DEFAULT 'seed',
        updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS nist_profiles_history (
        id                   BIGSERIAL PRIMARY KEY,
        vertical             TEXT NOT NULL,
        name                 TEXT NOT NULL,
        mandatory_controls   JSONB NOT NULL DEFAULT '[]',
        delegation_max       TEXT NOT NULL DEFAULT 'L4',
        confidence_threshold DOUBLE PRECISION,
        amount_threshold_vnd BIGINT,
        extra                JSONB NOT NULL DEFAULT '{}',
        version              INTEGER NOT NULL,
        updated_by           TEXT NOT NULL DEFAULT '',
        updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_nist_history_vertical ON nist_profiles_history(vertical, version DESC)",
    # ── tenant_domains (declaration, NOT the security boundary) ────────────────
    """
    CREATE TABLE IF NOT EXISTS tenant_domains (
        id               BIGSERIAL PRIMARY KEY,
        tenant_id        TEXT NOT NULL,
        domain_id        TEXT NOT NULL REFERENCES domains(slug),
        enabled          BOOLEAN NOT NULL DEFAULT TRUE,
        default_vertical BOOLEAN NOT NULL DEFAULT FALSE,
        created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (tenant_id, domain_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_tenant_domains_tenant ON tenant_domains(tenant_id)",
    # ── domain_redaction_policies (+ history) ──────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS domain_redaction_policies (
        id                            BIGSERIAL PRIMARY KEY,
        domain                        TEXT NOT NULL,
        feature                       TEXT NOT NULL,
        mask_identity                 BOOLEAN NOT NULL DEFAULT TRUE,
        mask_sample_values            BOOLEAN NOT NULL DEFAULT FALSE,
        preserve_deidentified_amounts BOOLEAN NOT NULL DEFAULT FALSE,
        extra                         JSONB NOT NULL DEFAULT '{}',
        version                       INTEGER NOT NULL DEFAULT 1,
        updated_by                    TEXT NOT NULL DEFAULT 'seed',
        updated_at                    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (domain, feature)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS domain_redaction_policies_history (
        id                            BIGSERIAL PRIMARY KEY,
        domain                        TEXT NOT NULL,
        feature                       TEXT NOT NULL,
        mask_identity                 BOOLEAN NOT NULL,
        mask_sample_values            BOOLEAN NOT NULL,
        preserve_deidentified_amounts BOOLEAN NOT NULL,
        extra                         JSONB NOT NULL DEFAULT '{}',
        version                       INTEGER NOT NULL,
        updated_by                    TEXT NOT NULL DEFAULT '',
        updated_at                    TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_redaction_history_key "
    "ON domain_redaction_policies_history(domain, feature, version DESC)",
]


def _seed(conn) -> None:
    """Idempotent seed of all five tables from the in-code constants. Uses
    ON CONFLICT DO NOTHING so re-runs (and admin edits) are never clobbered."""
    from psycopg.types.json import Json
    with conn.cursor() as cur:
        for d in _DOMAIN_SEED:
            cur.execute(
                "INSERT INTO domains "
                "(slug, name, vertical, owner_role, default_approver_role, status, "
                " template_ids, keywords) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (slug) DO NOTHING",
                (d["slug"], d["name"], d["vertical"], d["owner_role"],
                 d["default_approver_role"], d["status"],
                 Json(d["template_ids"]), Json(d["keywords"])),
            )
        for p in _NIST_SEED:
            cur.execute(
                "INSERT INTO nist_profiles "
                "(vertical, name, mandatory_controls, delegation_max, "
                " confidence_threshold, amount_threshold_vnd, extra, version, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, 1, 'seed') "
                "ON CONFLICT (vertical) DO NOTHING",
                (p["vertical"], p["name"], Json(p["mandatory_controls"]),
                 p["delegation_max"], p["confidence_threshold"],
                 p["amount_threshold_vnd"], Json(p["extra"])),
            )
        for r in _REDACTION_SEED:
            cur.execute(
                "INSERT INTO domain_redaction_policies "
                "(domain, feature, mask_identity, mask_sample_values, "
                " preserve_deidentified_amounts, extra, version, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, 1, 'seed') "
                "ON CONFLICT (domain, feature) DO NOTHING",
                (r["domain"], r["feature"], bool(r["mask_identity"]),
                 bool(r["mask_sample_values"]),
                 bool(r["preserve_deidentified_amounts"]), Json(r["extra"])),
            )
    conn.commit()


def apply_postgres(conn) -> None:
    """Apply the domain SoT DDL + seed. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
    _seed(conn)


# Re-export the seed constants in a JSON-safe form so the in-memory stores can
# present identical seed data without re-declaring it (single source of seed).
def seed_domains() -> list[dict]:
    return [json.loads(json.dumps(d)) for d in _DOMAIN_SEED]


def seed_nist() -> list[dict]:
    return [json.loads(json.dumps(p)) for p in _NIST_SEED]


def seed_redaction() -> list[dict]:
    return [json.loads(json.dumps(r)) for r in _REDACTION_SEED]
