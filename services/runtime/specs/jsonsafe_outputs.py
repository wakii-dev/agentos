"""JSON-safe activity transport for interpreter outputs."""
from __future__ import annotations

import json
from typing import Any


def jsonsafe_outputs(outputs: Any, *, run_id: str | None = None,
                     step_id: str | None = None) -> Any:
    """Coerce interpreter outputs to their deterministic Temporal wire shape."""
    try:
        import numpy as np
        import pandas as pd
    except Exception:  # noqa: BLE001 - pandas is present in the service image
        np = pd = None  # type: ignore[assignment]

    from services.runtime.perf import table_transport

    def _safe_key(key: Any) -> Any:
        if isinstance(key, (str, int, float, bool)) or key is None:
            return key
        return str(key)

    def _array_items(value: Any) -> list:
        # A datetime array's ``tolist`` is bare integers: keep its elements (ISO text below).
        return list(value) if value.dtype.kind in "mM" else value.tolist()

    def _is_nat(value: Any) -> bool:
        # #1997 hr-07a: a missing date is null on every path; "NaT" text reads as a filled cell.
        if pd is not None and value is pd.NaT:
            return True
        return (np is not None and isinstance(value, (np.datetime64, np.timedelta64))
                and bool(np.isnat(value)))

    def _arrays_to_lists(value: Any) -> Any:
        if _is_nat(value):
            return None
        if np is not None and isinstance(value, np.ndarray):
            return _arrays_to_lists(_array_items(value))
        if isinstance(value, dict):
            return {key: _arrays_to_lists(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [_arrays_to_lists(item) for item in value]
        return value

    def _coerce(value: Any) -> Any:
        if pd is not None and isinstance(value, pd.DataFrame):
            inline = table_transport.frame_to_inline(value)
            if not table_transport.is_frame_envelope(inline):
                return _coerce(inline)
            # #1886: only list cells (and NaT → None, #1997) change here. The other values of
            # an envelope keep the final ``default=str`` (a Timestamp stays ISO text), which
            # ``_coerce`` would alter.
            return {**inline, "records": _arrays_to_lists(inline["records"])}
        if np is not None and isinstance(value, np.ndarray):
            # #1886: a list cell read back from Parquet; it used to become ``str(value)``, a
            # silent text copy. Arrays only: a numpy scalar keeps its existing text form.
            return _coerce(_array_items(value))
        if pd is not None and isinstance(value, pd.Series):
            return _coerce(value.tolist())
        if _is_nat(value):
            return None  # #1997 hr-07a T-3d: a missing date is null, not ``{}`` / "NaT" text.
        if pd is not None and isinstance(value, (pd.Timestamp, pd.Timedelta)):
            # #1997 hr-07a T-3d: its empty ``__dict__`` made every date cell ``{}``. The text
            # ``default=str`` gives an envelope and a plain ``datetime``, so the paths agree.
            return str(value)
        from services.runtime.operations.base import ReportArtifact
        if isinstance(value, ReportArtifact):
            return _coerce(value.public_dict())
        if isinstance(value, dict):
            return {_safe_key(key): _coerce(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [_coerce(item) for item in value]
        for attr in ("model_dump", "to_dict"):
            fn = getattr(value, attr, None)
            if callable(fn):
                try:
                    return _coerce(fn())
                except Exception:  # noqa: BLE001 - fall through to JSON/string
                    break
        try:
            json.dumps(value)
            return value
        except (TypeError, ValueError):
            if hasattr(value, "__dict__"):
                try:
                    return _coerce(vars(value))
                except Exception:  # noqa: BLE001 - final safe string fallback
                    pass
            return str(value)

    if run_id and step_id:
        outputs = table_transport.spill_if_large(
            outputs, run_id=run_id, step_id=step_id, name="out")
    coerced = _coerce(outputs)
    try:
        return json.loads(json.dumps(coerced, default=str))
    except (TypeError, ValueError):
        return coerced


__all__ = ["jsonsafe_outputs"]
