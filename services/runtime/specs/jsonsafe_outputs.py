"""JSON-safe activity transport for interpreter outputs."""
from __future__ import annotations

import json
from typing import Any


def jsonsafe_outputs(outputs: Any, *, run_id: str | None = None,
                     step_id: str | None = None) -> Any:
    """Coerce interpreter outputs to their deterministic Temporal wire shape."""
    try:
        import pandas as pd
    except Exception:  # noqa: BLE001 - pandas is present in the service image
        pd = None  # type: ignore[assignment]

    from services.runtime.perf import table_transport

    def _safe_key(key: Any) -> Any:
        if isinstance(key, (str, int, float, bool)) or key is None:
            return key
        return str(key)

    def _coerce(value: Any) -> Any:
        if pd is not None and isinstance(value, pd.DataFrame):
            inline = table_transport.frame_to_inline(value)
            return inline if table_transport.is_frame_envelope(inline) else _coerce(inline)
        if pd is not None and isinstance(value, pd.Series):
            return _coerce(value.tolist())
        from services.runtime.operations.base import ReportArtifact
        if isinstance(value, ReportArtifact):
            return _coerce(value.public_dict())
        if isinstance(value, dict):
            return {_safe_key(key): _coerce(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [_coerce(item) for item in value]
        # ``tolist``: a list cell read back from Parquet is a numpy array — without this it
        # fell through to ``str(value)``, a silent text copy of the table (#1886).
        for attr in ("model_dump", "to_dict", "tolist"):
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
