"""Identity-bound intake dry-run over source sample artifacts already in the session."""
from __future__ import annotations

from typing import Any

from ._intake_definition import dry_run_row_cap, resolve_definition
from ._intake_dry_run import run_dry_run
from ._intake_derive_operand_types import text_arithmetic_derives, text_arithmetic_issues
from ._intake_join_uniqueness import non_unique_join_key_issues, non_unique_join_keys
from ._source_sample_resolver import (
    SourceSampleResolutionError, bind_persisted_samples, load_persisted_samples,
)


def dry_run_persisted_samples(
    spec: dict | None, tenant_id: str, session_id: str, name: str,
    expected: tuple[str | None, bytes] | None = None,
    golden_keys: list[str] | None = None,
    golden_tolerance: float | None = None,
) -> dict[str, Any]:
    """Run against one exact sample set per source; never match a filename stem."""
    if not isinstance(spec, dict):
        return {"ok": False, "issues": ["Chưa có intake để chạy thử."]}
    row_cap = dry_run_row_cap(spec)
    bundle = load_persisted_samples(
        spec, tenant_id, session_id, phase="dry_run", row_cap=row_cap,
    )
    if not bundle.source_files and not bundle.source_values:
        raise SourceSampleResolutionError("MISSING_SOURCE_SAMPLE", "")
    resolved = resolve_definition(spec, tenant_id, name, sample_header=bundle.headers)
    if not resolved.get("ok"):
        return {"ok": False, "issues": list(resolved.get("issues") or [])}
    definition = resolved["definition"]
    bound = bind_persisted_samples(bundle, definition)
    duplicates = non_unique_join_keys(definition, bound.frames_by_source)
    if duplicates:
        return {
            "ok": False,
            "issues": non_unique_join_key_issues(duplicates),
            "join_key_duplicates": duplicates,
        }
    text_math = text_arithmetic_derives(definition, bound.frames_by_source)  # TD-0207
    if text_math:
        return {"ok": False, "issues": text_arithmetic_issues(text_math),
                "text_arithmetic": text_math}
    result = run_dry_run(
        definition, bound.raw_files, expected=expected, golden_keys=golden_keys,
        golden_tolerance=golden_tolerance, frames=bound.frames_by_source,
        row_cap=row_cap, bound_samples=bound,
    )
    # Internal-only handoff: the gate must sign the exact grounded chain that ran,
    # rather than a later build that may resolve columns differently.
    result["_verified_definition"] = definition
    result["source_samples_used"] = [
        {"source_name": name, "files": [f.filename for f in bundle.source_files.get(name, [])]}
        for name in bundle.contracts
        if bundle.source_files.get(name)
    ]
    return result
