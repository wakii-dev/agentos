"""What a design says, computed once (spec agentos-process-design-skill R-5, R-7, R-10, R-13):
the steps shown, the gaps (new / already there / closed by the live catalog), the open
questions and the overall status. Both renderings use it: the repo spec (``_spec_brief``)
and the process plan page (``gen_plan.py``), so they can never disagree. Pure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import _spec_catalog
import _spec_questions
from _spec_common import open_gaps
from _spec_flow import definition_of
from _spec_view import verdict


def gap_key(g: dict) -> tuple[str, str, str]:
    return (g["layer"], g["subject"], g["status"])


@dataclass
class PlanModel:
    brief: dict
    shown: list[dict]
    gaps: list[dict]
    new_gaps: list[dict]
    old_gaps: list[dict]
    missing: list[dict]  # new missing gaps: the orders
    unknown: list[dict]  # new unknown gaps: become questions
    resolved: list[dict]
    catalog_note: str | None
    questions: list[dict]
    open_questions: int
    states: list[tuple[str, str, int]]
    rep: dict
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def status(self) -> str:
        return self.states[0][0]


def build(
    brief: dict,
    rep: dict,
    *,
    shown: list[dict],
    repo: Any = None,
    base_rep: dict | None = None,
    related: list[str] | None = None,
    catalog: dict | None = None,
    ask_tests: bool = False,
    rule_steps: list[str] | None = None,
    draft_steps: list[dict] | None = None,
    known_roles: set[str] | None = None,
) -> PlanModel:
    env = (rep.get("sources") or {}).get("environment")
    rep, resolved, note = _spec_catalog.apply(
        rep, catalog, tenants=brief["tenants"], environment=env
    )
    libs = [
        str((definition_of(st, repo).get("skill_ref") or {}).get("skill_id") or "") for st in shown
    ]
    blocked = _spec_catalog.blocker_gaps([x for x in libs if x], catalog, brief["tenants"])
    gaps = open_gaps({**rep, "gaps": [*rep.get("gaps", []), *blocked]})
    before = {gap_key(g) for g in (base_rep or {}).get("gaps", []) if g["status"] != "ok"}
    new_gaps = [g for g in gaps if gap_key(g) not in before]
    unknown = [g for g in new_gaps if g["status"] == "unknown"]
    missing = [g for g in new_gaps if g["status"] == "missing"]
    shipped = (repo.workflows.get(brief["wf_id"]) if repo is not None else None) or {}
    questions = _spec_questions.collect(
        brief,
        unknown=unknown,
        related=related,
        shipped_triggers=[t.get("kind") for t in shipped.get("triggers") or []] or None,
        ask_tests=ask_tests,
        rule_steps=rule_steps,
        draft_steps=draft_steps,
        known_roles=known_roles,
    )
    open_n = _spec_questions.open_count(questions)
    return PlanModel(
        brief=brief,
        shown=shown,
        gaps=gaps,
        new_gaps=new_gaps,
        old_gaps=[g for g in gaps if gap_key(g) in before],
        missing=missing,
        unknown=unknown,
        resolved=resolved,
        catalog_note=note,
        questions=questions,
        open_questions=open_n,
        states=verdict(open_n, missing),
        rep=rep,
    )


__all__ = ["PlanModel", "build", "gap_key"]
