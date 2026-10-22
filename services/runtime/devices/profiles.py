"""Which Chrome profile a browser job runs in (spec teach-recorded-workflow-e2e R-20).

Harness mapping (rules §0): **Security** — a map row whose account differs from the
others gets its own Cowork-managed profile, so one row's sign-in can never be read by
another row; **Governance** — the rule is decided on the server and stated on every
browser job, the machine only enforces it.

The rule (B 2026-10-21):

* ``default`` — the person's everyday Chrome. A machine step that runs ONCE (not in a
  map): a site the person is already signed in to never asks again. ``key`` is null.
* ``isolated`` — one profile per map row with ``login_policy = fresh``; ``key`` =
  ``map_step.profile_key`` (the ONE definition; an opaque hash, never an account name).
  The host uses it as the profile directory name.

Fail-loud (rules §0 inv. 4): an ``isolated`` profile without a valid key is refused
here with ``profile_missing`` — the job is never sent for the host to guess, and
never silently downgraded to the default profile (AD-4).
"""
from __future__ import annotations

import re
from typing import Any

#: ``edge-job.schema.json#/$defs/EdgeJobProfile.mode``.
MODE_DEFAULT = "default"
MODE_ISOLATED = "isolated"
PROFILE_MODES: tuple[str, ...] = (MODE_DEFAULT, MODE_ISOLATED)

#: The code a refusal carries (``TeachRecordedErrorCode``).
PROFILE_MISSING = "profile_missing"

_KEY_RE = re.compile(r"^[0-9a-f]{64}$")
#: ``EdgeJobProfile.label`` maxLength.
_LABEL_MAX = 120


class ProfileError(ValueError):
    """A browser-profile rule the server cannot state. ``reason`` = ``profile_missing``."""

    def __init__(self, message: str) -> None:
        self.reason = PROFILE_MISSING
        super().__init__(message)


def _label(value: Any) -> str | None:
    text = value.strip() if isinstance(value, str) else ""
    return text[:_LABEL_MAX] or None


def normalise_profile(raw: Any, *, label: Any = None) -> dict:
    """The ``EdgeJobProfile`` a job carries. ``None`` ⇒ the default profile (a step
    that runs once); ``isolated`` needs a 64-hex ``key`` or raises ``ProfileError``."""
    if raw is None:
        return {"mode": MODE_DEFAULT, "key": None, "label": _label(label)}
    if not isinstance(raw, dict) or raw.get("mode") not in PROFILE_MODES:
        raise ProfileError(
            f"Hồ sơ trình duyệt của bước không hợp lệ: {raw!r} — cần mode default|isolated.")
    shown = _label(raw.get("label")) or _label(label)
    if raw["mode"] == MODE_DEFAULT:
        return {"mode": MODE_DEFAULT, "key": None, "label": shown}
    key = raw.get("key")
    if not isinstance(key, str) or not _KEY_RE.fullmatch(key):
        raise ProfileError(
            "Bước chạy trong hồ sơ riêng nhưng thiếu khoá hồ sơ — không gửi việc cho máy "
            "(không bao giờ dùng hồ sơ mặc định thay thế).")
    return {"mode": MODE_ISOLATED, "key": key, "label": shown}


__all__ = [
    "MODE_DEFAULT",
    "MODE_ISOLATED",
    "PROFILE_MISSING",
    "PROFILE_MODES",
    "ProfileError",
    "normalise_profile",
]
