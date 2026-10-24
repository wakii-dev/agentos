"""DDL for ``capability_cards`` (spec capability-registry-orchestrator T-4b, R-1).

One schema path for the migration (``migrations/capability_cards.py``) and the tests,
the same split as ``tools/mcp_credentials_ddl.py``.

A card is the REVIEWED description the router reads for one label — not a second
capability table: the capability itself still comes from the source rows
(``workflows``/``workflow_versions``/``skills``/``mcp_server_tools``, see
:mod:`.registry`). One row per ``(tenant_id, label, card_version)``; versions are
append-only in content (a changed body is a NEW version, ``card_hash`` differs) and
only ``status`` / review columns move. Soft-delete = ``status='retired'`` (rules §5.3).

``version_hash`` is the hash of the capability version the card was generated from
(``workflow_versions.definition_hash`` of the running version). R-1: a published
workflow is covered only by an ``approved`` card whose ``version_hash`` equals the
running version's hash — a new version needs a new review.
"""
from __future__ import annotations

TABLE_CARDS = "capability_cards"

#: Review states. ``retired`` = superseded or rejected (kept for the audit trail).
CARD_STATUSES: tuple[str, ...] = ("draft", "approved", "retired")
#: Card kinds = the families of labels a router can choose (labels.KINDS + bare labels).
CARD_KINDS: tuple[str, ...] = (
    "workflow", "skill", "kb", "status", "teach", "smalltalk", "out_of_scope", "none",
)


def _in_list(values: tuple[str, ...]) -> str:
    """Code-owned identifiers only (DDL cannot be parameterised)."""
    return ", ".join("'" + v + "'" for v in values)


def statements() -> tuple[str, ...]:
    """Every statement, idempotent, in order."""
    # Imported here: ``migrations/__init__`` imports this module, so a top-level
    # import of a ``migrations`` submodule would be circular when cards_ddl loads first.
    from ..migrations._tenant_rls import tenant_rls_statements

    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_CARDS} (
            id            TEXT PRIMARY KEY,
            tenant_id     TEXT NOT NULL,
            label         TEXT NOT NULL,
            kind          TEXT NOT NULL
                CONSTRAINT chk_capability_cards_kind CHECK (kind IN ({_in_list(CARD_KINDS)})),
            card_version  INTEGER NOT NULL CONSTRAINT chk_capability_cards_version
                CHECK (card_version >= 1),
            card_hash     TEXT NOT NULL,
            version_ref   TEXT NOT NULL DEFAULT '',
            version_hash  TEXT NOT NULL DEFAULT '',
            body          JSONB NOT NULL,
            status        TEXT NOT NULL DEFAULT 'draft'
                CONSTRAINT chk_capability_cards_status
                CHECK (status IN ({_in_list(CARD_STATUSES)})),
            generated_by  TEXT NOT NULL DEFAULT '',
            approved_by   TEXT,
            approved_at   TIMESTAMPTZ,
            retired_reason TEXT,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_capability_cards_version UNIQUE (tenant_id, label, card_version)
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_capability_cards_tenant_status "
        f"ON {TABLE_CARDS} (tenant_id, status)",
        # At most ONE approved card per label: the router must never see two
        # descriptions of the same option.
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_capability_cards_one_approved "
        f"ON {TABLE_CARDS} (tenant_id, label) WHERE status = 'approved'",
        *tenant_rls_statements(TABLE_CARDS),
    )


__all__ = ["CARD_KINDS", "CARD_STATUSES", "TABLE_CARDS", "statements"]
