"""Pin the FE op→skill_type (Tổ) map to the BACKEND canonical (anti-drift).

The teams/new op-chain editor hand-maintains a TypeScript map in
``services/ui/src/pages-next/teamCreation/opChainHelpers.ts``::

    OP_TO_SKILL_TYPE : op-kind → skill_type (Tổ) id      — mirrors the backend builder

This is a duplicated copy of a single backend source of truth, so it can silently
DRIFT (the FE shows "Tổ transform" for a step the backend builds as something else).
This is exactly the two-uncoordinated-tables bug class that ``skill_labels`` +
``test_op_family`` exist to kill — extended here across the FE/BE boundary so a stale
``.ts`` map fails CI.

teams-wizard-coherence **P4/P6a**: the FE's OLD ``PERSONA_BY_OP`` (op-kind → teammate
display NAME) map is RETIRED. An skill's display name is no longer an op→role-title
lookup — Phân tích (pre-build) shows the Tổ/role (op→skill_type, pinned here), and the
BUILT skill (Đề xuất/Đặc tả/graph) shows its PERSONAL name assigned by
``skill_labels.assign_team_display_names`` (P6a). So there is NO FE op→persona map
to pin anymore; only the op→skill_type (Tổ) bridge is pinned below.

BACKEND canonical truth (read live, never hand-copied):

* op→skill_type = inverse path through ``intake_mapper._OP_KIND_TO_SKILL_TYPE`` (the
  10-entry run-time-op→skill_type map; its inverse is pinned by ``test_op_family``).
  An EDITOR transform verb (an *intake* verb the op-chain editor authors) reaches its
  skill_type via ``TRANSFORM_OP_TO_PRIMITIVE[verb]`` → ``_OP_KIND_TO_SKILL_TYPE[op]``.

THE RULE: for EVERY editor TRANSFORM verb (the ``TRANSFORM_OPS`` intake vocabulary)
the FE ``.ts`` map MUST carry the SAME op→skill_type value the backend canonical
resolves. ALIASES (``vlookup`` / ``groupby`` / ``group_by`` / ``pivot_table`` /
``crosstab`` / ``derive_column``) are allowed as EXTRA FE keys (they make the FE editor
tolerant of synonyms) — but an alias that IS present must still agree with the
canonical value for the verb it aliases. Finally, NO FE op may map to a skill_type id
that is not a registered ``skill_type`` (an unregistered Tổ id).

Pure text + regex parse of the ``.ts`` file (no JS runtime) — deterministic, no I/O
beyond reading the source file, safe in mock + live CI alike.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

# NOTE: the backend canonical maps are imported LAZILY inside each helper (not at
# module top-level). The task's invocation runs with ``-o addopts=""``, which strips
# the project's ``--import-mode=importlib`` and makes pytest re-exec
# ``services.runtime.skill_types`` at COLLECTION time (its ``register_skill_type`` calls then
# raise on the second pass). Importing the maps from inside a test body — after the
# module is already cached — sidesteps that pre-existing collection hazard while still
# reading the LIVE canonical (never a hand-copied snapshot). The ``intake_schema``
# catalogs (``KNOWN_SKILL_TYPES``) give us the registered skill-type ids WITHOUT a
# top-level ``skill_types`` import.

# ── Locate the FE source (repo-root-relative, cross-platform) ────────────────────
# This test lives at <root>/services/tests/test_fe_be_op_taxonomy_pin.py, so the repo
# root is two parents up; the .ts file path is then deterministic. Resolving from the
# test file (not cwd) keeps it correct under pytest's rootdir / -n auto workers.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_TS_PATH = _REPO_ROOT / "services" / "ui" / "src" / "pages-next" / "teamCreation" / "opChainHelpers.ts"


# ── FE .ts literal-map extraction (regex, no JS runtime) ─────────────────────────
def _extract_object_literal(ts_text: str, const_name: str) -> dict[str, str]:
    """Parse ``export const <const_name>: Record<string, string> = { ... }`` into a dict.

    Captures the body between the FIRST ``{`` after the declaration and its matching
    ``}`` (brace-balanced so a nested type annotation cannot truncate it), then pulls
    every ``key: 'value'`` / ``"key": "value"`` pair. Comments are stripped first so a
    ``//`` line never leaks a fake pair. Fails loudly if the const is absent (a rename
    of the FE map must update this test, never silently pass an empty dict).
    """
    decl = re.search(rf"export\s+const\s+{re.escape(const_name)}\b[^=]*=\s*\{{", ts_text)
    assert decl, f"FE const {const_name!r} not found in {_TS_PATH} — did the map get renamed?"

    # Brace-balance from the opening '{' captured by the declaration regex.
    start = decl.end() - 1  # index OF the opening brace
    depth = 0
    end = None
    for i in range(start, len(ts_text)):
        ch = ts_text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
    assert end is not None, f"unbalanced braces while parsing {const_name!r} in {_TS_PATH}"
    body = ts_text[start + 1 : end]

    # Strip line comments so `// foo: 'bar'` never yields a phantom pair.
    body = re.sub(r"//[^\n]*", "", body)

    pairs: dict[str, str] = {}
    # key may be bare-ident or quoted; value is a single/double-quoted string literal.
    for m in re.finditer(
        r"""(?:['"]?)([A-Za-z_][A-Za-z0-9_]*)(?:['"]?)\s*:\s*(['"])(.*?)\2""",
        body,
    ):
        pairs[m.group(1)] = m.group(3)
    assert pairs, f"no key:value pairs parsed from FE {const_name!r} — extraction regex stale?"
    return pairs


def _load_fe_maps() -> dict[str, str]:
    """The FE ``OP_TO_SKILL_TYPE`` (Tổ) map — the only op-taxonomy map the FE still keeps
    (the op→persona ``PERSONA_BY_OP`` map was retired in P4/P6a; see the module docstring)."""
    assert _TS_PATH.exists(), f"FE op-chain helper not found at {_TS_PATH}"
    text = _TS_PATH.read_text(encoding="utf-8")
    # ``services/ui`` is the LEGACY v2 frontend: the naming map keeps it in
    # ``exclude_paths`` (not ported — OQ-38 / TD-0407), so the const on disk is still
    # the v2 name. The PIN itself (FE taxonomy ≡ backend registry) is unchanged; only
    # the symbol it reads is. Rename this when B decides the legacy tree's fate.
    return _extract_object_literal(text, "OP_TO_ARCHETYPE")  # naming-ignore: legacy FE const


# ── Canonical resolvers (backend SoT — never hand-copied) ────────────────────────
def _backend_canonical() -> dict[str, Any]:
    """Read the LIVE backend canonical maps (lazy import — see module-level note).

    Returns the pieces this test pins against:
      ``op_to_skill_type``       — ``intake_mapper._OP_KIND_TO_SKILL_TYPE`` (run-time op → Tổ)
      ``transform_op_to_prim``  — ``intake_schema.TRANSFORM_OP_TO_PRIMITIVE`` (verb → op)
      ``transform_ops``         — ``intake_schema.TRANSFORM_OPS`` (the editor verb vocabulary)
      ``known_skill_types``     — ``intake_schema.KNOWN_SKILL_TYPES`` (registered Tổ ids)
    """
    from services.runtime.ai.intake_mapper import _OP_KIND_TO_SKILL_TYPE
    from services.runtime.ai.intake_schema import (
        KNOWN_SKILL_TYPES,
        TRANSFORM_OP_TO_PRIMITIVE,
        TRANSFORM_OPS,
    )

    return {
        "op_to_skill_type": dict(_OP_KIND_TO_SKILL_TYPE),
        "transform_op_to_prim": dict(TRANSFORM_OP_TO_PRIMITIVE),
        "transform_ops": tuple(TRANSFORM_OPS),
        "known_skill_types": tuple(KNOWN_SKILL_TYPES),
    }


def _canonical_skill_type_for_verb(verb: str, be: dict[str, Any]) -> str:
    """SkillType an editor transform verb resolves to, via the backend canonical chain.

    intake verb → run-time op (``TRANSFORM_OP_TO_PRIMITIVE``) → skill_type
    (``_OP_KIND_TO_SKILL_TYPE``). This is the inverse-of-canonical view ``test_op_family``
    already pins on the BE side; we assert the FE map agrees with it.
    """
    op = be["transform_op_to_prim"].get(verb)
    assert op is not None, (
        f"editor transform verb {verb!r} has no run-time primitive — "
        "TRANSFORM_OP_TO_PRIMITIVE drift (verb should be buildable to be an editor op)"
    )
    skill_type = be["op_to_skill_type"].get(op)
    assert skill_type is not None, (
        f"run-time op {op!r} (for verb {verb!r}) missing from _OP_KIND_TO_SKILL_TYPE"
    )
    return skill_type


# ── Tests ────────────────────────────────────────────────────────────────────────
def test_fe_has_every_editor_transform_verb_op_to_skill_type():
    """Every editor TRANSFORM verb is present in FE OP_TO_SKILL_TYPE with the canonical Tổ."""
    be = _backend_canonical()
    fe_arch = _load_fe_maps()
    drift: list[str] = []
    for verb in sorted(be["transform_ops"]):
        expected = _canonical_skill_type_for_verb(verb, be)
        actual = fe_arch.get(verb)
        if actual is None:
            drift.append(f"MISSING op→skill_type: {verb!r} (canonical={expected!r}) absent from FE")
        elif actual != expected:
            drift.append(f"MISMATCH op→skill_type: {verb!r} FE={actual!r} != canonical={expected!r}")
    assert not drift, "FE/BE op→skill_type divergence:\n  " + "\n  ".join(drift)


def test_fe_aliases_agree_with_canonical_skill_type():
    """Any FE skill_type alias (vlookup/groupby/pivot_table/…) must match its verb's Tổ.

    Aliases are allowed as EXTRA FE keys, but a present alias must still resolve to the
    SAME skill_type as the canonical verb it stands for — a stale alias is real drift.
    """
    be = _backend_canonical()
    fe_arch = _load_fe_maps()
    # alias FE op-kind → the canonical intake verb it is a synonym of.
    alias_to_verb = {
        "vlookup": "join",
        "groupby": "group",
        "group_by": "group",
        "derive_column": "derive",
        "pivot_table": "pivot",
        "crosstab": "pivot",
    }
    drift: list[str] = []
    for alias, verb in sorted(alias_to_verb.items()):
        if alias not in fe_arch:
            continue  # alias is optional — only check the ones the FE actually defines
        expected = _canonical_skill_type_for_verb(verb, be)
        if fe_arch[alias] != expected:
            drift.append(
                f"alias {alias!r} (of {verb!r}): FE={fe_arch[alias]!r} != canonical={expected!r}"
            )
    assert not drift, "FE alias→skill_type diverges from canonical:\n  " + "\n  ".join(drift)


def test_fe_skill_types_are_all_registered_skill_types():
    """No FE op may map to a skill_type id that is not a registered skill_type."""
    be = _backend_canonical()
    fe_arch = _load_fe_maps()
    registered = set(be["known_skill_types"])
    unknown = sorted({a for a in fe_arch.values() if a not in registered})
    assert not unknown, (
        f"FE OP_TO_SKILL_TYPE references unregistered skill_type id(s): {unknown} "
        f"(registered skill types: {sorted(registered)})"
    )
