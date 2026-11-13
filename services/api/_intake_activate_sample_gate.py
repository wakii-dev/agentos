"""Activate-time data checks on the persisted source samples (TD-0205 / TD-0207).

The dry-run refuses a chain whose join key REPEATS (``_intake_join_uniqueness``) — but the
dry-run is not the door that ships. With the per-tenant publish gate OFF (the default) a
team could activate a cartesian reconciliation chain without any dry-run at all, or after a
NEW sample (duplicate keys) replaced the one an old green ran on. This module re-runs the
SAME deterministic checks at activate — always on, independent of the publish gate — against
the durable samples the session holds, and returns contract-shaped issues the always-on
contract gate blocks on (``_teams_contract._HARD_CONTRACT_CODES``):

* ``JOIN_KEY_NOT_UNIQUE`` — a join key repeats in a sample (cartesian join, fabricated rows);
* ``DERIVE_TEXT_ARITHMETIC`` — a derive does arithmetic on a column whose sample is text
  (the chain would die mid-run);
* ``SOURCE_SAMPLE_UNVERIFIED`` — samples exist but cannot be re-read/bound to the chain
  being activated, so the checks above cannot be proven (fail-closed, resolvable by
  re-uploading the sample).

A FETCH source (portal recording / api) with no stand-in sample is not read: its data
comes from the recording replay, never from an upload (the trial resolver skips it for the
same reason), so it is not "a sample that cannot be re-read" and must not fail the gate —
its frame is simply absent from the checks. An UPLOAD source without its durable sample
still fails closed (``SOURCE_SAMPLE_UNVERIFIED``).

No durable sample manifest ⇒ ``[]`` (``NEEDS_SAMPLE_PREFLIGHT`` owns the never-sampled case).
A chain with no join and no derive skips the sample read entirely (nothing to check).
"""
from __future__ import annotations

from typing import Any

from ._intake_derive_operand_types import text_arithmetic_derives, text_arithmetic_issues
from ._intake_join_uniqueness import non_unique_join_key_issues, non_unique_join_keys

_DERIVE_KINDS = frozenset({"derive_column"})


def _needs_sample_check(definition: dict) -> bool:
    """True when the chain has a join or a derive — the only ops these checks judge."""
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec") or {}
        for op in spec.get("operations") or []:
            if not isinstance(op, dict):
                continue
            kind = op.get("kind") or op.get("type")
            params = op.get("params") if isinstance(op.get("params"), dict) else {}
            if kind in _DERIVE_KINDS or (
                kind == "merge" and str(params.get("mode") or "").lower() == "join"
            ) or (kind == "transform" and any(
                isinstance(r, dict) and r.get("type") == "derive"
                for r in params.get("rules") or []
            )):
                return True
    return False


def _issue(code: str, where: str, message: str) -> dict[str, Any]:
    return {"code": code, "severity": "error", "where": where,
            "message": message.lstrip("❌").strip()}


def sample_data_contract_issues(
    sess: dict, tenant_id: str, session_id: str, definition: dict | None,
) -> list[dict[str, Any]]:
    """Blocking contract issues from the persisted samples for the chain being activated."""
    from ._intake_definition import dry_run_row_cap
    from ._intake_routes_helpers import _INTAKE_SPEC_KEY
    from ._source_sample_manifest import normalize_source_samples
    from ._source_sample_resolver import (
        SourceSampleResolutionError, _source_contracts, bind_persisted_samples,
        load_persisted_samples,
    )

    spec = sess.get(_INTAKE_SPEC_KEY) if isinstance(sess, dict) else None
    if not isinstance(spec, dict) or not normalize_source_samples(spec):
        return []
    if not isinstance(definition, dict) or not _needs_sample_check(definition):
        return []
    try:
        manifest = normalize_source_samples(spec)
        contracts = _source_contracts(spec)
        unsampled_fetch = {name for name, c in contracts.items()
                           if c.kind in {"portal", "api"} and name not in manifest}
        bundle = load_persisted_samples(
            spec, tenant_id, session_id, phase="dry_run", row_cap=dry_run_row_cap(spec),
            source_names=(set(contracts) - unsampled_fetch) if unsampled_fetch else None,
        )
        frames = bind_persisted_samples(bundle, definition).frames_by_source
    except SourceSampleResolutionError as exc:
        return [_issue(
            "SOURCE_SAMPLE_UNVERIFIED", "intake.source_samples",
            f"Không đọc lại được dữ liệu mẫu của nguồn '{exc.source_name}' ({exc.code}) để "
            "kiểm tra khóa nối và phép tính trước khi kích hoạt. Hãy tải lại tệp mẫu của "
            "nguồn này rồi chạy thử lại.",
        )]
    issues = [_issue("JOIN_KEY_NOT_UNIQUE", "intake.transforms", text)
              for text in non_unique_join_key_issues(non_unique_join_keys(definition, frames))]
    issues += [_issue("DERIVE_TEXT_ARITHMETIC", "intake.transforms", text)
               for text in text_arithmetic_issues(text_arithmetic_derives(definition, frames))]
    return issues


__all__ = ["sample_data_contract_issues"]
