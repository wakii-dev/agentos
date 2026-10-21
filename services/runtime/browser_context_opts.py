"""The ONE TLS policy every production browser context goes through (Package 4A).

Background (TD-0054 durable / TD-0055 bridge)
---------------------------------------------
A corporate TLS-inspecting proxy (FPT) re-signs HTTPS traffic with an internal CA that
Chromium doesn't trust, so ``page.goto`` fails ``ERR_CERT_AUTHORITY_INVALID`` from the CI
pods. The DURABLE fix trusts that CA inside the browser images (TD-0054, see
``docs/runbook/browser-tls-corporate-ca.md``). Until that lands, a *gated* bypass exists
(TD-0055) — and this module is the only place allowed to decide whether it applies.

Why a context-level option (not a launch arg): ``ignore_https_errors`` is a
``new_context`` option, so it covers BOTH the pooled ``chromium.connect()`` path (the
browser-worker run-server pool, the CI default) and the in-process ``chromium.launch()``
fallback. Chromium launch args (e.g. an SPKI pin) cannot be set over ``connect()``, which
is exactly why the durable fix trusts the CA in the image instead.

The policy (Package 4A — this is the behaviour change over the 4P bridge)
------------------------------------------------------------------------
Disabling certificate validation is a security decision, so a flag alone is no longer
enough. Two independent conditions must BOTH hold, and the answer is audited:

* ``AGENTOS_BROWSER_IGNORE_HTTPS_ERRORS`` is literally ``true`` (trimmed, lower-cased —
  ``1`` / ``yes`` / ``on`` deliberately do NOT count, so a typo in an environment file
  cannot silently disable certificate validation), AND
* ``AGENTOS_ENVIRONMENT`` is an approved NON-PROD bypass env (``ci`` or ``uat``).

Every other combination refuses the bypass and keeps full validation:

===========================  ================  ==========================================
flag                         environment       outcome
===========================  ================  ==========================================
not ``true`` (incl. unset)   any               ``flag_off`` — validate (the default)
``true``                     ``ci`` / ``uat``  ``ci_explicit`` — bypass, audited WARNING
``true``                     production tier   ``refused_production`` — validate, ERROR
``true``                     other known tier  ``refused_<tier>`` (``staging``/``development``)
``true``                     unrecognised      ``refused_unknown_environment`` — ERROR
===========================  ================  ==========================================

The approved set is ``config_infra.TLS_BYPASS_ENVIRONMENTS`` (``ci`` + ``uat``, NON-PROD only;
uat added 2026-08-17 — internal/VPN-only network, avoids CA-rotation ops risk). An UNSET
environment lands in the last row on purpose: "we don't know where we are" must never be a
reason to stop checking certificates. ``production`` refuses even with the flag — a prod
bypass is a separate, deliberate decision, never this default.

Auditability: a honoured bypass logs at WARNING and a refusal-despite-the-flag logs at
ERROR, both naming the environment and the reason and neither carrying a URL, a session
key or any payload. Flag-off is the normal state and logs nothing. A call site that
pre-set the option itself has it STRIPPED on a refusal, also at ERROR — the decision can
only be tightened by routing through here, never loosened. Every decision (including the
silent one) also increments ``agentos_browser_tls_policy_total{reason=…}`` so ops can
ALERT on "a context ran with certificate validation disabled", which a log line cannot.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from services.api.config import (
    PRODUCTION_ENVIRONMENTS as _PRODUCTION_ENVIRONMENTS,
    TLS_BYPASS_ENVIRONMENTS as _TLS_BYPASS_ENVIRONMENTS,
    classify_environment,
    get_browser_ignore_https_errors,
    get_deploy_environment,
)

logger = logging.getLogger(__name__)

#: Environments where an explicit bypass is honoured — NON-PROD only, an EXACT allowlist.
#: Sourced from the config owner (TD-0126, one vocabulary, two consumers): ``ci`` + ``uat``
#: (TD-0055; UAT added 2026-08-17 — internal/VPN-only network, avoids CA-rotation ops risk).
#: ``production`` is NOT here and is refused below regardless of the flag. Widening this set
#: is a deliberate edit in ``config_infra.TLS_BYPASS_ENVIRONMENTS``, pinned by a test.
BYPASS_ENVIRONMENTS: tuple[str, ...] = _TLS_BYPASS_ENVIRONMENTS

#: Environments that refuse loudly with their own reason, so a production refusal is
#: distinguishable in the audit trail from "we have no idea where we are".
PRODUCTION_ENVIRONMENTS: tuple[str, ...] = _PRODUCTION_ENVIRONMENTS

REASON_FLAG_OFF = "flag_off"
REASON_CI_EXPLICIT = "ci_explicit"
REASON_REFUSED_PRODUCTION = "refused_production"
REASON_REFUSED_STAGING = "refused_staging"
REASON_REFUSED_DEVELOPMENT = "refused_development"
REASON_REFUSED_UNKNOWN = "refused_unknown_environment"
REASON_STRIPPED = "stripped_caller_option"

#: The Playwright ``new_context`` option this policy owns. Named once so the injection
#: and the strip-on-refusal below cannot drift apart.
TLS_OPTION = "ignore_https_errors"


def _record_decision(reason: str) -> None:
    """Best-effort metric so a honoured bypass is ALERTABLE, not just greppable.

    Same advisory-metric pattern as ``browser_pool_client._record_fallback``: telemetry
    must never break a context creation, so the (documented, narrow) broad catch stands —
    the decision itself is already audited in the log above, which is the load-bearing
    record.
    """
    try:
        from services.infra.metrics import BROWSER_TLS_POLICY

        BROWSER_TLS_POLICY.labels(reason=reason).inc()
    except Exception:  # pragma: no cover - metrics are advisory, never load-bearing
        logger.debug("TLS policy metric unavailable (reason=%s)", reason, exc_info=True)


@dataclass(frozen=True, slots=True)
class TlsPolicy:
    """The resolved decision for one context creation.

    ``bypass`` is the only thing a caller acts on; ``reason`` and ``environment`` exist so
    the decision is explainable in a log line and assertable in a test.
    """

    bypass: bool
    reason: str
    environment: str
    flag_enabled: bool


def _refusal_reason(environment: str) -> str:
    """TD-0144: label a refusal by the environment's TIER (``classify_environment``, the
    one vocabulary) so ``staging`` is not mislabelled "unknown". The label set stays closed
    (one per tier); an unrecognised name keeps the historical ``refused_unknown_environment``.
    """
    tier = classify_environment(environment)
    return REASON_REFUSED_UNKNOWN if tier == "unknown" else f"refused_{tier}"


def resolve_tls_policy() -> TlsPolicy:
    """Decide whether this process may skip TLS certificate validation, and say why.

    Reads both inputs at CALL time (never cached) so a deploy overlay or a test
    ``monkeypatch.setenv`` is picked up without reconstructing anything.
    """
    flag_enabled = get_browser_ignore_https_errors()
    environment = get_deploy_environment()

    if not flag_enabled:
        # The overwhelmingly common path: nothing to audit, certificates are validated.
        _record_decision(REASON_FLAG_OFF)
        return TlsPolicy(False, REASON_FLAG_OFF, environment, False)

    if environment in BYPASS_ENVIRONMENTS:
        logger.warning(
            "browser TLS certificate validation BYPASSED by explicit policy "
            "(environment=%s reason=%s) — TD-0055 bridge; retire once the corporate CA "
            "is trusted in the browser images (TD-0054)",
            environment,
            REASON_CI_EXPLICIT,
        )
        _record_decision(REASON_CI_EXPLICIT)
        return TlsPolicy(True, REASON_CI_EXPLICIT, environment, True)

    reason = _refusal_reason(environment)
    logger.error(
        "browser TLS bypass REFUSED: the bridge flag is enabled but the environment is "
        "not an approved bypass environment (environment=%s reason=%s approved=%s) — "
        "certificate validation stays ON",
        environment,
        reason,
        ",".join(BYPASS_ENVIRONMENTS),
    )
    _record_decision(reason)
    return TlsPolicy(False, reason, environment, True)


def apply_tls_opts(ctx_kwargs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return ``new_context`` kwargs with the policy applied.

    Call as ``browser.new_context(**apply_tls_opts(ctx_kwargs))``. This is the single
    entry point every production context creator uses; an AST inventory test fails the
    build if a creator appears that does not route through it.

    - Policy refuses (the default, and every non-CI environment): the option is absent
      from the returned kwargs, so Chromium validates certificates.
    - Policy honours the bypass (flag ``true`` AND environment ``ci``): adds
      ``ignore_https_errors=True``.

    The refusal is AUTHORITATIVE, not merely additive: a caller that pre-set
    ``ignore_https_errors`` itself would otherwise route around the policy entirely (this
    helper only ever added the key before), so on a refusal a pre-set option is REMOVED
    and audited at ERROR. The decision can therefore only ever be tightened by passing
    through here, never loosened. No production caller does this today — an inventory
    test forbids it structurally — so this changes nothing for the existing call sites.

    Mutates and returns the passed dict; ``None`` yields a fresh dict for the bare
    ``new_context()`` call sites.
    """
    kw: dict[str, Any] = ctx_kwargs if ctx_kwargs is not None else {}
    if resolve_tls_policy().bypass:
        kw[TLS_OPTION] = True
    elif TLS_OPTION in kw:
        kw.pop(TLS_OPTION)
        logger.error(
            "browser TLS bypass STRIPPED from caller kwargs: %s was pre-set by a call "
            "site, but the policy refused it — certificate validation stays ON. The "
            "policy is the only place allowed to make this decision.",
            TLS_OPTION,
        )
        _record_decision(REASON_STRIPPED)
    return kw
