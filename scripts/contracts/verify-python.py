#!/usr/bin/env python3
"""verify-python.py — prove the generated pydantic models are usable.

Importing is the weak check: a module can import and still be unusable because
pydantic only resolves forward references and validators when a model is built.
So this also constructs one model per generated file and round-trips a value
through it. A generator upgrade that produces importable-but-broken models gets
caught here instead of in whichever service imports it first.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATED = REPO_ROOT / "contracts" / "generated" / "python"


def load(path: Path):
    spec = importlib.util.spec_from_file_location(f"agentos_contracts_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    # Registered so pydantic can resolve the module's own forward references.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    missing = [name for name in ("openapi_models.py", "schemas.py") if not (GENERATED / name).is_file()]
    if missing:
        print(f"[contracts/verify-python] ERROR — missing generated file(s): {missing}", file=sys.stderr)
        return 1

    openapi = load(GENERATED / "openapi_models.py")
    schemas = load(GENERATED / "schemas.py")

    # One construction per file: forces pydantic to finish building the model.
    health = openapi.HealthStatus(status="ok")
    if health.status != "ok":
        raise AssertionError("HealthStatus did not round-trip status")

    frame = schemas.BffFrame(
        event=schemas.BffFrameEventName("health.ready"),
        data={},
        ts="2026-12-22T00:00:00Z",
    )
    if frame.event.root != "health.ready":
        raise AssertionError("BffFrame did not round-trip event")

    print("[contracts/verify-python] ok — models import and construct")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
