"""PII-scope validation for period-dataset persistence."""
from __future__ import annotations


def resolve_pii_scope(pii_policy, rows: list) -> list[str]:
    """Validate the catalog PII scope without copying raw data into the receipt."""
    from services.runtime.dataset_pii_policy import complete_dataset_pii_policy

    pii_policy = complete_dataset_pii_policy(pii_policy)
    if pii_policy is None:
        return []
    if not isinstance(pii_policy, dict):
        raise ValueError(
            "dataset_persist: catalog pii_policy is malformed (not an object) — fail-closed"
        )
    pii_columns = pii_policy.get("columns") or []
    if not isinstance(pii_columns, list) or not all(
        isinstance(column, str) for column in pii_columns
    ):
        raise ValueError(
            "dataset_persist: pii_policy.columns must be a list of strings — fail-closed"
        )

    domain = pii_policy.get("domain")
    feature = pii_policy.get("feature")
    if bool(domain) != bool(feature):
        raise ValueError(
            "dataset_persist: PII policy must provide both domain and feature — fail-closed"
        )
    if pii_columns and not (isinstance(domain, str) and isinstance(feature, str)):
        raise ValueError(
            "dataset_persist: PII columns require a resolvable domain/feature policy"
        )
    if domain and feature:
        from services.runtime.ai.redactor import PolicyRegistry, UnknownPolicyError

        try:
            PolicyRegistry.get_instance().get(domain, feature)
        except UnknownPolicyError as exc:
            raise ValueError(
                f"dataset_persist: dataset PII policy references redaction "
                f"({domain}/{feature}) that does not resolve — fail-closed, refusing "
                f"to persist PII-scoped data without a known masking policy. {exc}"
            ) from exc

    if pii_columns and rows:
        for index, row in enumerate(rows):
            sample = row if isinstance(row, dict) else {}
            missing = [col for col in pii_columns if col not in sample]
            if missing:
                raise ValueError(
                    f"dataset_persist: pii_policy declares column(s) {missing} absent from "
                    f"frame row {index} — fail-closed (cannot honor PII scope)."
                )
    return pii_columns


__all__ = ["resolve_pii_scope"]
