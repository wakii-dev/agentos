"""Canonical governance policy for PII-scoped period datasets.

The UI owns only the user-facing column selection. This boundary attaches the
platform policy identity required by persist/read enforcement without exposing
technical policy keys to end users.
"""
from __future__ import annotations

from typing import Any

DATASET_PII_POLICY_DOMAIN = "platform"
DATASET_PII_POLICY_FEATURE = "period_dataset"


def complete_dataset_pii_policy(policy: Any) -> Any:
    """Attach the canonical dataset policy when columns are selected.

    Explicit scopes are preserved. A half-specified explicit scope is deliberately
    left untouched so the existing fail-closed validators reject it.
    """
    if not isinstance(policy, dict):
        return policy
    completed = dict(policy)
    columns = completed.get("columns")
    # Complete only the legacy/user-facing shape.  Presence of either technical
    # key means the caller attempted an explicit scope; preserve it verbatim so
    # malformed, half-specified, or unknown scopes reach the fail-closed validator.
    if columns and "domain" not in completed and "feature" not in completed:
        completed["domain"] = DATASET_PII_POLICY_DOMAIN
        completed["feature"] = DATASET_PII_POLICY_FEATURE
    return completed


__all__ = [
    "DATASET_PII_POLICY_DOMAIN",
    "DATASET_PII_POLICY_FEATURE",
    "complete_dataset_pii_policy",
]
