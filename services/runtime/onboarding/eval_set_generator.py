"""Eval golden-set generator — generates synthetic eval set from sample data.

Produces input → expected output pairs based on inferred transformer logic.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("agentops.onboarding.eval_set_generator")


@dataclass
class EvalPair:
    input_data: dict[str, Any]
    expected_output: dict[str, Any]
    test_type: str  # transform, detect, validate
    description: str = ""


@dataclass
class EvalSet:
    pairs: list[EvalPair] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "pairs": [
                {
                    "input_data": p.input_data,
                    "expected_output": p.expected_output,
                    "test_type": p.test_type,
                    "description": p.description,
                }
                for p in self.pairs
            ],
            "metadata": self.metadata,
            "count": len(self.pairs),
            "summary": self.summary,
        }


def _generate_transform_pairs(
    columns: list[dict[str, Any]],
    transformers: list[dict[str, Any]],
) -> list[EvalPair]:
    """Generate eval pairs for transformer validation."""
    pairs = []
    for transformer in transformers:
        col_name = transformer.get("column", "")
        t_type = transformer.get("type", "")
        col_info = next((c for c in columns if c.get("name") == col_name), None)
        if not col_info:
            continue

        if t_type == "date_normalizer":
            pairs.append(EvalPair(
                input_data={col_name: "2024/01/15"},
                expected_output={col_name: "2024-01-15T00:00:00+07:00"},
                test_type="transform",
                description=f"Date normalization for {col_name}",
            ))
            pairs.append(EvalPair(
                input_data={col_name: "15-01-2024"},
                expected_output={col_name: "2024-01-15T00:00:00+07:00"},
                test_type="transform",
                description=f"Date normalization (DD-MM-YYYY) for {col_name}",
            ))
        elif t_type == "pii_redactor":
            pii_type = transformer.get("pii_type", "")
            if pii_type == "email":
                pairs.append(EvalPair(
                    input_data={col_name: "user@example.com"},
                    expected_output={col_name: "«EMAIL_1»"},
                    test_type="transform",
                    description=f"Email redaction for {col_name}",
                ))
            elif pii_type == "phone":
                pairs.append(EvalPair(
                    input_data={col_name: "0912345678"},
                    expected_output={col_name: "«PHONE_1»"},
                    test_type="transform",
                    description=f"Phone redaction for {col_name}",
                ))
    return pairs


def _generate_detection_pairs(
    columns: list[dict[str, Any]],
    detectors: list[dict[str, Any]],
) -> list[EvalPair]:
    """Generate eval pairs for anomaly detection validation."""
    pairs = []
    for detector in detectors:
        col_name = detector.get("column", "")
        col_info = next((c for c in columns if c.get("name") == col_name), None)
        if not col_info or col_info.get("dtype") not in ("integer", "float"):
            continue
        # Normal value → no anomaly
        pairs.append(EvalPair(
            input_data={col_name: 100},
            expected_output={"anomaly": False, "column": col_name},
            test_type="detect",
            description=f"Normal value for {col_name}",
        ))
        # Extreme value → anomaly
        pairs.append(EvalPair(
            input_data={col_name: 999999999},
            expected_output={"anomaly": True, "column": col_name},
            test_type="detect",
            description=f"Outlier value for {col_name}",
        ))
    return pairs


def _generate_validation_pairs(columns: list[dict[str, Any]]) -> list[EvalPair]:
    """Generate eval pairs for data validation."""
    pairs = []
    for col in columns:
        if col.get("dtype") == "integer":
            pairs.append(EvalPair(
                input_data={col["name"]: "not_a_number"},
                expected_output={"valid": False, "column": col["name"], "error": "type_mismatch"},
                test_type="validate",
                description=f"Type validation for {col['name']}",
            ))
        if col.get("null_count", 0) == 0:
            pairs.append(EvalPair(
                input_data={col["name"]: None},
                expected_output={"valid": False, "column": col["name"], "error": "null_not_allowed"},
                test_type="validate",
                description=f"Null validation for {col['name']}",
            ))
    return pairs[:5]  # Limit


def generate_eval_set(
    profile_dict: dict[str, Any],
    skeleton_dict: dict[str, Any],
) -> EvalSet:
    """Generate synthetic eval golden set from profile + skeleton.

    Args:
        profile_dict: DataProfile.to_dict() output
        skeleton_dict: DomainPack.to_dict() output

    Returns:
        EvalSet with input/output pairs
    """
    columns = profile_dict.get("columns", [])
    transformers = skeleton_dict.get("transformers", [])
    detectors = skeleton_dict.get("detectors", [])

    pairs: list[EvalPair] = []
    pairs.extend(_generate_transform_pairs(columns, transformers))
    pairs.extend(_generate_detection_pairs(columns, detectors))
    pairs.extend(_generate_validation_pairs(columns))

    summary = (
        f"Generated {len(pairs)} eval pairs: "
        f"{sum(1 for p in pairs if p.test_type == 'transform')} transform, "
        f"{sum(1 for p in pairs if p.test_type == 'detect')} detect, "
        f"{sum(1 for p in pairs if p.test_type == 'validate')} validate"
    )

    return EvalSet(
        pairs=pairs,
        metadata={
            "source_columns": len(columns),
            "transformers_count": len(transformers),
            "detectors_count": len(detectors),
        },
        summary=summary,
    )
