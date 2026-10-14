"""ISO 42001 clause evidence collectors — one module per clause."""

from services.iso42001.operations.clause_4_context import collect_evidence as clause_4
from services.iso42001.operations.clause_5_leadership import collect_evidence as clause_5
from services.iso42001.operations.clause_6_planning import collect_evidence as clause_6
from services.iso42001.operations.clause_7_support import collect_evidence as clause_7
from services.iso42001.operations.clause_8_operation import collect_evidence as clause_8
from services.iso42001.operations.clause_9_performance import collect_evidence as clause_9
from services.iso42001.operations.clause_10_improvement import (
    collect_evidence as clause_10,
)
from services.iso42001.operations.clause_a_controls import collect_evidence as clause_a
from services.iso42001.operations.clause_b_metadata import collect_evidence as clause_b

ALL_CLAUSES = {
    "clause_4_context": clause_4,
    "clause_5_leadership": clause_5,
    "clause_6_planning": clause_6,
    "clause_7_support": clause_7,
    "clause_8_operation": clause_8,
    "clause_9_performance": clause_9,
    "clause_10_improvement": clause_10,
    "clause_a_controls": clause_a,
    "clause_b_metadata": clause_b,
}


def collect_all_evidence() -> list[dict]:
    """Run all clause collectors and return combined evidence list."""
    results = []
    for name, fn in ALL_CLAUSES.items():
        evidence = fn()
        evidence["clause_id"] = name
        results.append(evidence)
    return results
