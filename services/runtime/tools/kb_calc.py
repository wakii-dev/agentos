"""``kb_calc`` — the ONE generic arithmetic tool of the KB lane (#2835).

Fifth member of the table-tool family (:mod:`.kb_table_tools`, which registers it
through ``register_table_tools`` and lists it in ``DB_FREE_TOOLS`` /
``HANDLERS``). It lives in its own module only because ``kb_table_tools`` sits at
its LOC budget.

Why it exists: ``tbl_rate_total`` (rate × quantity) and ``tbl_date_span`` were the
whole calculator vocabulary, and both need a published ``kb_table``. A question
whose figures live in prose ("12 ngày, cộng thêm một ngày cho mỗi 5 năm") or that
asks a difference / a percent uplift / a sum over a count had no deterministic
computation, so the composer either refused or did the math itself and the
verifier (rightly) refused the derived figure (RC #2835).

**The model chooses, the code computes** — as for the other table tools:

* the input is an expression TREE over named operands
  (:mod:`services.runtime.ai.kb_calc_expr`); the model writes only the tree and
  references operands by the ``op_id`` the code offered — the planner fills each
  operand (``value`` · ``source`` · ``chunk_id`` · ``span``) from that code-built
  menu, so no figure in an operand was typed by the model;
* the handler takes no ``conn`` (pure, ``DB_FREE_TOOLS``) and refuses any operand
  without complete provenance;
* whether the total may be STATED is not decided here: the claim layer
  (:mod:`services.runtime.ai.kb_number_grounding`) re-checks every operand's span
  against the admitted evidence and re-computes the total with the same evaluator.
"""
from __future__ import annotations

from typing import Any

from ..ai import kb_calc_expr as expr_mod
from .registry import ToolDescriptor

TOOL_NAME = "kb_calc"

_OPERAND: dict[str, Any] = {
    "type": "object", "required": ["value", "source", "span"],
    "additionalProperties": False,
    "properties": {
        "value": {"type": "number"},
        "source": {"type": "string", "enum": list(expr_mod.SOURCES)},
        "chunk_id": {"type": ["integer", "null"]},
        "span": {"type": "string", "minLength": 1},
    },
}

CALC_INPUT: dict[str, Any] = {
    "type": "object", "required": ["expr"], "additionalProperties": False,
    "properties": {
        "expr": {
            "type": "object",
            "description": (
                "Cây biểu thức. Lá: {\"ref\": \"<op_id>\"} — op_id lấy từ danh sách "
                "toán hạng hệ thống đưa, KHÔNG tự viết số. Nút: {\"op\": phép, "
                "\"args\": [nút…]}; phép ∈ + (2-4 đối số), - , * (2-4), / , % "
                "(phần trăm của: [cơ số, tỉ lệ]) , floor (1 đối số). Tối đa "
                f"{expr_mod.MAX_OPS} phép. Chỉ cộng/trừ các số CÙNG đơn vị: số lần "
                "(thương của hai số cùng đơn vị) phải NHÂN với mức của mỗi lần rồi "
                "mới cộng, không cộng thẳng số lần vào một số có đơn vị."),
        },
        "operands": {
            "type": "object", "additionalProperties": _OPERAND,
            "description": "Do HỆ THỐNG điền từ op_id. Không cần (và không nên) điền.",
        },
        "unit": {"type": "string"},
    },
}
CALC_OUTPUT: dict[str, Any] = {
    "type": "object", "required": ["total", "formula"],
    "properties": {
        "total": {"type": "number"}, "formula": {"type": "string"},
        "operands_used": {"type": "array", "items": {"type": "string"}},
    },
}


def kb_calc(*, expr: Any = None, operands: Any = None, unit: str = "",
            **ignored: Any) -> dict[str, Any]:
    """Evaluate ``expr`` over ``operands`` → ``{total, formula, operands_used}``.

    Raises ``ValueError`` (counted ``invalid_input``) on an unknown operator, an
    operand without provenance, more than :data:`kb_calc_expr.MAX_OPS` operators or
    a division by zero — the planner hands the message back once, then abstains.
    """
    from . import kb_table_tools as kt  # lazy: kb_table_tools imports this module

    kt._drop_smuggled(TOOL_NAME, ignored)
    try:
        total, formula, used = expr_mod.evaluate(expr, operands)
    except expr_mod.CalcError:
        kt._count(TOOL_NAME, kt.OUTCOME_INVALID)
        raise
    kt._count(TOOL_NAME, kt.OUTCOME_OK)
    text = f"{formula} = {expr_mod.number_text(total)}" + (f" {unit}" if unit else "")
    return {"total": expr_mod.as_number(total), "formula": text,
            "operands_used": list(used)}


def calc_descriptor(version: str) -> ToolDescriptor:
    """The registry descriptor (registered by ``kb_table_tools.register_table_tools``)."""
    return ToolDescriptor(
        name=TOOL_NAME,
        description="Tính một biểu thức (+ − × ÷ %, làm tròn xuống) trên các toán hạng "
                    "hệ thống đã trích từ văn bản, bảng hoặc câu hỏi, gọi theo op_id. "
                    "KHÔNG tự viết số.",
        display_name="Tính toán theo số liệu đã trích", category="knowledge",
        version=version, input_schema=CALC_INPUT, output_schema=CALC_OUTPUT,
        risk_level="low", delegation_level="L0", handler=kb_calc)


__all__ = ["CALC_INPUT", "CALC_OUTPUT", "TOOL_NAME", "calc_descriptor", "kb_calc"]
