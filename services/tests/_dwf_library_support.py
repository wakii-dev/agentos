"""Test support for the shipped library definitions (factory T-0c, R-19/R-20).

The contract trial itself is production code (``services.runtime.skills.contract_trial``,
TD-1956 — the maintainer CLI runs the same function); this module re-exports it and
adds the pack inventory the tests walk. Synthetic data only (rules §3.2, §9).
"""
from __future__ import annotations

from services.runtime.skills.contract_trial import (  # noqa: F401 — re-exported
    TRIAL_DECISIONS, TRIAL_FACTS, TRIAL_RULES, ContractTrialError, bind_usage,
    contract_trial, decide, rule_trial, trial,
)
from services.runtime.workforce_seed import load_pack

#: Library packs shipped by T-0c (``packs/library-<family>.json``).
LIBRARY_PACKS = ("library-data-warehouse", "library-fund-report", "library-jira-confluence",
                 "library-mail", "library-promotion", "library-ptt-notify", "library-rsa",
                 "library-rules", "library-ssc")
TENANTS = ("fptshop", "long_chau")
MAINTAINER = "maint.sub-0001"


def library_entries() -> list[tuple[str, dict]]:
    """``[(pack_id, entry)]`` over every shipped library pack (validated by the loader)."""
    return [(name, entry) for name in LIBRARY_PACKS for entry in load_pack(name)["skills"]]


def entry_by_id(skill_id: str) -> dict:
    for _, entry in library_entries():
        if entry["skill_id"] == skill_id:
            return entry
    raise KeyError(skill_id)


def mark_tested_everywhere(store, mock) -> int:
    """Trial every shipped pack and record its signature in every tenant (T-0c) —
    through the production runner the maintainer CLI calls (TD-1956)."""
    from services.runtime.skills.contract_trial import trial_library_pack

    done = 0
    for name in LIBRARY_PACKS:
        for item in trial_library_pack(store, load_pack(name), tenants=list(TENANTS),
                                       maintainer_sub=MAINTAINER, mock=mock):
            done += len(item["tenants"])
    return done
