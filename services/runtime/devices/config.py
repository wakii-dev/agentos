"""The one place the device layer reads the environment.

Nothing else under ``services/runtime/devices`` calls :mod:`os`. A value is read
here, validated here, and from then on travels as a typed return — so
``grep AGENTOS_EDGE_ services/runtime/devices/config.py`` is the complete answer
to "what can be configured?" (rules §6.3: central config, no scatter; the
filename is why this module is on the guardrail's config allowlist).

Reading is **fail-loud**. The three values that decide authenticity — the Edge
signing key, its ``kid`` and the gateway URL handed to a machine — have **no
default**: a default would turn a mis-deploy into a quietly weaker platform
(the same posture as the ``guard`` LLM tier's missing base URL, rules §4.5, and
as ``services/edge-gateway/src/config.rs`` for the gateway's own credentials).
Absent ⇒ :class:`EdgeConfigError`, naming the variable and why it exists; the
HTTP layer turns that into a 503 rather than enrolling a machine with a
credential nobody can verify.

Why the signing key lives in env and not in the Helm chart
----------------------------------------------------------
``AGENTOS_EDGE_SIGNING_KEY`` is an Ed25519 **private** seed: it mints the device
credentials the gateway trusts. It is delivered as a Secret / ExternalSecret
(ADR-0066 Rollout) and is never committed, never logged, and never returned by
an API — only its **public** half travels, in the enrolment response, so the
machine can verify a policy pack (and so that a compromised verifier cannot mint).
"""
from __future__ import annotations

import base64
import os

#: Ed25519 private seed (base64url, 32 raw bytes) that signs device credentials
#: and policy packs. SECRET. No default: see the module docstring.
ENV_SIGNING_KEY = "AGENTOS_EDGE_SIGNING_KEY"
#: ``kid`` stamped on everything that key signs, so a rotation is identifiable
#: on the wire and in `edge_policy_packs.signing_kid`.
ENV_SIGNING_KID = "AGENTOS_EDGE_SIGNING_KID"
#: The ``wss://…/edge/connect`` URL a freshly enrolled machine should dial.
ENV_GATEWAY_URL = "AGENTOS_EDGE_GATEWAY_URL"
#: Minutes a pairing token stays redeemable.
ENV_PAIRING_TTL_MINUTES = "AGENTOS_EDGE_PAIRING_TTL_MINUTES"
#: Hours a minted device credential stays valid.
ENV_CREDENTIAL_TTL_HOURS = "AGENTOS_EDGE_CREDENTIAL_TTL_HOURS"
#: Hours a signed policy pack stays valid on the machine.
ENV_POLICY_TTL_HOURS = "AGENTOS_EDGE_POLICY_TTL_HOURS"

#: ADR-0066 §3: "bootstrap token 10 phút, dùng 1 lần".
DEFAULT_PAIRING_TTL_MINUTES = 10
#: 30 days. Long enough that a laptop used weekly does not re-pair, short enough
#: that a credential stolen with the machine expires on its own. Revocation does
#: not wait for it (`edge_device_denylist` + the ≤5 s presence close).
DEFAULT_CREDENTIAL_TTL_HOURS = 24 * 30
#: 24 hours. The host denies every job once a pack expires — on purpose: a
#: machine that cannot refresh its policy stops acting rather than acting on
#: stale rules (`policy-pack.schema.json`). The gateway re-pushes on every
#: connect, so a daily-used machine never notices.
DEFAULT_POLICY_TTL_HOURS = 24

#: Accepted ranges. Both ends are refused rather than clamped: a value outside
#: them is a mistake someone made, and clamping would hide it.
_PAIRING_TTL_RANGE = (1, 60)
_CREDENTIAL_TTL_RANGE = (1, 24 * 365)
_POLICY_TTL_RANGE = (1, 24 * 30)

#: Custom-scheme prefix of the pairing deep link. A CONSTANT, not configuration:
#: the Cowork host refuses any other scheme (``apps/cowork/src-tauri/src/
#: device.rs::pairing_code_from_deep_link``), so a configurable value could only
#: ever produce a link no client would open.
DEEP_LINK_PREFIX = "rai-cowork://pair?code="

#: Length of a raw Ed25519 key.
_ED25519_SEED_BYTES = 32


class EdgeConfigError(RuntimeError):
    """A device-layer configuration value that is missing or unusable."""


def _read(var: str) -> str | None:
    value = os.environ.get(var)
    if value is None:
        return None
    text = value.strip()
    # Present-but-empty is a mis-deploy, not a choice (same rule as the Rust
    # gateway's config): it must not silently take the default.
    if not text:
        raise EdgeConfigError(
            f"{var} được đặt nhưng rỗng — bỏ hẳn biến để dùng mặc định, "
            "hoặc cho nó một giá trị.")
    return text


