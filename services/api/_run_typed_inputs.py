"""Run-start gate 3 of ``_run_start_service``, a module of its own (that one is at its size
budget): declared numbers typed before any run row, and read by every later gate."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from ..runtime.recording_params import ParamInvalid
from ..runtime.run_param_check import typed_run_inputs


def typed_inputs(definition: Any, inputs: dict | None) -> dict:
    """``run_param_check.typed_run_inputs``; a value that is no number ⇒ the same 422 as a bad
    recording parameter, on its field (``CodedFieldError``, the Portal form reads it)."""
    try:
        return typed_run_inputs(definition, inputs)
    except ParamInvalid as exc:
        raise HTTPException(422, [exc.field_error()]) from exc
