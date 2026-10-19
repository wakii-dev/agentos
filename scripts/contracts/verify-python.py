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
    run = openapi.Run(
        run_id="run_1",
        workflow_id="wf_1",
        workflow_version_id="wfv_1",
        status=openapi.RunStatus.running,
        started_at="2026-10-15T00:00:00Z",
    )
    if run.workflow_version_id != "wfv_1":
        raise AssertionError("Run did not round-trip workflow_version_id")

    job = schemas.EdgeJob(
        job_id="ej_0123456789abcdef",
        run_id="run_1",
        step_id="read_statement",
        kind=schemas.EdgeJobKind.replay_web,
        payload={},
        status=schemas.EdgeJobStatus.queued,
        timeout_at="2026-10-15T00:30:00Z",
    )
    if job.kind.value != "replay_web":
        raise AssertionError("EdgeJob did not round-trip kind")

    # The decision that `op` is gone is worth asserting, not just documenting:
    # putting an interpreter back on a user's machine would be a policy reversal,
    # and it should fail here first.
    if "op" in {member.value for member in schemas.EdgeJobKind}:
        raise AssertionError("EdgeJobKind must not contain 'op' — no interpreter runs on a user machine")

    print("[contracts/verify-python] ok — models import and construct")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
