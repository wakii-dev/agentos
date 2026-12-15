"""Feature-flag registry (admin-tenant-feature-flags R-1).

A whitelist of admin-toggleable, per-tenant boolean feature flags. Each flag is a
``FlagDef`` carrying its ``tenant_config`` key, i18n keys for the FE label /
description, and a ``default_resolver`` that returns the effective value when no
per-tenant override is set (env global → Settings default).

The first flag is ``validation.strict_output_schema`` (Item B): whether the
spec-DAG validator enforces typed cross-worker contracts at activate time. Its
default resolver delegates to ``config.strict_output_schema()`` (env → Settings),
so the registry stays the single source of the flag's metadata while config.py
remains the single source of the resolution chain.

Adding a future flag is a one-line ``FlagDef(...)`` append. The route layer calls
``get_flag`` to validate a ``flag_key`` before any write — an unknown key is
rejected (route → 400), so arbitrary ``tenant_config`` keys can never be written
through the admin flags surface.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class FlagDef:
    """One admin-toggleable boolean feature flag.

    * ``key`` — the ``tenant_config`` key the override is stored under (also the
      stable identifier the FE and API exchange).
    * ``label_i18n_key`` / ``description_i18n_key`` — FE i18n message ids.
    * ``default_resolver`` — returns the effective boolean when no per-tenant
      override exists (resolves env → Settings via config.py).
    * ``risk`` — optional risk marker. ``"live_action"`` flags gate a REAL,
      irreversible external side effect (e.g. a live tax-portal submission); the
      FE renders a prominent warning + extra confirmation before enabling them,
      and every toggle is audited (config-sot P3, decision §6.4).
    * ``security_sensitive`` — True for flags whose override can weaken a
      PII/security control (e.g. disabling redaction). The FE surfaces a caution
      so an admin understands the override is audited and never silent.
    """

    key: str
    label_i18n_key: str
    description_i18n_key: str
    default_resolver: Callable[[], bool]
    # Returns "env" or "default" — which non-tenant layer supplied the effective
    # value when no per-tenant override is set (drives the FE source badge).
    default_source_resolver: Callable[[], str]
    # Risk marker exposed to the FE (None | "live_action"). Drives a warning
    # badge + confirmation on the admin Settings page for high-risk flags.
    risk: str | None = None
    # True iff a per-tenant override can weaken a PII/security control.
    security_sensitive: bool = False


# ── Default / source resolvers ───────────────────────────────────────────────
# Each flag's effective non-tenant value (env → Settings) AND which layer
# supplied it live in config.py — the single env owner. These thin wrappers
# lazy-import config.py so this module stays import-light (no config / Settings
# construction at import time) and so admin_flags never imports a DB layer.

def _strict_output_schema_source() -> str:
    from services.api.config import strict_output_schema_source

    return strict_output_schema_source()


def _strict_output_schema_default() -> bool:
    # Lazy import keeps this module import-light and avoids any import-time
    # coupling to config.py / Settings construction.
    from services.api.config import strict_output_schema

    return strict_output_schema()


def _cross_domain_enabled_default() -> bool:
    from services.api.config import cross_domain_enabled

    return cross_domain_enabled()


def _price_crawler_live_default() -> bool:
    from services.api.config import price_crawler_live

    return price_crawler_live()


def _price_crawler_live_source() -> str:
    from services.api.config import price_crawler_live_source

    return price_crawler_live_source()


def _social_publish_live_default() -> bool:
    from services.api.config import social_publish_live

    return social_publish_live()


def _social_publish_live_source() -> str:
    from services.api.config import social_publish_live_source

    return social_publish_live_source()


def _cross_domain_enabled_source() -> str:
    from services.api.config import cross_domain_enabled_source

    return cross_domain_enabled_source()


def _frtai_resubmit_live_default() -> bool:
    from services.api.config import frtai_resubmit_live

    return frtai_resubmit_live()


def _frtai_resubmit_live_source() -> str:
    from services.api.config import frtai_resubmit_live_source

    return frtai_resubmit_live_source()


def _frtai_cancel_live_default() -> bool:
    from services.api.config import frtai_cancel_live

    return frtai_cancel_live()


def _frtai_cancel_live_source() -> str:
    from services.api.config import frtai_cancel_live_source

    return frtai_cancel_live_source()


def _redaction_enabled_default() -> bool:
    from services.api.config import redaction_enabled

    return redaction_enabled()


def _redaction_enabled_source() -> str:
    from services.api.config import redaction_enabled_source

    return redaction_enabled_source()


def _redaction_strict_default() -> bool:
    from services.api.config import redaction_strict

    return redaction_strict()


def _redaction_strict_source() -> str:
    from services.api.config import redaction_strict_source

    return redaction_strict_source()


def _memory_runtime_enabled_default() -> bool:
    from services.api.config import get_memory_runtime_enabled

    return get_memory_runtime_enabled()


def _memory_runtime_enabled_source() -> str:
    from services.api.config import memory_runtime_enabled_source

    return memory_runtime_enabled_source()


def _fptchat_enabled_default() -> bool:
    from services.api.config import fptchat_enabled

    return fptchat_enabled()


def _fptchat_enabled_source() -> str:
    from services.api.config import fptchat_enabled_source

    return fptchat_enabled_source()


def _ff_rerun_skill_default() -> bool:
    from services.api.config import ff_rerun_skill_enabled

    return ff_rerun_skill_enabled()


def _ff_rerun_skill_source() -> str:
    from services.api.config import ff_rerun_skill_source

    return ff_rerun_skill_source()


def _ai_synthetic_only_default() -> bool:
    from services.api.config import ai_synthetic_only

    return ai_synthetic_only()


def _ai_synthetic_only_source() -> str:
    from services.api.config import ai_synthetic_only_source

    return ai_synthetic_only_source()


def _intake_mask_open_default() -> bool:
    from services.api.config import intake_mask_open

    return intake_mask_open()


def _intake_mask_open_source() -> str:
    from services.api.config import intake_mask_open_source

    return intake_mask_open_source()


def _intake_from_example_default() -> bool:
    from services.api.config_flags import intake_from_example_enabled

    return intake_from_example_enabled()


def _intake_from_example_source() -> str:
    from services.api.config_flags import intake_from_example_source

    return intake_from_example_source()


def _kb_faq_autogen_default() -> bool:
    from services.api.config_flags_extra import kb_faq_autogen_enabled

    return kb_faq_autogen_enabled()


def _kb_faq_autogen_source() -> str:
    from services.api.config_flags_extra import kb_faq_autogen_source

    return kb_faq_autogen_source()


def _off_default() -> bool:
    # Opt-in flags with no env/Settings backing (resolved purely from the per-tenant
    # tenant_config override) → the no-override default is OFF.
    return False


def _on_default() -> bool:
    # Opt-OUT flags with no env/Settings backing: the no-override default is ON
    # (a per-tenant tenant_config override can still flip a tenant OFF).
    return True


def _tenant_default_source() -> str:
    return "default"


# Whitelist of supported flags. Order here is the order the admin UI lists them.
FEATURE_FLAGS: list[FlagDef] = [
    FlagDef(
        key="validation.strict_output_schema",
        label_i18n_key="admin.flags.strict_output_schema",
        description_i18n_key="admin.flags.strict_output_schema.desc",
        default_resolver=_strict_output_schema_default,
        default_source_resolver=_strict_output_schema_source,
    ),
    # D1 (orchestration board P1-5): the cross-domain enterprise-orchestration route
    # is an L5/Cấp-5 capability. DEFAULT OFF (fail-closed) — while OFF the route is
    # dark (404) so the orchestrator can never fabricate 'succeeded' accountability
    # rows. ``security_sensitive`` so the FE warns that enabling it opts the tenant
    # into a high-privilege cross-domain surface (every toggle is audited).
    FlagDef(
        key="orchestration.cross_domain_enabled",
        label_i18n_key="admin.flags.cross_domain_enabled",
        description_i18n_key="admin.flags.cross_domain_enabled.desc",
        default_resolver=_cross_domain_enabled_default,
        default_source_resolver=_cross_domain_enabled_source,
        security_sensitive=True,
    ),
    # ── frtai live-action flags (config-sot P3) — GUARDED ────────────────────
    # These gate a REAL submission/cancellation on the tax portal. Marked
    # ``risk="live_action"`` so the FE shows a prominent warning + confirmation,
    # and every toggle (the PUT) is audited.
    FlagDef(
        key="frtai.resubmit_live",
        label_i18n_key="admin.flags.frtai_resubmit_live",
        description_i18n_key="admin.flags.frtai_resubmit_live.desc",
        default_resolver=_frtai_resubmit_live_default,
        default_source_resolver=_frtai_resubmit_live_source,
        risk="live_action",
    ),
    FlagDef(
        key="frtai.cancel_live",
        label_i18n_key="admin.flags.frtai_cancel_live",
        description_i18n_key="admin.flags.frtai_cancel_live.desc",
        default_resolver=_frtai_cancel_live_default,
        default_source_resolver=_frtai_cancel_live_source,
        risk="live_action",
    ),
    # ── redaction flags (config-sot P3) — SECURITY-SENSITIVE ─────────────────
    # ``redaction.enabled`` defaults TRUE (PII is masked to the LLM). A per-tenant
    # override that DISABLES masking is security-sensitive: it is audited (the PUT
    # audits) and the FE warns. The env/Settings default acts as a floor for the
    # no-override path.
    FlagDef(
        key="redaction.enabled",
        label_i18n_key="admin.flags.redaction_enabled",
        description_i18n_key="admin.flags.redaction_enabled.desc",
        default_resolver=_redaction_enabled_default,
        default_source_resolver=_redaction_enabled_source,
        security_sensitive=True,
    ),
    FlagDef(
        key="redaction.strict",
        label_i18n_key="admin.flags.redaction_strict",
        description_i18n_key="admin.flags.redaction_strict.desc",
        default_resolver=_redaction_strict_default,
        default_source_resolver=_redaction_strict_source,
        security_sensitive=True,
    ),
    # ── operational flags (config-sot P3) ────────────────────────────────────
    FlagDef(
        key="memory.runtime_enabled",
        label_i18n_key="admin.flags.memory_runtime_enabled",
        description_i18n_key="admin.flags.memory_runtime_enabled.desc",
        default_resolver=_memory_runtime_enabled_default,
        default_source_resolver=_memory_runtime_enabled_source,
    ),
    FlagDef(
        key="integrations.fptchat_enabled",
        label_i18n_key="admin.flags.fptchat_enabled",
        description_i18n_key="admin.flags.fptchat_enabled.desc",
        default_resolver=_fptchat_enabled_default,
        default_source_resolver=_fptchat_enabled_source,
    ),
    FlagDef(
        key="ff.rerun_worker",
        label_i18n_key="admin.flags.rerun_worker",
        description_i18n_key="admin.flags.rerun_worker.desc",
        default_resolver=_ff_rerun_skill_default,
        default_source_resolver=_ff_rerun_skill_source,
    ),
    FlagDef(
        key="ai.synthetic_only",
        label_i18n_key="admin.flags.ai_synthetic_only",
        description_i18n_key="admin.flags.ai_synthetic_only.desc",
        default_resolver=_ai_synthetic_only_default,
        default_source_resolver=_ai_synthetic_only_source,
        security_sensitive=True,
    ),
    # W5 T-5.1: switches ``fetch_competitor_prices`` from the deterministic MOCK
    # adapter to the REAL HTTP crawler. DEFAULT OFF (fail-closed). Marked
    # ``risk="live_action"`` — enabling it starts real external crawls of
    # competitor sites (ToS/legal exposure gated by the per-host allowlist), so
    # the FE warns + confirms and every toggle is audited.
    FlagDef(
        key="price.crawler_live",
        label_i18n_key="admin.flags.price_crawler_live",
        description_i18n_key="admin.flags.price_crawler_live.desc",
        default_resolver=_price_crawler_live_default,
        default_source_resolver=_price_crawler_live_source,
        risk="live_action",
    ),
    # W6 T-6.1: switches ``An Đăng Bài`` (publish.post) from the deterministic MOCK
    # sandbox adapter to the REAL FB/Zalo publisher. DEFAULT OFF (fail-closed).
    # Marked ``risk="live_action"`` — enabling it publishes real posts to live
    # social pages using the FRT-owned page token (OQ-2), so the FE warns + confirms
    # and every toggle is audited.
    FlagDef(
        key="social.publish_live",
        label_i18n_key="admin.flags.social_publish_live",
        description_i18n_key="admin.flags.social_publish_live.desc",
        default_resolver=_social_publish_live_default,
        default_source_resolver=_social_publish_live_source,
        risk="live_action",
    ),
    # ── teams/new structured-intake ("Cổng vào") flags ───────────────────────────
    # ``intake.structured`` lights up the structured Intake Mapping Layer (the
    # extract→map→build front door). It now DEFAULTS ON (opt-out): the structured
    # front door is the standard teams/new experience; a per-tenant override can still
    # flip a tenant OFF back to the legacy wizard. ``teams.publish_gate`` (below)
    # requires a real Mode-B trial green before a team can be published and stays
    # DEFAULT OFF, opt-in. Both resolve purely from the per-tenant override (no env
    # backing) — see ``services.api._intake_routes_helpers._intake_structured_enabled``.
    FlagDef(
        key="intake.structured",
        label_i18n_key="admin.flags.intake_structured",
        description_i18n_key="admin.flags.intake_structured.desc",
        default_resolver=_on_default,
        default_source_resolver=_tenant_default_source,
    ),
    FlagDef(
        key="teams.publish_gate",
        label_i18n_key="admin.flags.publish_gate",
        description_i18n_key="admin.flags.publish_gate.desc",
        default_resolver=_off_default,
        default_source_resolver=_tenant_default_source,
    ),
    # R-08: relax the identity redaction on the intake-EXTRACTION path (BRD → LLM)
    # so functional identifiers (account numbers, sender emails, usernames, join
    # keys) reach the extractor INTACT — masking them corrupts the mapping. DEFAULT
    # OFF = current masked/safe behavior. ``security_sensitive`` because a per-tenant
    # override WEAKENS a PII control: it is audited (the PUT audits) and the FE warns.
    # Scope is the intake-extraction redaction only; the DATA → dry-run path is local
    # pandas (no LLM), and passwords/OTP are never in prose (vault) regardless.
    FlagDef(
        key="intake.mask_open",
        label_i18n_key="admin.flags.intake_mask_open",
        description_i18n_key="admin.flags.intake_mask_open.desc",
        default_resolver=_intake_mask_open_default,
        default_source_resolver=_intake_mask_open_source,
        security_sensitive=True,
    ),
    # Portal-v2 SETUP-from-data (TD-0221): the ``infer_intake_from_example`` engine.
    # DEFAULT OFF (opt-in); ``config_flags.intake_from_example_enabled`` already reads
    # the per-tenant override — registering it here is what lets the audited admin PUT
    # set it (an unregistered key is refused, so the resolver's override was unreachable).
    FlagDef(
        key="intake.from_example",
        label_i18n_key="admin.flags.intake_from_example",
        description_i18n_key="admin.flags.intake_from_example.desc",
        default_resolver=_intake_from_example_default,
        default_source_resolver=_intake_from_example_source,
    ),
    # spec mcp-enablement R-13: "Tự duyệt các lần sau" for a form submit on a
    # person's machine. DEFAULT ON (opt-out, B 2026-10-21); an admin turns it OFF per
    # tenant — then no standing approval is honoured or created and every submit asks
    # (``devices/write_approvals_store.standing_enabled``). The PUT audits every toggle.
    FlagDef(
        key="devices.standing_approval_enabled",
        label_i18n_key="admin.flags.devices_standing_approval_enabled",
        description_i18n_key="admin.flags.devices_standing_approval_enabled.desc",
        default_resolver=_on_default,
        default_source_resolver=_tenant_default_source,
    ),
    # spec teach-compose-v2 R-14 / D-13: NEW teach sessions of the tenant compose with
    # the Process-IR composer v2. DEFAULT OFF (opt-in, no env backing); a read error is
    # OFF. Only decides the version stamped at session creation
    # (``ai.process_ir.version.stamp_new_session``) — open sessions keep their version.
    FlagDef(
        key="teach.compose_v2",
        label_i18n_key="admin.flags.teach_compose_v2",
        description_i18n_key="admin.flags.teach_compose_v2.desc",
        default_resolver=_off_default,
        default_source_resolver=_tenant_default_source,
    ),
    # #3194: auto-derive + publish FAQ/facts when a KB document is uploaded
    # (``config_flags_extra.kb_faq_autogen_enabled``, read by ``activities/kb_derive`` and
    # ``routes_kb_ocr``). DEFAULT ON (env → True); an admin turns it OFF per tenant so FAQs
    # come only from the hybrid curation flow. The PUT audits every toggle.
    FlagDef(
        key="kb.faq_autogen",
        label_i18n_key="admin.flags.kb_faq_autogen",
        description_i18n_key="admin.flags.kb_faq_autogen.desc",
        default_resolver=_kb_faq_autogen_default,
        default_source_resolver=_kb_faq_autogen_source,
    ),
]

# O(1) lookup by key.
_FLAGS_BY_KEY: dict[str, FlagDef] = {f.key: f for f in FEATURE_FLAGS}


def get_flag(key: str) -> FlagDef | None:
    """Return the ``FlagDef`` for ``key``, or ``None`` if ``key`` is not in the
    registry. Callers MUST reject a ``None`` (unknown flag) before writing."""
    return _FLAGS_BY_KEY.get(key)


def is_known_flag(key: str) -> bool:
    """True iff ``key`` is a registered, writable feature flag."""
    return key in _FLAGS_BY_KEY


def parse_bool(value: str | None) -> bool:
    """Parse a ``tenant_config`` TEXT value into a bool. The column stores
    ``"true"``/``"false"`` strings, so anything case-insensitively equal to
    ``"true"`` (or ``"1"``) is True; everything else (incl. ``None``) is False."""
    if value is None:
        return False
    return value.strip().lower() in ("true", "1")


# Typed (non-boolean) settings live in ``admin_settings`` (500-LOC budget); re-exported
# here so the registry family has one import surface (kb-v2-port R-23).
from .admin_settings import (  # noqa: E402,F401
    SettingDef, SettingValueError, coerce_setting, parse_setting, serialize_setting,
)
