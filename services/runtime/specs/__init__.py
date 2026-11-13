"""Worker-fidelity package — capture → execute → verify.

Implements the architecture in
``docs/specs/skill-fidelity-capture-execute-verify.html``:

- ``expr_engine`` (R-04) — hardened sandboxed expression evaluator. The single
  approved path for evaluating user/LLM-authored expressions (operation params,
  step guards, derived fields, acceptance criteria). Replaces the raw ``eval()``
  in ``executor.py``.

Later bricks (operation registry, interpreter, skill-spec schema/validator,
code-gen sandbox) land in sibling modules under this package.
"""

from .expr_engine import (
    ExprEngine,
    ExprError,
    ExprLimitError,
    ExprSecurityError,
    ExprSyntaxError,
    check_expr,
    evaluate,
    evaluate_bool,
)

# IMPORTANT — DO NOT eagerly ``from .validator import …`` here.
#
# ``validator`` imports ``jsonschema`` → ``attrs``, and ``attrs`` calls
# ``platform.python_implementation()`` AT IMPORT TIME. Inside the Temporal
# workflow sandbox that triggers ``RestrictedWorkflowAccessError`` → the
# workflow task fails and RETRIES FOREVER (the guard-hang P1). The workflow body
# reaches this package via the lazy in-workflow ``from .specs.guard import
# eval_guard`` (workflow.py ``_eval_guard``); importing the ``specs`` package
# runs THIS ``__init__``, so an eager validator import here poisons the
# otherwise-clean guard path (``specs.guard`` → ``specs.expr_engine`` →
# ``simpleeval``, all sandbox-safe — no ``platform``/``attrs``/``jsonschema``).
#
# The validator re-exports stay AVAILABLE for non-sandbox callers
# (``from services.runtime.specs import validate_skill_spec``) via PEP 562 lazy
# ``__getattr__`` below — they are imported only on FIRST ACCESS, never at
# package-import time. Production code already imports the validator from the
# submodule (``from .validator import validate_skill_spec``), so the package-top
# names are convenience aliases only.
_VALIDATOR_EXPORTS = frozenset({"SpecError", "ValidationResult", "validate_skill_spec"})


def __getattr__(name: str):  # PEP 562 — lazy module attribute resolution
    """Resolve the validator re-exports on first access (NOT at import time).

    Keeps ``from services.runtime.specs import validate_skill_spec`` working for
    non-sandbox callers while ensuring importing this package (e.g. via
    ``from .specs.guard import eval_guard`` inside the Temporal workflow sandbox)
    never pulls ``jsonschema``/``attrs`` — see the note above.
    """
    if name in _VALIDATOR_EXPORTS:
        from . import validator

        return getattr(validator, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | _VALIDATOR_EXPORTS)


__all__ = [
    "ExprEngine",
    "ExprError",
    "ExprLimitError",
    "ExprSecurityError",
    "ExprSyntaxError",
    "check_expr",
    "evaluate",
    "evaluate_bool",
    "SpecError",
    "ValidationResult",
    "validate_skill_spec",
]
