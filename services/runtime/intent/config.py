"""Intent Gateway thresholds — per-tenant Settings, never module constants.

SDD ch.3.3 requires every T0/T1 threshold to live in ``tenant_config`` (dotted
keys, like ``bottleneck.*``) so a tenant can retune without a redeploy. The v2
router hard-coded them as module constants (``kb_answer_router.TAU_INTENT`` et
al.), which is why a threshold change needed a release.

This module is the ONE place that reads them. It is an allowlisted config module
(``scripts/lint-guardrails.sh::is_config_file`` matches ``*config.py``), so the
raw-env / scattered-tunable guardrail (§6.3) is satisfied here and nowhere else
in :mod:`services.runtime.intent`.

Defaults are the values MEASURED today on the v2 router (2026-10-09/-12, see the
comments in ``kb_answer_router.decide_intent``) — not round numbers picked now.

``load()`` reads on EVERY turn: a Settings change must take effect on the next
turn, so there is deliberately no module-level cache (test (f) in SDD 3.10).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

logger = logging.getLogger("agentos.runtime.intent.config")

# The per-tenant tunable readers live in `services.api.config_tunables`; they are
# imported LAZILY inside the functions below. `services.api.config` imports that
# module late to break its own cycle, so a module-level import here makes
# `import services.runtime.intent` the entry point of that cycle and fails.
# Reusing them (instead of re-deriving the `tenant_config` → float/int coercion)
# keeps one reader for tunables (§6.4 DRY); promoting them to public names is
# INTEGRATION REQUEST IR-6 in the handoff.

#: Dotted Settings keys (SDD 3.3). Kept as constants so the test suite and the
#: eval runner can assert the exact key names a tenant admin has to set.
KEY_TAU_ROUTE = "intent.tau_route"
KEY_TAU_SHORT_CIRCUIT = "intent.tau_short_circuit"
KEY_MARGIN_CLARIFY = "intent.margin_clarify"
KEY_TOP_K = "intent.top_k"
KEY_T1_MIN_PROB = "intent.t1_min_prob"
#: Stage-B confidence below which the turn is NOT clarified among the shortlist but
#: treated as "none of these" (KB for a question, a clarify card otherwise) — the
#: lower edge of the middle band (spec capability-registry-orchestrator R-6b).
KEY_T1_CLARIFY_FLOOR = "intent.t1_clarify_floor"
#: How far an EFFECTFUL label (workflow:/skill:/action: — anything that starts a run)
#: must beat the best NON-effectful candidate (KB scope, end-turn, status, teach) on the
#: balanced score to route; closer ⇒ a clarify showing both (a false run costs more than a
#: question; orchestrator decision 2026-10-24 on R2b OQ-R2b-1). Measured on the same
#: balanced score as ``margin_clarify``, hence the same default.
KEY_EFFECTFUL_MARGIN = "intent.effectful_margin"
KEY_T1_TEMPERATURE_CHOICE = "intent.t1_temperature.choice"
KEY_T1_TEMPERATURE_NOUL = "intent.t1_temperature.noul"
KEY_LEARN_FROM_CONFIRMED = "intent.learn_from_confirmed"
#: Which text of an approved capability card the decision tier reads (spec T-19b):
#: ``vi`` | ``en`` | ``bilingual`` (= ``capabilities.card_render.LANGUAGE_MODES``).
KEY_CARD_LANGUAGE_MODE = "intent.card_language_mode"
#: Tenant switch for Stage B (spec R-11, T-21): the decision model is consulted only when
#: BOTH the platform tier is deployed (``LLM_DECISION_ENABLED``) AND this key is on.
#: Default OFF — it is turned on per tenant only after a candidate passed the bake-off
#: selection gate (ADR-0094); off ⇒ Stage A + clarify decides alone (R-0).
KEY_DECISION_ENABLED = "intent.decision_enabled"
#: Tenant switch for IR-7 (spec R-9, T-11): a light-tier proposal for string/enum/number
#: slots the deterministic pass left empty, schema-checked and grounded in the turn.
#: Default OFF: deterministic filling + asking needs no model.
KEY_SLOT_MODEL_FILL = "intent.slot_model_fill"
#: Hosts a pasted link may come from for a slot to be read out of it (spec
#: access-request-chat-self-service R-4): ``intent.derive_hosts.<name>`` = comma/space
#: separated host names (``host`` or ``host:port``), where ``<name>`` is the
#: ``x-agentos-derive.from_url.hosts_config`` of the input. Unset ⇒ NO host is allowed
#: (nothing is derived — fail-closed: a link from an undeclared host is never read).
KEY_DERIVE_HOSTS_PREFIX = "intent.derive_hosts."
#: The workflow a chat turn that is ONLY a ticket key / ticket link is proposed to (#2201,
#: spec ams-use-case-contract R-8): a workflow id of the tenant. Unset ⇒ the feature is OFF
#: (logged once per tenant) and such a turn routes like any other.
KEY_TICKET_INTAKE_WORKFLOW = "intent.ticket_intake_workflow"

#: Defaults = today's measured values on the v2 closed-label router.
DEFAULT_TAU_ROUTE = 0.82
DEFAULT_TAU_SHORT_CIRCUIT = 0.88
DEFAULT_MARGIN_CLARIFY = 0.02
DEFAULT_EFFECTFUL_MARGIN = 0.02
DEFAULT_TOP_K = 5
DEFAULT_T1_MIN_PROB = 0.70
#: Not measured yet (Stage 3 bake-off fits it with the temperature); 0.40 keeps the
#: middle band wide so the default asks rather than guesses.
DEFAULT_T1_CLARIFY_FLOOR = 0.40
DEFAULT_T1_TEMPERATURE = 1.0
DEFAULT_LEARN_FROM_CONFIRMED = True
#: Vietnamese until the bake-off (T-20) picks a mode; every approved card has VI text.
DEFAULT_CARD_LANGUAGE_MODE = "vi"
DEFAULT_DECISION_ENABLED = False
DEFAULT_SLOT_MODEL_FILL = False

#: ``top_k`` bounds the number of candidates handed to T1 as 1-token symbols, so
#: it cannot exceed the symbol alphabet (see :data:`services.runtime.intent.
#: decision.SYMBOLS`) nor collapse to a single option (nothing to choose).
MIN_TOP_K = 2
MAX_TOP_K = 8


def _readers() -> tuple:
    """``(_tenant_float, _tenant_int, _tenant_config_value)`` — lazy (see above).

    ``services.api.config`` is imported FIRST on purpose: it and
    ``config_tunables`` import each other (the latter is re-exported from the
    former), so entering that pair through ``config_tunables`` raises
    ``ImportError: partially initialized module``. Priming the package-level
    module makes the direction deterministic regardless of who imports us.
    """
    import services.api.config  # noqa: F401  (prime the cycle — see docstring)
    from services.api.config_tunables import (
        _tenant_config_value, _tenant_float, _tenant_int,
    )

    return _tenant_float, _tenant_int, _tenant_config_value


def _tenant_bool(key: str, tenant_id: str | None, default: bool) -> bool:
    """Per-tenant boolean tunable. Anything other than a recognised literal
    falls through to ``default`` (never raises into a user turn)."""
    text = _tenant_text(key, tenant_id)
    if text is None:
        return default
    lowered = text.strip().lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("0", "false", "no", "off"):
        return False
    return default


def _tenant_text(key: str, tenant_id: str | None) -> str | None:
    """Raw string for ``key``, or ``None`` when unset / store unavailable."""
    if not tenant_id:
        return None
    _, _, read_value = _readers()
    return read_value(key, tenant_id)


def card_language_modes() -> tuple[str, ...]:
    """The renderer's modes (one list: ``capabilities.card_render.LANGUAGE_MODES``)."""
    from services.runtime.capabilities.card_render import LANGUAGE_MODES

    return LANGUAGE_MODES


