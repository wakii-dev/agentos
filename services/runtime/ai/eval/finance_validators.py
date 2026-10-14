"""Finance-domain narrative validators for R4 (anomaly) and R5 (summary)."""
from __future__ import annotations

from .grounding import extract_atomic_claims, verify_against_fact_pack
from .harness import EvalCase, EvalResult


def finance_narrative_validator(case: EvalCase, narrative_text: str) -> EvalResult:
    """Validate R4/R5 narrative against fact_pack and expected constraints.

    Checks:
    1. Extract atomic claims from narrative
    2. Verify against fact_pack (grounding)
    3. must_mention values present
    4. must_recommend_from contains at least one recommendation
    5. Word count constraints
    """
    errors: list[str] = []
    expected = case.expected
    fact_pack = case.fact_pack or {}

    # Word count
    words = narrative_text.split()
    word_count = len(words)
    min_wc = expected.get("min_word_count", 0)
    max_wc = expected.get("max_word_count", 10000)
    if word_count < min_wc:
        errors.append(f"word_count={word_count} < min={min_wc}")
    if word_count > max_wc:
        errors.append(f"word_count={word_count} > max={max_wc}")

    # must_mention
    must_mention = expected.get("must_mention", [])
    for mention in must_mention:
        if mention not in narrative_text:
            errors.append(f"missing must_mention: {mention}")

    # must_recommend_from
    must_rec = expected.get("must_recommend_from", [])
    if must_rec:
        found_any = any(rec in narrative_text for rec in must_rec)
        if not found_any:
            errors.append(f"no recommendation from: {must_rec}")

    # Grounding verification
    claims = extract_atomic_claims(narrative_text)
    verification = verify_against_fact_pack(claims, fact_pack)
    grounding_violation = verification.violation_rate > 0

    if verification.ungrounded:
        for claim in verification.ungrounded:
            errors.append(f"ungrounded claim: {claim.kind}={claim.value}")

    # Score: proportion of checks passed
    total_checks = len(must_mention) + (1 if must_rec else 0) + 2  # +2 for word count bounds
    failed_checks = len([e for e in errors if "ungrounded" not in e])
    score = max(0.0, 1.0 - (failed_checks / max(total_checks, 1)))

    passed = len(errors) == 0
    return EvalResult(
        case_id=case.case_id,
        passed=passed,
        grounding_violation=grounding_violation,
        score=score,
        actual={"word_count": word_count, "claims_total": verification.total_claims, "grounded": verification.grounded_count},
        errors=errors,
    )
