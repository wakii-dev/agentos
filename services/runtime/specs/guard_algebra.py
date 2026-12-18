"""Static reading of a step guard's STRUCTURE — what the guard evaluator
(:mod:`.guard`) will decide is not computed here, only what one guard IMPLIES about
another (spec mcp-aegis-jira-confluence R-5).

Harness component (rules.md §0): **Governance**. ``mcp_gate._enforces`` asks: if this
approval is skipped (its guard cleanly false), is the write behind it necessarily
skipped too? For ``write.guard = X and G`` and ``approval.guard = G`` the answer is yes:
every conjunct of the approval's guard is a conjunct of the write's, so a false approval
guard makes the write's guard false. ``X or G`` — or anything that does not contain
every conjunct — proves nothing.

The guard is PARSED (Python expression grammar, the same one ``expr_engine`` evaluates),
never string-matched: ``(A) and B`` and ``A and (B)`` are the same conjuncts, a nested
``and`` is flattened, and an ``or`` is one opaque conjunct. The two guard-only tokens the
evaluator resolves before parsing — the ``a || b`` fallback run and the list-index path
``a.items.0.id`` — are replaced by a placeholder NAMED BY THEIR OWN TEXT, so two
different paths never compare equal (unlike ``guard.neutralize_fallbacks``, which only
needs the expression to parse).

Pure stdlib; never imported by the Temporal workflow body.
"""
from __future__ import annotations

import ast
import hashlib
import re

from .guard import _FALLBACK_RE, _INDEXED_RE, _KEEP, _STRING_RE

_PLACEHOLDER_PREFIX = "agentosref"
_NAME_RE = re.compile(
    rf"(?P<string>{_STRING_RE})|(?P<name>[A-Za-z_][\w.]*(?:\s*\|\|\s*[A-Za-z_][\w.]*)*)")
#: ONE left-to-right pass, string literal FIRST (kept verbatim, as the evaluator's
#: ``guard._TOKEN_RE`` does): a ``||`` or an index path INSIDE a quoted string is text,
#: not a ref — rewriting it would make ``'a || b'`` and ``'a||b'`` the same conjunct
#: while the evaluator reads them as different values (final review Pass 2, P1).
_CANON_RE = re.compile(
    rf"(?P<string>{_STRING_RE})|(?P<ref>{_FALLBACK_RE.pattern}|{_INDEXED_RE.pattern})")


def _placeholder(match: "re.Match[str]") -> str:
    if match.lastgroup == "string":
        return match.group(0)
    token = re.sub(r"\s+", "", match.group(0))
    return _PLACEHOLDER_PREFIX + hashlib.sha256(token.encode()).hexdigest()[:16]


def _flatten(node: ast.AST) -> list[ast.AST]:
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
        out: list[ast.AST] = []
        for value in node.values:
            out.extend(_flatten(value))
        return out
    return [node]


def _conjunct_nodes(expr: str | None) -> list[ast.AST] | None:
    """The top-level AND conjunct nodes of ``expr`` (refs canonicalised), ``None`` when the
    guard is empty or does not parse."""
    text = str(expr or "").strip()
    if not text:
        return None
    text = _CANON_RE.sub(_placeholder, text)
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return None
    return _flatten(tree.body)


def _dump(node: ast.AST) -> str:
    return ast.dump(node, annotate_fields=False)


def guard_conjuncts(expr: str | None) -> frozenset[str] | None:
    """The top-level AND conjuncts of ``expr`` in canonical form, ``None`` when the
    guard is empty or does not parse (nothing can be proven about it)."""
    nodes = _conjunct_nodes(expr)
    return None if nodes is None else frozenset(_dump(node) for node in nodes)


def _negated(nodes: list[ast.AST]) -> set[str]:
    """Canonical form of ``X`` for every conjunct written ``not X``."""
    return {_dump(n.operand) for n in nodes
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not)}


def contradicts(approval_guard: str | None, guard: str | None) -> bool:
    """Can ``guard`` NOT be true while ``approval_guard`` is true — i.e. is a top-level
    conjunct of one the ``not`` of a top-level conjunct of the other (``A and B`` against
    ``not A and C``)? Only that exact shape counts; an ``or`` is one opaque conjunct and
    proves nothing. Empty or unparseable on either side ⇒ ``False``."""
    left, right = _conjunct_nodes(approval_guard), _conjunct_nodes(guard)
    if not left or not right:
        return False
    left_dumps, right_dumps = {_dump(n) for n in left}, {_dump(n) for n in right}
    return bool(_negated(right) & left_dumps) or bool(_negated(left) & right_dumps)


def implied_by(condition: str | None, guard: str | None) -> bool:
    """Does ``guard`` being true REQUIRE ``condition`` to be true — i.e. is every
    conjunct of ``condition`` a conjunct of ``guard``? (``condition`` false ⇒ ``guard``
    false.) Unparseable or empty ⇒ ``False``."""
    need, have = guard_conjuncts(condition), guard_conjuncts(guard)
    return bool(need) and bool(have) and need <= have


def referenced_names(expr: str | None) -> set[str]:
    """Every dotted name ``expr`` reads (``s02a.name``, both operands of ``a || b``),
    as written — string literals and boolean keywords excluded."""
    names: set[str] = set()
    for match in _NAME_RE.finditer(str(expr or "")):
        if match.lastgroup != "name":
            continue
        for operand in match.group(0).split("||"):
            name = operand.strip().rstrip(".")
            if name and name.split(".", 1)[0] not in _KEEP:
                names.add(name)
    return names


def referenced_roots(expr: str | None) -> set[str]:
    """The first segment of every name ``expr`` reads (``s02a.name`` → ``s02a``; both
    operands of ``a || b``) — string literals and boolean keywords excluded."""
    return {name.split(".", 1)[0] for name in referenced_names(expr)}


__all__ = ["contradicts", "guard_conjuncts", "implied_by", "referenced_names", "referenced_roots"]