def _tenant_card_language_mode(tenant_id: str | None) -> str:
    """The tenant's mode; a stored value that is not a mode is refused LOUDLY (ERROR log
    + ``agentos_intent_errors_total{stage="config"}``) and the default applies — a
    typo must not silently switch the decision prompt's language."""
    text = _tenant_text(KEY_CARD_LANGUAGE_MODE, tenant_id)
    if text is None:
        return DEFAULT_CARD_LANGUAGE_MODE
    mode = text.strip().lower()
    if mode in card_language_modes():
        return mode
    import logging

    from .metrics import count_error

    count_error("config", "card_language_mode")
    logging.getLogger("agentos.runtime.intent.config").error(
        "tenant %s: %s=%r is not one of %s — using %r", tenant_id, KEY_CARD_LANGUAGE_MODE,
        text, card_language_modes(), DEFAULT_CARD_LANGUAGE_MODE)
    return DEFAULT_CARD_LANGUAGE_MODE


_HOSTS_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,62}"
                   r"[a-z0-9])?)*(?::[0-9]{1,5})?")


def is_derive_hosts_name(name: str | None) -> bool:
    """``name`` may be the ``<name>`` of ``intent.derive_hosts.<name>``."""
    return bool(_HOSTS_NAME.fullmatch(name or ""))


