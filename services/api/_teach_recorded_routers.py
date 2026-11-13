"""Routers of spec teach-recorded-workflow-e2e, mounted from ``include_tail_routers``.

Kept out of ``app.py`` (500-LOC budget). Device-side routes (test replays, probes) are
mounted by ``routes_devices`` like every other ``/devices/*`` sub-router.
"""
from __future__ import annotations


def include_teach_recorded_routers(app) -> None:
    from . import (
        routes_notify_recipients,
        routes_run_summary,
        routes_teach_events,
        routes_workflow_param_sets,
        routes_workflow_templates,
    )

    app.include_router(routes_workflow_param_sets.router)
    # spec hr-12-bhxh-decrease-resigned R-11/R-12: stored templates of file inputs.
    app.include_router(routes_workflow_templates.router)
    app.include_router(routes_notify_recipients.router)
    app.include_router(routes_run_summary.router)
    app.include_router(routes_teach_events.router)
