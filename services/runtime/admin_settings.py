"""Typed admin settings — the non-boolean sibling of ``admin_flags.FlagDef``
(kb-v2-port R-23).

``FlagDef`` is boolean-only. A ``SettingDef`` describes a tunable (int / float / bool /
enum / str with a range or pattern). Same contract as the flag registry: only a
registered key can be written, the value is validated BEFORE any write (route → 422),
and the env seed resolves through a ``config_*`` accessor (the single env owner).
Split out of ``admin_flags.py`` for its 500-LOC budget; ``admin_flags`` re-exports it.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Callable


SETTING_KINDS = ("int", "float", "bool", "enum", "str")


class SettingValueError(ValueError):
    """A value does not fit its ``SettingDef`` (wrong type, out of range, …)."""


@dataclass(frozen=True)
class SettingDef:
    """One admin-editable typed setting, stored as TEXT in ``tenant_config``.

    * ``seed_resolver`` — the env → code-default value (a ``config_*`` accessor).
    * ``minimum`` / ``maximum`` — inclusive bounds for int/float (``min_exclusive``
      turns the lower bound strict, e.g. a similarity τ in ``(0, 1]``).
    * ``choices`` (enum) / ``pattern`` + ``max_len`` (str).
    * ``read_only`` — shown with its effective value, never writable (deploy-time
      endpoints/backends: changing them needs a deploy, not a click).
    """

    key: str
    env_key: str
    kind: str
    group: str
    seed_resolver: Callable[[], object]
    minimum: float | None = None
    maximum: float | None = None
    min_exclusive: bool = False
    choices: tuple[str, ...] = ()
    pattern: str | None = None
    max_len: int = 200
    unit: str = ""
    read_only: bool = False


def coerce_setting(defn: SettingDef, value: object) -> object:
    """Validate ``value`` against ``defn`` and return it in its canonical type.

    Strict: a JSON ``true`` is not an int, ``"5"`` is not an int, a float with a
    fraction is not an int. Raises :class:`SettingValueError` with a reason."""
    kind = defn.kind
    if kind == "bool":
        if not isinstance(value, bool):
            raise SettingValueError("expected a boolean")
        return value
    if kind in ("int", "float"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SettingValueError(f"expected a number ({kind})")
        if not math.isfinite(float(value)):
            raise SettingValueError("expected a finite number")
        if kind == "int":
            if float(value) != int(value):
                raise SettingValueError("expected a whole number")
            value = int(value)
        else:
            value = float(value)
        lo, hi = defn.minimum, defn.maximum
        if lo is not None and (value <= lo if defn.min_exclusive else value < lo):
            raise SettingValueError(f"must be {'>' if defn.min_exclusive else '>='} {lo:g}")
        if hi is not None and value > hi:
            raise SettingValueError(f"must be <= {hi:g}")
        return value
    if not isinstance(value, str):
        raise SettingValueError("expected a string")
    text = value.strip()
    if kind == "enum":
        if text not in defn.choices:
            raise SettingValueError(f"must be one of {list(defn.choices)}")
        return text
    if len(text) > defn.max_len:
        raise SettingValueError(f"longer than {defn.max_len} characters")
    if defn.pattern and not re.fullmatch(defn.pattern, text):
        raise SettingValueError("contains characters that are not allowed")
    return text


def parse_setting(defn: SettingDef, raw: str) -> object:
    """Parse a stored ``tenant_config`` TEXT back into the canonical value, applying
    the same validation as a write. Raises :class:`SettingValueError` on a corrupt row."""
    if defn.kind == "bool":
        if raw not in ("true", "false"):
            raise SettingValueError("stored boolean is not 'true'/'false'")
        return raw == "true"
    if defn.kind in ("int", "float"):
        try:
            number: object = int(raw) if defn.kind == "int" else float(raw)
        except ValueError:
            raise SettingValueError(f"stored value is not a {defn.kind}") from None
        return coerce_setting(defn, number)
    return coerce_setting(defn, raw)


def serialize_setting(defn: SettingDef, value: object) -> str:
    """Canonical TEXT form (``parse_setting`` round-trips it)."""
    if defn.kind == "bool":
        return "true" if value else "false"
    return str(value)