def derive_host_entries(text: str | None) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``(hosts, malformed)`` of one ``intent.derive_hosts.<name>`` value — comma/space
    separated, lower-cased, each entry checked against the ONE host rule (``host`` or
    ``host:port``); hosts de-duplicated in order. Shared by :func:`derive_hosts` and the
    admin write door (``intent_admin_settings``)."""
    entries = [e for e in re.split(r"[\s,]+", (text or "").strip().lower()) if e]
    return (tuple(dict.fromkeys(e for e in entries if _HOST.fullmatch(e))),
            tuple(e for e in entries if not _HOST.fullmatch(e)))


def derive_hosts(tenant_id: str | None, name: str) -> frozenset[str]:
    """The hosts ``intent.derive_hosts.<name>`` allows (lower-case). Read on every call
    (no cache, like :func:`load`). A malformed name or entry is refused LOUDLY (ERROR log
    + ``agentos_intent_errors_total{stage="config"}``) and allows nothing."""
    import logging

    from .metrics import count_error

    log = logging.getLogger("agentos.runtime.intent.config")
    if not is_derive_hosts_name(name):
        count_error("config", "derive_hosts")
        log.error("x-agentos-derive hosts_config %r is not a valid name", name)
        return frozenset()
    hosts, malformed = derive_host_entries(
        _tenant_text(KEY_DERIVE_HOSTS_PREFIX + name, tenant_id))
    for entry in malformed:
        count_error("config", "derive_hosts")
        log.error("tenant %s: %s%s has a malformed host %r — ignored", tenant_id,
                  KEY_DERIVE_HOSTS_PREFIX, name, entry)
    return frozenset(hosts)


def all_derive_hosts(tenant_id: str | None) -> frozenset[str]:
    """Every host any ``intent.derive_hosts.<name>`` of the tenant allows — what the
    redactor keeps digit ids inside (spec access-request-chat-self-service T-16, rule 2).
    Each entry goes through :func:`derive_hosts` (same loud refusal). Store unavailable ⇒
    empty: the safe side, digits in links stay masked as before."""
    if not tenant_id:
        return frozenset()
    try:
        from services.api.app import get_store
        from services.runtime.tenant_config_store import list_prefixed

        keys = list_prefixed(get_store(), tenant_id, KEY_DERIVE_HOSTS_PREFIX)
    except Exception:  # noqa: BLE001 - best-effort like _tenant_config_value; masks more
        return frozenset()
    hosts: set[str] = set()
    for key in keys:
        hosts |= derive_hosts(tenant_id, key[len(KEY_DERIVE_HOSTS_PREFIX):])
    return frozenset(hosts)


#: The workflow-id shape — one source for this reader and the admin row
#: (``intent_admin_settings.TICKET_INTAKE_WORKFLOW_SETTING``).
WORKFLOW_ID_PATTERN = r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}"
_WORKFLOW_ID = re.compile(WORKFLOW_ID_PATTERN)
_INTAKE_OFF_LOGGED: set[str] = set()


def ticket_intake_workflow(tenant_id: str | None) -> str | None:
    """The workflow id ``intent.ticket_intake_workflow`` names, or ``None`` (feature off).
    Read on every call (no cache, like :func:`load`); unset is logged ONCE per tenant, a
    malformed value is refused LOUDLY (ERROR log + ``agentos_intent_errors_total``)."""
    text = (_tenant_text(KEY_TICKET_INTAKE_WORKFLOW, tenant_id) or "").strip()
    if not text:
        if tenant_id and tenant_id not in _INTAKE_OFF_LOGGED:
            _INTAKE_OFF_LOGGED.add(tenant_id)
            logger.info("tenant %s: %s is not set — a pasted ticket routes like any turn",
                        tenant_id, KEY_TICKET_INTAKE_WORKFLOW)
        return None
    if not _WORKFLOW_ID.fullmatch(text):
        from .metrics import count_error

        count_error("config", "ticket_intake_workflow")
        logger.error("tenant %s: %s=%r is not a workflow id — ignored", tenant_id,
                     KEY_TICKET_INTAKE_WORKFLOW, text)
        return None
    return text


@dataclass(frozen=True)
class IntentSettings:
    """One immutable snapshot of the thresholds for ONE turn.

    Frozen on purpose: the whole turn (T0 decision, T1 calibration, clarify
    reason) must be judged against the SAME numbers, otherwise a concurrent
    Settings write could route on one threshold and audit against another.
    """

    tau_route: float = DEFAULT_TAU_ROUTE
    tau_short_circuit: float = DEFAULT_TAU_SHORT_CIRCUIT
    margin_clarify: float = DEFAULT_MARGIN_CLARIFY
    effectful_margin: float = DEFAULT_EFFECTFUL_MARGIN
    top_k: int = DEFAULT_TOP_K
    t1_min_prob: float = DEFAULT_T1_MIN_PROB
    t1_clarify_floor: float = DEFAULT_T1_CLARIFY_FLOOR
    t1_temperature_choice: float = DEFAULT_T1_TEMPERATURE
    t1_temperature_noul: float = DEFAULT_T1_TEMPERATURE
    learn_from_confirmed: bool = DEFAULT_LEARN_FROM_CONFIRMED
    card_language_mode: str = DEFAULT_CARD_LANGUAGE_MODE
    decision_enabled: bool = DEFAULT_DECISION_ENABLED
    slot_model_fill: bool = DEFAULT_SLOT_MODEL_FILL


def load(tenant_id: str | None) -> IntentSettings:
    """Read the thresholds for ``tenant_id`` (Settings → in-code default)."""
    _tenant_float, _tenant_int, _ = _readers()
    top_k = _tenant_int(KEY_TOP_K, tenant_id, DEFAULT_TOP_K)
    return IntentSettings(
        tau_route=_tenant_float(KEY_TAU_ROUTE, tenant_id, DEFAULT_TAU_ROUTE),
        tau_short_circuit=_tenant_float(
            KEY_TAU_SHORT_CIRCUIT, tenant_id, DEFAULT_TAU_SHORT_CIRCUIT),
        margin_clarify=_tenant_float(
            KEY_MARGIN_CLARIFY, tenant_id, DEFAULT_MARGIN_CLARIFY),
        effectful_margin=_tenant_float(
            KEY_EFFECTFUL_MARGIN, tenant_id, DEFAULT_EFFECTFUL_MARGIN),
        top_k=max(MIN_TOP_K, min(MAX_TOP_K, top_k)),
        t1_min_prob=_tenant_float(KEY_T1_MIN_PROB, tenant_id, DEFAULT_T1_MIN_PROB),
        t1_clarify_floor=_tenant_float(
            KEY_T1_CLARIFY_FLOOR, tenant_id, DEFAULT_T1_CLARIFY_FLOOR),
        t1_temperature_choice=_tenant_float(
            KEY_T1_TEMPERATURE_CHOICE, tenant_id, DEFAULT_T1_TEMPERATURE),
        t1_temperature_noul=_tenant_float(
            KEY_T1_TEMPERATURE_NOUL, tenant_id, DEFAULT_T1_TEMPERATURE),
        learn_from_confirmed=_tenant_bool(
            KEY_LEARN_FROM_CONFIRMED, tenant_id, DEFAULT_LEARN_FROM_CONFIRMED),
        card_language_mode=_tenant_card_language_mode(tenant_id),
        decision_enabled=_tenant_bool(
            KEY_DECISION_ENABLED, tenant_id, DEFAULT_DECISION_ENABLED),
        slot_model_fill=_tenant_bool(
            KEY_SLOT_MODEL_FILL, tenant_id, DEFAULT_SLOT_MODEL_FILL),
    )


__all__ = [
    "DEFAULT_CARD_LANGUAGE_MODE", "KEY_CARD_LANGUAGE_MODE", "card_language_modes",
    "DEFAULT_DECISION_ENABLED", "DEFAULT_SLOT_MODEL_FILL", "KEY_DECISION_ENABLED",
    "KEY_SLOT_MODEL_FILL", "KEY_DERIVE_HOSTS_PREFIX", "all_derive_hosts", "derive_hosts",
    "KEY_TICKET_INTAKE_WORKFLOW", "WORKFLOW_ID_PATTERN", "ticket_intake_workflow",
    "derive_host_entries", "is_derive_hosts_name",
    "DEFAULT_EFFECTFUL_MARGIN", "KEY_EFFECTFUL_MARGIN",
    "DEFAULT_LEARN_FROM_CONFIRMED", "DEFAULT_MARGIN_CLARIFY", "DEFAULT_T1_CLARIFY_FLOOR",
    "KEY_T1_CLARIFY_FLOOR", "DEFAULT_TAU_ROUTE",
    "DEFAULT_TAU_SHORT_CIRCUIT", "DEFAULT_TOP_K", "DEFAULT_T1_MIN_PROB",
    "DEFAULT_T1_TEMPERATURE", "IntentSettings", "KEY_LEARN_FROM_CONFIRMED",
    "KEY_MARGIN_CLARIFY", "KEY_TAU_ROUTE", "KEY_TAU_SHORT_CIRCUIT",
    "KEY_T1_MIN_PROB", "KEY_T1_TEMPERATURE_CHOICE", "KEY_T1_TEMPERATURE_NOUL",
    "KEY_TOP_K", "MAX_TOP_K", "MIN_TOP_K", "load",
]
