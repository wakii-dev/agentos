"""Shared guard: a re-export binding is an import surface, NOT a monkeypatch owner.

Patching a name on a module that merely RE-EXPORTS it (imported it from a defining
owner and never calls it) is invisible to any caller that resolved a *different*
binding of the same object — the patch silently does nothing for them, so a test goes
"green for the wrong reason". Two owners share this hazard:

* **TD-0109** — config getters carved into ``config_llm`` / ``config_integrations`` and
  re-exported by the ``services.api.config_infra`` facade. A test that patches
  ``services.api.config_infra.get_x`` never touches the code that resolves the defining
  module, so the correct patch owner is the defining module.
* **TD-0059 follow-up** — the shared UTC ISO clock ``services.time_utils.utc_now_iso``,
  re-exported under compatibility aliases (``now_iso`` / ``_iso_now`` / ``iso_now`` / …)
  by ~15 store and route modules. Every consumer alias-imports it, so patching *any*
  single binding (an alias OR the SoT itself) fans out to nobody: time must be frozen
  through an injected clock, not a monkeypatch.

Facades are DISCOVERED from the source tree by AST (a pure re-export = an imported name
that is never called in the importing module, i.e. the ``# noqa: F401`` compatibility
shape), never hand-listed, so a new re-export is protected automatically and a genuine
*consumer* that calls the import is left alone.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Sequence


@dataclass(frozen=True)
class ReexportOwner:
    """A module that DEFINES callables which other modules re-export."""

    owner_dotted: str
    public_names: frozenset[str]
    guidance: str
    #: When True the owner itself must not be a monkeypatch target either (every
    #: consumer alias-imported the name, so patching the SoT reaches none of them).
    forbid_direct: bool = False


def module_dotted(path: Path, repo_root: Path) -> str:
    """``…/services/runtime/_store_base.py`` -> ``services.runtime._store_base``."""
    rel = path.resolve().relative_to(repo_root.resolve()).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _resolve_import_from(node: ast.ImportFrom, current_dotted: str) -> str | None:
    """Absolute dotted path a ``from … import …`` targets, resolving relative levels."""
    if node.level == 0:
        return node.module
    parts = current_dotted.split(".")
    base = parts[: len(parts) - node.level]
    if not base:
        return None
    return ".".join(base + ([node.module] if node.module else []))


def _loaded_names(tree: ast.AST) -> set[str]:
    """Every name used in a *load* context (a call, attribute base, etc.)."""
    return {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }


def _pure_reexport_bindings(
    tree: ast.AST, current_dotted: str, owner: ReexportOwner
) -> dict[str, str]:
    """``{name_bound_on_this_module: original_name}`` for owner names imported here and
    NEVER used (pure re-export). A used import is a consumer, not a facade — skipped."""
    used = _loaded_names(tree)
    bindings: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if _resolve_import_from(node, current_dotted) != owner.owner_dotted:
            continue
        for alias in node.names:
            if alias.name not in owner.public_names:
                continue
            bound = alias.asname or alias.name
            if bound not in used:  # imported only to be re-exported
                bindings[bound] = alias.name
    return bindings


def _iter_py(root: Path) -> Iterable[Path]:
    return sorted(root.rglob("*.py"))


def discover_facades(
    owner: ReexportOwner, *, search_root: Path, repo_root: Path
) -> dict[str, dict[str, str]]:
    """``{facade_dotted: {name_on_facade: original_name}}`` for every module under
    ``search_root`` that PURELY re-exports one of ``owner.public_names``."""
    facades: dict[str, dict[str, str]] = {}
    for path in _iter_py(search_root):
        dotted = module_dotted(path, repo_root)
        if dotted == owner.owner_dotted:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:
            continue
        bindings = _pure_reexport_bindings(tree, dotted, owner)
        if bindings:
            facades[dotted] = bindings
    return facades


@dataclass
class _Protected:
    # facade_dotted -> {attr_on_facade: guidance}
    facade: dict[str, dict[str, str]] = field(default_factory=dict)
    # owner_dotted -> {public_name: guidance}  (forbid_direct owners only)
    direct: dict[str, dict[str, str]] = field(default_factory=dict)

    def dotteds(self) -> set[str]:
        return set(self.facade) | set(self.direct)


def _build_protected(
    owners: Sequence[ReexportOwner], *, search_root: Path, repo_root: Path
) -> _Protected:
    prot = _Protected()
    for owner in owners:
        for facade, bindings in discover_facades(
            owner, search_root=search_root, repo_root=repo_root
        ).items():
            slot = prot.facade.setdefault(facade, {})
            for attr in bindings:
                slot[attr] = owner.guidance
        if owner.forbid_direct:
            prot.direct[owner.owner_dotted] = {n: owner.guidance for n in owner.public_names}
    return prot


def _facade_local_names(tree: ast.AST, protected_dotteds: set[str]) -> dict[str, str]:
    """``{local_name_in_this_file: protected_dotted}`` for module-object patch form."""
    local: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in protected_dotteds:
                    local[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                if full in protected_dotteds:
                    local[alias.asname or alias.name] = full
    return local


def scan_source(src: str, rel: str, prot: _Protected) -> list[str]:
    """Offenders (``rel:line: …``) for one source string. Pure — the unit-test seam."""
    tree = ast.parse(src)
    local = _facade_local_names(tree, prot.dotteds())
    offenders: list[str] = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "setattr"
            and len(node.args) >= 2
        ):
            continue
        target, attr_arg = node.args[0], node.args[1]
        dotted: str | None = None
        attr: str | None = None
        if isinstance(target, ast.Constant) and isinstance(target.value, str):
            dotted, _, attr = target.value.rpartition(".")
        elif (
            isinstance(target, ast.Name)
            and target.id in local
            and isinstance(attr_arg, ast.Constant)
            and isinstance(attr_arg.value, str)
        ):
            dotted, attr = local[target.id], attr_arg.value
        if dotted is None or attr is None:
            continue
        guidance: str | None = None
        if dotted in prot.facade and attr in prot.facade[dotted]:
            guidance = prot.facade[dotted][attr]
        elif dotted in prot.direct and attr in prot.direct[dotted]:
            guidance = prot.direct[dotted][attr]
        if guidance is not None:
            offenders.append(f"{rel}:{node.lineno}: monkeypatch {dotted}.{attr} — {guidance}")
    return offenders


def wrong_owner_monkeypatch_offenders(
    owners: Sequence[ReexportOwner],
    *,
    test_root: Path,
    repo_root: Path,
    search_root: Path | None = None,
) -> list[str]:
    """Scan ``test_root`` for ``monkeypatch.setattr`` calls that target a re-export
    binding (string-dotted-path OR module-object form) instead of the defining owner."""
    prot = _build_protected(
        owners, search_root=search_root or (repo_root / "services"), repo_root=repo_root
    )
    offenders: list[str] = []
    for path in _iter_py(test_root):
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
        try:
            offenders += scan_source(path.read_text(encoding="utf-8"), rel, prot)
        except SyntaxError:
            continue
    return sorted(offenders)


__all__ = [
    "ReexportOwner",
    "module_dotted",
    "discover_facades",
    "scan_source",
    "wrong_owner_monkeypatch_offenders",
]