def _positive_int(var: str, default: int, bounds: tuple[int, int]) -> int:
    raw = _read(var)
    if raw is None:
        return default
    low, high = bounds
    try:
        value = int(raw)
    except ValueError as exc:
        raise EdgeConfigError(
            f"{var}={raw!r} không phải số nguyên (khoảng {low}–{high}).") from exc
    if not low <= value <= high:
        raise EdgeConfigError(
            f"{var}={value} nằm ngoài khoảng cho phép {low}–{high}.")
    return value


def signing_seed() -> bytes:
    """The 32 raw bytes of the Edge signing key. Raises when unusable.

    Accepts base64url with or without padding: the value is pasted into a Secret
    by a person, and refusing it over padding would be a confusing failure in a
    security path. What is never tolerant is the length check.
    """
    raw = _read(ENV_SIGNING_KEY)
    if raw is None:
        raise EdgeConfigError(
            f"{ENV_SIGNING_KEY} chưa được cấu hình — không thể cấp chứng thư cho "
            "máy. Đặt khoá Ed25519 (base64url, 32 byte) qua Secret "
            "(ADR-0066 Rollout).")
    padded = raw + "=" * (-len(raw) % 4)
    try:
        seed = base64.urlsafe_b64decode(padded)
    except (ValueError, TypeError) as exc:
        raise EdgeConfigError(
            f"{ENV_SIGNING_KEY} không phải base64url.") from exc
    if len(seed) != _ED25519_SEED_BYTES:
        raise EdgeConfigError(
            f"{ENV_SIGNING_KEY} phải là {_ED25519_SEED_BYTES} byte, "
            f"nhận được {len(seed)} byte.")
    return seed


def signing_kid() -> str:
    """``kid`` of the key in force. Required: a signature nobody can attribute
    cannot be rotated out, and the gateway pins on this value."""
    kid = _read(ENV_SIGNING_KID)
    if not kid:
        raise EdgeConfigError(
            f"{ENV_SIGNING_KID} chưa được cấu hình — mọi chữ ký phải nêu được "
            "khoá đã ký (vd 'edge-1').")
    return kid[:64]


def gateway_url() -> str:
    """The channel URL handed to a machine at enrolment.

    Required, and validated here as well as on the machine: the Cowork host
    refuses anything that is not ``wss://`` (or ``ws://`` on loopback) on the
    same host as the core it dialled, so a wrong value here is caught twice —
    once at deploy with a named variable, once on the machine with a refusal.
    """
    url = _read(ENV_GATEWAY_URL)
    if not url:
        raise EdgeConfigError(
            f"{ENV_GATEWAY_URL} chưa được cấu hình — máy vừa liên kết sẽ không "
            "biết gọi vào đâu (vd wss://agentos.test:8443/edge/connect).")
    if not (url.startswith("wss://") or url.startswith("ws://")):
        raise EdgeConfigError(
            f"{ENV_GATEWAY_URL}={url!r} phải là wss:// (ws:// chỉ cho loopback khi "
            "chạy máy lẻ).")
    return url


def pairing_ttl_minutes() -> int:
    return _positive_int(ENV_PAIRING_TTL_MINUTES, DEFAULT_PAIRING_TTL_MINUTES,
                         _PAIRING_TTL_RANGE)


def credential_ttl_hours() -> int:
    return _positive_int(ENV_CREDENTIAL_TTL_HOURS, DEFAULT_CREDENTIAL_TTL_HOURS,
                         _CREDENTIAL_TTL_RANGE)


def policy_ttl_hours() -> int:
    return _positive_int(ENV_POLICY_TTL_HOURS, DEFAULT_POLICY_TTL_HOURS,
                         _POLICY_TTL_RANGE)


def deep_link(token: str) -> str:
    """The ``rai-cowork://pair?code=…`` link for a pairing token."""
    from urllib.parse import quote

    return f"{DEEP_LINK_PREFIX}{quote(token, safe='')}"


__all__ = [
    "DEEP_LINK_PREFIX",
    "DEFAULT_CREDENTIAL_TTL_HOURS",
    "DEFAULT_PAIRING_TTL_MINUTES",
    "DEFAULT_POLICY_TTL_HOURS",
    "ENV_CREDENTIAL_TTL_HOURS",
    "ENV_GATEWAY_URL",
    "ENV_PAIRING_TTL_MINUTES",
    "ENV_POLICY_TTL_HOURS",
    "ENV_SIGNING_KEY",
    "ENV_SIGNING_KID",
    "EdgeConfigError",
    "credential_ttl_hours",
    "deep_link",
    "gateway_url",
    "pairing_ttl_minutes",
    "policy_ttl_hours",
    "signing_kid",
    "signing_seed",
]
