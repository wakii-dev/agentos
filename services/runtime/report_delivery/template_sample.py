"""Which workflow file inputs have a saved file, and in which ROLE (spec
``docs/specs/run-input-sample-file.html`` R-1 / R-3, AD-1 / AD-2).

Two roles share the one store (``template_store`` + table ``workflow_stored_templates``):

* ``stored`` — ``{"type": "file", "stored": true}``: the owner saves the file ONCE and every
  run without its own file USES the newest version (spec ``hr-12-bhxh-decrease-resigned``
  R-11 / R-20).
* ``sample`` — ``{"type": "file", "sample": true}`` on an input the runner uploads EVERY run:
  the owner saves a sample file the run form offers for download. A sample is NEVER data of a
  run — the run side of ``template_store`` reads ``stored`` rows only, so a run without a file
  for a sample input still reports the file missing (R-3).

``stored`` and ``sample`` together are refused by the pack lint (a stored input already has a
download of its saved file); a multi-file (``file[]``) or non-file input is neither. Pure: no
I/O, kept apart from ``template_store`` (its own size budget, AD-2).
"""
from __future__ import annotations

from typing import Any

ROLE_STORED = "stored"
ROLE_SAMPLE = "sample"
#: Every role a ``workflow_stored_templates`` row may carry (the table's CHECK constraint).
ROLES = (ROLE_STORED, ROLE_SAMPLE)


def _single_file(decl: Any) -> bool:
    return (isinstance(decl, dict) and bool(decl.get("name"))
            and str(decl.get("type") or "").lower() == "file")


def is_stored_input(decl: Any) -> bool:
    """A single-file workflow input declared ``"stored": true``."""
    return _single_file(decl) and decl.get("stored") is True


def is_sample_input(decl: Any) -> bool:
    """A single-file workflow input declared ``"sample": true`` and NOT ``stored`` (an input
    declaring both is refused by the pack lint; here it stays a stored input only)."""
    return _single_file(decl) and decl.get("sample") is True and decl.get("stored") is not True


def _inputs(definition: Any) -> list:
    inputs = definition.get("inputs") if isinstance(definition, dict) else None
    return inputs if isinstance(inputs, list) else []


def stored_inputs(definition: Any) -> list[dict]:
    """The ``stored`` file inputs of a workflow definition, in declaration order."""
    return [d for d in _inputs(definition) if is_stored_input(d)]


def sample_inputs(definition: Any) -> list[dict]:
    """The file inputs of a workflow definition that offer a sample file, in order."""
    return [d for d in _inputs(definition) if is_sample_input(d)]


def check_role(role: Any) -> str:
    """``role`` when it is one of :data:`ROLES`, else ``ValueError`` (a caller bug — the API
    validates the query parameter before it reaches the store)."""
    if role not in ROLES:
        raise ValueError(f"unknown stored-template role {role!r} (expected one of {ROLES})")
    return str(role)


def inputs_for_role(definition: Any, role: str) -> list[dict]:
    """The inputs of ``definition`` that may hold a saved file of ``role``."""
    return stored_inputs(definition) if check_role(role) == ROLE_STORED \
        else sample_inputs(definition)


def declared_for_role(definition: Any, name: str, role: str) -> dict | None:
    """The declaration of input ``name`` when it may hold a saved file of ``role``, else
    ``None`` (not declared, or declared for the other role)."""
    return next((d for d in inputs_for_role(definition, role) if str(d["name"]) == name), None)


def declaration_problems(inputs: Any) -> list[str]:
    """Why ``sample`` is mis-declared on the workflow ``inputs`` (empty = fine) — the pack
    lint / seed door (``workforce_seed.pack_checks.check_input_flags``, R-1): ``sample`` is a
    bool, on a single-file input only, never together with ``stored`` (a stored input already
    offers its saved file for download; both would make the sample the run's data)."""
    out = []
    for item in inputs if isinstance(inputs, list) else []:
        if not isinstance(item, dict) or "sample" not in item:
            continue
        where = f"input {item.get('name')!r}"
        if not isinstance(item["sample"], bool):
            out.append(f"{where}: sample must be true or false, got {item['sample']!r}")
        elif item["sample"] and item.get("stored") is True:
            out.append(f"{where}: sample and stored cannot both be true — a stored input "
                       "already offers its saved file for download")
        elif item["sample"] and str(item.get("type") or "").lower() != "file":
            out.append(f"{where}: sample needs a single-file input (type 'file'), got type "
                       f"{item.get('type')!r}")
    return out


__all__ = [
    "ROLES", "ROLE_SAMPLE", "ROLE_STORED", "check_role", "declaration_problems",
    "declared_for_role", "inputs_for_role", "is_sample_input", "is_stored_input",
    "sample_inputs", "stored_inputs",
]
