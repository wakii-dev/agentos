"""Policy DSL — compile + evaluate runtime policies (Phase 4C, T8).

- ``compile_policy(dsl: dict) -> CompiledPolicy`` validates against schema and builds AST.
- ``evaluate(policy, context) -> PolicyDecision`` walks the AST and returns decision.

Registry + starter policies are in ``policy_registry.py``.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match


# ── Schema load + self-check ────────────────────────────────────────────────

_SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "templates" / "_schema" / "policy-dsl.v1.json"
)

if not _SCHEMA_PATH.is_file():
    raise RuntimeError(
        f"Policy DSL schema not found at {_SCHEMA_PATH} — "
        "expected at templates/_schema/policy-dsl.v1.json"
    )

POLICY_SCHEMA: dict[str, Any] = json.loads(
    _SCHEMA_PATH.read_text(encoding="utf-8"),
)

Draft202012Validator.check_schema(POLICY_SCHEMA)
_VALIDATOR = Draft202012Validator(POLICY_SCHEMA)


# ── Exceptions ──────────────────────────────────────────────────────────────


class PolicyValidationError(ValueError):
    def __init__(self, message: str, errors: list[tuple[str, str]] | None = None):
        super().__init__(message)
        self.message = message
        self.errors = errors or []


# ── Compiled AST shapes ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Leaf:
    path: str
    op: str
    value: Any = None
    has_value: bool = True


@dataclass(frozen=True)
class _AllOf:
    children: tuple["CompiledNode", ...]


@dataclass(frozen=True)
class _AnyOf:
    children: tuple["CompiledNode", ...]


@dataclass(frozen=True)
class _Not:
    child: "CompiledNode"


CompiledNode = _Leaf | _AllOf | _AnyOf | _Not


@dataclass(frozen=True)
class CompiledPolicy:
    name: str
    version: str
    description: str
    effect: str
    accountable_role: str
    requires_review: bool
    priority: int
    tags: tuple[str, ...]
    when: CompiledNode
    body_hash: str


@dataclass(frozen=True)
class PolicyDecision:
    effect: str
    policy_name: str
    policy_version: str
    accountable_role: str
    matched: bool
    matched_rules: tuple[str, ...]
    evaluation_trace: tuple[dict[str, Any], ...]
    reason: str
    requires_review: bool
    input_hash: str
    decision_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "effect": self.effect,
            "policy_name": self.policy_name,
            "policy_version": self.policy_version,
            "accountable_role": self.accountable_role,
            "matched": self.matched,
            "matched_rules": list(self.matched_rules),
            "evaluation_trace": [dict(s) for s in self.evaluation_trace],
            "reason": self.reason,
            "requires_review": self.requires_review,
            "input_hash": self.input_hash,
            "decision_hash": self.decision_hash,
        }


# ── compile_policy ──────────────────────────────────────────────────────────


def compile_policy(dsl: Mapping[str, Any]) -> CompiledPolicy:
    if not isinstance(dsl, Mapping):
        raise PolicyValidationError("policy must be an object (got %s)" % type(dsl).__name__)
    errors = list(_VALIDATOR.iter_errors(dict(dsl)))
    if errors:
        best = best_match(errors)
        err_list = [(".".join(str(p) for p in e.absolute_path), e.message) for e in errors]
        raise PolicyValidationError(best.message, err_list)

    when_node = _compile_node(dsl["when"])
    canonical = json.dumps(dict(dsl), sort_keys=True, separators=(",", ":"))
    body_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    return CompiledPolicy(
        name=str(dsl["name"]),
        version=str(dsl["version"]),
        description=str(dsl.get("description", "")),
        effect=str(dsl["effect"]),
        accountable_role=str(dsl["accountable_role"]),
        requires_review=bool(dsl.get("requires_review", False)),
        priority=int(dsl.get("priority", 100)),
        tags=tuple(dsl.get("tags", []) or []),
        when=when_node,
        body_hash=body_hash,
    )


def _compile_node(raw: Any) -> CompiledNode:
    if not isinstance(raw, Mapping):
        raise PolicyValidationError(f"condition node must be an object (got {type(raw).__name__})")
    if "all_of" in raw:
        return _AllOf(tuple(_compile_node(c) for c in raw["all_of"]))
    if "any_of" in raw:
        return _AnyOf(tuple(_compile_node(c) for c in raw["any_of"]))
    if "not" in raw:
        return _Not(_compile_node(raw["not"]))
    has_value = "value" in raw
    return _Leaf(path=str(raw["path"]), op=str(raw["op"]), value=raw.get("value"), has_value=has_value)


# ── evaluate ────────────────────────────────────────────────────────────────

_SENTINEL_MISSING = object()


def evaluate(policy: CompiledPolicy, context: Mapping[str, Any] | None) -> PolicyDecision:
    ctx = dict(context or {})
    trace: list[dict[str, Any]] = []
    matched_rules: list[str] = []

    matched = _eval_node(policy.when, ctx, trace, matched_rules)

    if matched:
        effect = policy.effect
        reason = policy.description or f"{policy.name} matched"
    else:
        effect = "allow"
        reason = f"{policy.name} did not match"

    input_payload = json.dumps(ctx, sort_keys=True, default=str)
    input_hash = hashlib.sha256(input_payload.encode("utf-8")).hexdigest()[:16]

    decision_payload = json.dumps(
        {"name": policy.name, "version": policy.version, "body_hash": policy.body_hash,
         "effect": effect, "matched": matched, "matched_rules": matched_rules, "input_hash": input_hash},
        sort_keys=True,
    )
    decision_hash = hashlib.sha256(decision_payload.encode("utf-8")).hexdigest()[:32]

    return PolicyDecision(
        effect=effect, policy_name=policy.name, policy_version=policy.version,
        accountable_role=policy.accountable_role, matched=matched,
        matched_rules=tuple(matched_rules), evaluation_trace=tuple(trace),
        reason=reason, requires_review=policy.requires_review and matched and effect != "allow",
        input_hash=input_hash, decision_hash=decision_hash,
    )


def _eval_node(node: CompiledNode, ctx: dict[str, Any], trace: list[dict[str, Any]], matched_rules: list[str]) -> bool:
    if isinstance(node, _AllOf):
        results = [_eval_node(c, ctx, trace, matched_rules) for c in node.children]
        out = all(results)
        trace.append({"op": "all_of", "result": out, "children_count": len(results)})
        return out
    if isinstance(node, _AnyOf):
        results = [_eval_node(c, ctx, trace, matched_rules) for c in node.children]
        out = any(results)
        trace.append({"op": "any_of", "result": out, "children_count": len(results)})
        return out
    if isinstance(node, _Not):
        inner = _eval_node(node.child, ctx, trace, matched_rules)
        out = not inner
        trace.append({"op": "not", "result": out, "inner": inner})
        return out
    # leaf
    actual = _resolve_path(ctx, node.path)
    if actual is _SENTINEL_MISSING and node.op != "exists":
        trace.append({"op": node.op, "path": node.path, "result": False, "reason": "missing_path"})
        return False
    result = _apply_op(node.op, actual, node.value)
    trace.append({"op": node.op, "path": node.path, "expected": node.value,
                  "actual": actual if actual is not _SENTINEL_MISSING else None, "result": result})
    if result:
        matched_rules.append(f"{node.path} {node.op} {node.value!r}")
    return result


def _resolve_path(ctx: dict[str, Any], path: str) -> Any:
    cur: Any = ctx
    for part in path.split("."):
        if isinstance(cur, Mapping) and part in cur:
            cur = cur[part]
        else:
            return _SENTINEL_MISSING
    return cur


def _apply_op(op: str, actual: Any, expected: Any) -> bool:
    try:
        if op == "exists":
            return actual is not _SENTINEL_MISSING and actual is not None
        if op == "eq":
            return actual == expected
        if op == "neq":
            return actual != expected
        if op == "gt":
            return _num(actual) > _num(expected)
        if op == "gte":
            return _num(actual) >= _num(expected)
        if op == "lt":
            return _num(actual) < _num(expected)
        if op == "lte":
            return _num(actual) <= _num(expected)
        if op == "in":
            return isinstance(expected, (list, tuple, set, str)) and actual in expected
        if op == "nin":
            return isinstance(expected, (list, tuple, set, str)) and actual not in expected
        if op == "contains":
            if isinstance(actual, (list, tuple, set, str)):
                return expected in actual
            return False
        if op == "matches":
            if not isinstance(expected, str) or not isinstance(actual, str):
                return False
            return re.search(expected, actual) is not None
    except (TypeError, ValueError):
        return False
    return False


def _num(v: Any) -> float:
    if isinstance(v, bool):
        return float(int(v))
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        return float(v)
    raise TypeError(f"cannot coerce {type(v).__name__} → number")


# ── Re-exports for backward compat ─────────────────────────────────────────
# Import registry here so existing `from .policy_dsl import default_registry` works
from .policy_registry import (  # noqa: E402, F401
    PolicyRegistry,
    STARTER_POLICIES,
    default_registry,
)

__all__ = [
    "CompiledPolicy",
    "PolicyDecision",
    "PolicyRegistry",
    "PolicyValidationError",
    "POLICY_SCHEMA",
    "STARTER_POLICIES",
    "compile_policy",
    "default_registry",
    "evaluate",
]
