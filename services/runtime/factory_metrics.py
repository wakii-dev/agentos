"""Digital-worker factory metrics (factory spec R-17 / T-7).

Harness component (rules.md §0): **Observability**. Two counters, bounded labels only:

* ``agentos_factory_runs_total{worker,workflow,trigger,outcome}`` — every run door
  (chat, schedule, ticket, handoff) counts ``started`` / ``refused``; the run engine
  counts ``succeeded`` / ``failed`` at the end.
* ``agentos_factory_suggestions_total{workflow,decision}`` — what a person did with a
  suggest-mode proposal (``accepted`` / ``edited`` / ``rejected``).

Label hygiene (R-12 / §6.7): a label is a registry id or a closed enum, never a person,
a credential id, a PAT or free text. Anything outside the id alphabet or the enum
collapses to ``other``; chat-compiled ephemeral workflows (``wf_eph_<random>``) collapse
to ``ephemeral`` so a label set cannot grow per chat turn.
"""
from __future__ import annotations

import re

from prometheus_client import Counter

TRIGGERS: tuple[str, ...] = ("chat", "schedule", "ticket", "handoff", "manual")
RUN_OUTCOMES: tuple[str, ...] = ("started", "refused", "succeeded", "failed")
DECISIONS: tuple[str, ...] = ("accepted", "edited", "rejected")
OTHER = "other"
_EPHEMERAL_PREFIX = "wf_eph_"
#: Registry ids: workflow / worker ids incl. shared instances ``<id>.<tenant>``.
_ID = re.compile(r"^[a-z][a-z0-9_.-]{0,95}$")

FACTORY_RUNS = Counter(
    "agentos_factory_runs_total",
    "Digital-worker runs by worker, workflow, trigger and outcome",
    ["worker", "workflow", "trigger", "outcome"],
)
FACTORY_SUGGESTIONS = Counter(
    "agentos_factory_suggestions_total",
    "Suggest-mode proposals by workflow and what the person decided",
    ["workflow", "decision"],
)


def _id_label(value: object, *, empty: str = "none") -> str:
    text = str(value or "").strip()
    if not text:
        return empty
    if text.startswith(_EPHEMERAL_PREFIX):
        return "ephemeral"
    return text if _ID.match(text) else OTHER


def _enum(value: object, allowed: tuple[str, ...]) -> str:
    text = str(value or "").strip().lower()
    return text if text in allowed else OTHER


def run_labels(*, worker: object, workflow: object, trigger: object,
               outcome: object) -> tuple[str, str, str, str]:
    """The sanitized label tuple (exposed for tests and for callers that log it)."""
    return (_id_label(worker), _id_label(workflow), _enum(trigger, TRIGGERS),
            _enum(outcome, RUN_OUTCOMES))


def record_run(*, worker: object, workflow: object, trigger: object, outcome: object) -> None:
    """Count one run event. Never raises: a metric must not fail a run door."""
    try:
        FACTORY_RUNS.labels(*run_labels(worker=worker, workflow=workflow, trigger=trigger,
                                        outcome=outcome)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


def record_suggestion(*, workflow: object, decision: object) -> None:
    """Count one suggest-mode decision. Never raises."""
    try:
        FACTORY_SUGGESTIONS.labels(_id_label(workflow), _enum(decision, DECISIONS)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


__all__ = [
    "DECISIONS", "FACTORY_RUNS", "FACTORY_SUGGESTIONS", "RUN_OUTCOMES", "TRIGGERS",
    "record_run", "record_suggestion", "run_labels",
]
