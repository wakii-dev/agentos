"""Deterministic compatibility compiler for authored safe expressions.

Only source idioms with a provably equivalent closed-vocabulary form are
rewritten.  Everything else is returned unchanged and is rejected by the
shared validator.  This is deliberately a small compatibility edge around the
closed DSL, not an alternate evaluator or an open-ended pandas translator.
"""

from __future__ import annotations

import ast
import copy

from .expr_datetime_rewrite import rewrite_datetime_idioms


def _call(name: str, *args: ast.expr) -> ast.Call:
    return ast.Call(func=ast.Name(id=name, ctx=ast.Load()), args=list(args), keywords=[])


def _dict_get_to_ternary(mapping: ast.Dict, key: ast.expr, default: ast.expr) -> ast.expr:
    """``{k0: v0, k1: v1, ...}.get(key, default)`` → the equivalent nested ternary
    ``v0 if key == k0 else (v1 if key == k1 else ... else default)``.

    Uses ONLY closed-vocabulary nodes (compare + IfExp + the literal values), so an
    LLM's natural dict-lookup idiom (common for a value-mapping rule) becomes valid
    without widening the vocabulary with dict literals or ``.get``. ``key`` is pure
    (a column ref), so repeating it per branch is semantics-preserving; each copy is
    deep-copied to avoid shared-node aliasing in the output tree."""
    result: ast.expr = default
    for k_node, v_node in reversed(list(zip(mapping.keys, mapping.values))):
        test = ast.Compare(
            left=copy.deepcopy(key), ops=[ast.Eq()], comparators=[copy.deepcopy(k_node)]
        )
        result = ast.IfExp(test=test, body=copy.deepcopy(v_node), orelse=result)
    return result


def _imported_module(node: ast.AST, aliases: set[str], import_names: set[str]) -> bool:
    """Whether *node* is a fixed ``__import__('name')`` or bare module name."""
    if isinstance(node, ast.Name):
        return node.id in aliases
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "__import__"
        and len(node.args) == 1
        and not node.keywords
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value in import_names
    )


class _ClosedVocabularyRewriter(ast.NodeTransformer):
    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        # Canonicalize the two common authoring dialects at the compiler boundary.
        # This is semantics-preserving and removes reliance on prompt casing.
        if node.value is True:
            return ast.copy_location(ast.Name(id="true", ctx=ast.Load()), node)
        if node.value is False:
            return ast.copy_location(ast.Name(id="false", ctx=ast.Load()), node)
        if node.value is None:
            return ast.copy_location(ast.Name(id="null", ctx=ast.Load()), node)
        return node

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        func = node.func
        if not isinstance(func, ast.Attribute):
            return node

        # pandas.isnull(x) / __import__('pandas').notnull(x) have the same
        # semantics at our row boundary: NaN/NaT are normalized to None before
        # expression evaluation.  Require exactly one positional argument.
        if (
            func.attr in {"isnull", "isna", "notnull", "notna"}
            and _imported_module(func.value, {"pd", "pandas"}, {"pandas"})
            and len(node.args) == 1
            and not node.keywords
        ):
            helper = "is_null" if func.attr in {"isnull", "isna"} else "not_null"
            return ast.copy_location(_call(helper, node.args[0]), node)

        # Scalar Python string replace maps exactly to the closed helper for
        # its positional forms.  Keyword/regex/pandas-series variants remain
        # untouched and therefore fail loudly instead of changing meaning.
        if (
            func.attr == "replace"
            and len(node.args) in {2, 3}
            and not node.keywords
            and all(
                isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                for arg in node.args[:2]
            )
            and (
                len(node.args) == 2
                or (
                    isinstance(node.args[2], ast.Constant)
                    and isinstance(node.args[2].value, int)
                    and not isinstance(node.args[2].value, bool)
                )
            )
        ):
            return ast.copy_location(_call("text_replace", func.value, *node.args), node)

        # Column access written as ``row.get('col')`` / ``col.get('col')`` is the
        # row-boundary equivalent of the canonical subscript ``row['col']`` — the
        # LLM dict-dialect of the same binding.  Rewrite ONLY the single string
        # literal form on a known binding (``row``/``col``); the 2-arg default form
        # (``.get('col', fallback)``) is NOT equivalent (subscript has no default)
        # and is left untouched to fail loudly.
        if (
            func.attr == "get"
            and isinstance(func.value, ast.Name)
            and func.value.id in {"row", "col"}
            and len(node.args) == 1
            and not node.keywords
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            return ast.copy_location(
                ast.Subscript(
                    value=func.value,
                    slice=ast.Constant(value=node.args[0].value),
                    ctx=ast.Load(),
                ),
                node,
            )

        # A value-mapping written as a dict-literal lookup
        # ``{'Ca 1': 'BO_0815', ...}.get(col['x'], None)`` is how an LLM naturally
        # expresses a map rule. Lower it to the equivalent nested ternary (closed
        # vocabulary) instead of widening the DSL with dict literals + ``.get``.
        # ONLY when every key is a literal (a provably equivalent form); 1 arg → a
        # ``null`` default; 2 args → the given default. Non-literal keys / keyword
        # args are left untouched to fail loudly.
        if (
            func.attr == "get"
            and isinstance(func.value, ast.Dict)
            and func.value.keys
            and all(isinstance(k, ast.Constant) for k in func.value.keys)
            and len(node.args) in {1, 2}
            and not node.keywords
        ):
            default = (
                node.args[1] if len(node.args) == 2
                else ast.Name(id="null", ctx=ast.Load())
            )
            return ast.copy_location(
                _dict_get_to_ternary(func.value, node.args[0], default), node
            )

        return node


def rewrite_safe_idioms(expr: str, known_time_columns: set[str] | None = None) -> str:
    """Compile recognized legacy/Python idioms into the canonical safe DSL.

    The pass is pure, deterministic and idempotent.  Syntax errors and unknown
    constructs are intentionally preserved for the one validator to diagnose.
    """
    if not isinstance(expr, str) or not expr.strip():
        return expr
    datetime_rewritten = rewrite_datetime_idioms(expr, known_time_columns)
    try:
        tree = ast.parse(datetime_rewritten.strip(), mode="eval")
        before = ast.dump(tree, include_attributes=False)
        rewritten = ast.fix_missing_locations(_ClosedVocabularyRewriter().visit(tree))
        if ast.dump(rewritten, include_attributes=False) == before:
            return datetime_rewritten
        return ast.unparse(rewritten)
    except (SyntaxError, TypeError, ValueError):
        return datetime_rewritten


__all__ = ["rewrite_safe_idioms"]
