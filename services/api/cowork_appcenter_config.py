"""RAI Cowork releases via App Center — config owner (spec cowork-appcenter-distribution §4, #2747).

Its own module (matches the ``*config.py`` env allowlist of ``scripts/lint-guardrails.sh``) so
``config_infra.py`` keeps its headroom for package 4A (``test_config_owner_split_4p``).
"""

from __future__ import annotations

import json
import os

# ── RAI Cowork releases via App Center (spec cowork-appcenter-distribution §4) ──
# No defaults on purpose: the host is internal and environment-specific (P7), so an
# unset URL/AppId is a deployment the endpoint reports as 503, never a guess.


def get_cowork_appcenter_url() -> str:
    """App Center API base URL (``AGENTOS_COWORK_APPCENTER_URL``); ``""`` when unset."""
    return os.environ.get("AGENTOS_COWORK_APPCENTER_URL", "").strip().rstrip("/")


def get_cowork_appcenter_app_id() -> str:
    """AppId of this AgentOS environment (``AGENTOS_COWORK_APPCENTER_APP_ID``)."""
    return os.environ.get("AGENTOS_COWORK_APPCENTER_APP_ID", "").strip()


def get_cowork_appcenter_os_ids() -> dict[str, str]:
    """``{platform: OsId}`` from ``AGENTOS_COWORK_APPCENTER_OS_IDS`` (JSON object).

    Unset ⇒ ``{}``. Malformed JSON, a non-object, or a non-string value RAISES
    ``ValueError`` here (fail-loud): a typo must not silently hide a platform."""
    raw = os.environ.get("AGENTOS_COWORK_APPCENTER_OS_IDS", "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ValueError("AGENTOS_COWORK_APPCENTER_OS_IDS is not valid JSON") from exc
    if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
        raise ValueError("AGENTOS_COWORK_APPCENTER_OS_IDS must be a JSON object of strings")
    return {k.strip().lower(): v.strip() for k, v in data.items() if v.strip()}


def get_cowork_download_hosts() -> frozenset[str]:
    """Allowlisted download-link hosts (``AGENTOS_COWORK_DOWNLOAD_HOSTS``, comma list)."""
    raw = os.environ.get("AGENTOS_COWORK_DOWNLOAD_HOSTS", "")
    return frozenset(h.strip().lower() for h in raw.split(",") if h.strip())
