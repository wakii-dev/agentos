"""Use-case code at the head of a workflow name (workflow-name-prefix spec, D-2 / D-3).

ONE rule, used by ``finish()`` (overlay flag ``pack.name_code_prefix``) and by the one-off
``scripts/pack_name_code_prefix.py``: the code comes from the workflow's ``source_ref``
(``…:<code>``), never from its id or the use-case sheet. Pure and idempotent.
"""
from __future__ import annotations

import re

#: ``…:<KIND>-<NN>.<N>`` (a use-case code, e.g. ``…:WF-W1-01``) at the END of ``source_ref``.
SOURCE_CODE_RE = re.compile(r":((?:INC|SR|WF)-[A-Za-z0-9.-]+)$")
SEPARATOR = " - "
#: A name that already opens with some code (any of the three families) + the separator.
_LEADING_CODE_RE = re.compile(r"^((?:INC|SR|WF)-[A-Za-z0-9.-]+) - ")


class NameCodeError(ValueError):
    """The name already carries a DIFFERENT code than its ``source_ref``."""


def code_of(source_ref: object) -> str | None:
    """The use-case code at the end of ``source_ref``; ``None`` (spec:…, …#grant, empty)."""
    if not isinstance(source_ref, str):
        return None
    m = SOURCE_CODE_RE.search(source_ref.strip())
    return m.group(1) if m else None


def code_prefixed(name: str, code: str | None) -> str:
    """``"<code> - <name>"``; unchanged when ``code`` is ``None`` or already at the head.

    A name that opens with ANOTHER code raises :class:`NameCodeError` (a human decides)."""
    if not code:
        return name
    if name.startswith(code + SEPARATOR):
        return name
    other = _LEADING_CODE_RE.match(name)
    if other:
        raise NameCodeError(f"name {name!r} already starts with {other.group(1)!r}, "
                            f"source_ref says {code!r}")
    return f"{code}{SEPARATOR}{name}"


def apply_to_workflow(wf: dict) -> bool:
    """Prefix ``wf.name`` and ``wf.definition.name`` in place; ``True`` when either changed.

    Each name is prefixed on its own (they may differ, e.g. ``wf_ams_w1_03``)."""
    code = code_of(wf.get("source_ref"))
    if not code:
        return False
    changed = False
    holders = [wf]
    if isinstance(wf.get("definition"), dict):
        holders.append(wf["definition"])
    for holder in holders:
        name = holder.get("name")
        if isinstance(name, str) and name.strip():
            new = code_prefixed(name, code)
            if new != name:
                holder["name"] = new
                changed = True
    return changed


#: Overlay flag ``pack.name_code_prefix`` (bool; never copied into the finished pack).
FLAG_KEY = "name_code_prefix"


def prefix_names(pack: dict, flag: object, stem: str, error: type[Exception]) -> None:
    """``finish()``'s pass over the deployed workflows (after fragments are included, D-1):
    ``flag`` true ⇒ :func:`apply_to_workflow` each; absent/false ⇒ nothing; else ``error``."""
    if flag is None or flag is False:
        return
    if flag is not True:
        raise error(f"{stem}.pack.{FLAG_KEY}: must be true/false")
    for wf in pack["workflows"]:
        try:
            apply_to_workflow(wf)
        except NameCodeError as exc:
            raise error(f"{stem}.workflows.{wf.get('id')}: {exc}") from None


def bump_patch(version: str) -> str:
    """``1.10.1`` → ``1.10.2`` (AD-1: a display-name change is a patch)."""
    parts = str(version).split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"version {version!r} is not MAJOR.MINOR.PATCH")
    return ".".join([parts[0], parts[1], str(int(parts[2]) + 1)])


__all__ = ["FLAG_KEY", "NameCodeError", "SEPARATOR", "SOURCE_CODE_RE", "apply_to_workflow",
           "bump_patch", "code_of", "code_prefixed", "prefix_names"]
