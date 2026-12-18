"""Tail router registration extracted from ``app.py`` to keep it under the 500-LOC
file-size guardrail (code-health). Registers the two tail routers (admin analyzer,
``/me``) and the Portal v2 BFF facade (``/v2/*``, tầng D of ``docs/specs/portal_v2/``).

Behavior-preserving: called from ``app.py`` at the same point the inline
``app.include_router(...)`` calls used to run (right before ``seed_registries``), and
``app.router.routes`` is re-sorted by ``_sort_routes_static_first`` afterward — so route
match order is identical to the previous inline registration. Router imports are done
INSIDE the function (lazy) to avoid any import cycle at module load.
"""
from __future__ import annotations


def include_tail_routers(app) -> None:
    """Register the tail routers + the /v2 BFF facade on ``app`` (order-preserving)."""
    from . import (
        routes_admin_analyzer,
        routes_guard,
        routes_me,
        routes_runs_reconciliation,
        routes_runs_questions,
        routes_recording_columns,
        routes_recording_params,
        routes_v2_workflows,
        routes_v2_runs,
        routes_v2_runs_inputs,
        routes_v2_sessions,
        routes_v2_sessions_actions,
        routes_v2_setup,
        routes_v2_setup_build,
        routes_v2_setup_validation,
        routes_v2_setup_recordings,
        routes_v2_recording,
    )

    # Moved verbatim from app.py (unchanged order).
    app.include_router(routes_admin_analyzer.router)
    app.include_router(routes_me.router)
    # Content-safety guard admin (spec llm-guardrails T-9) — policy + decision audit.
    # Registered here (not inline in app.py) to keep app.py within its 500-LOC budget.
    app.include_router(routes_guard.router)
    app.include_router(routes_runs_reconciliation.router)
    app.include_router(routes_runs_questions.router)
    # spec kb-learning-loop R-4: conflict re-evaluation (here for the app.py LOC budget).
    from . import routes_kb_conflict_reconcile

    app.include_router(routes_kb_conflict_reconcile.router)
    # spec kb-learning-loop R-3: regression cases + nightly replay runs.
    from . import routes_kb_regression

    app.include_router(routes_kb_regression.router)
    # Engine routes backing the compose-only Portal-v2 recording facade.
    app.include_router(routes_recording_columns.router)
    app.include_router(routes_recording_params.router)
    # spec teach-recorded-workflow-e2e: param sets, notify recipients, run summary, teach events.
    from ._teach_recorded_routers import include_teach_recorded_routers

    include_teach_recorded_routers(app)
    # spec platform-feedback T-4 (AD-2): "Báo lỗi & góp ý" /feedback* — here for the app.py LOC budget.
    # 1d (AD-39): /feedback/export goes FIRST — /feedback/{feedback_id} would capture it.
    from . import routes_feedback, routes_feedback_export

    app.include_router(routes_feedback_export.router)
    app.include_router(routes_feedback.router)
    # spec work-intake T-20/T-21: "Đăng ký Oshin số" /work-intake* — here for the app.py LOC
    # budget. The manage router (/manage, /export) goes FIRST — /work-intake/{intake_id}
    # would capture them; the teach bridge last (T-21, after T-20 in this file).
    from . import routes_work_intake, routes_work_intake_bridge, routes_work_intake_manage

    app.include_router(routes_work_intake_manage.router)
    app.include_router(routes_work_intake.router)
    app.include_router(routes_work_intake_bridge.router)
    # spec kb-chat-mobile-embed T-4: PUBLIC SSO → Keycloak exchange for the mobile chat embed
    # (here for the app.py LOC budget).
    from . import routes_embed_session

    app.include_router(routes_embed_session.router)
    # spec insights-ticket-dashboard T-3/T-4: /insights/departments + /insights/tickets/*
    # (replaces GET /insights/overview; here for the app.py LOC budget).
    from . import routes_insights_platform, routes_insights_tickets

    app.include_router(routes_insights_tickets.router)
    # spec platform-overview-dashboard T-1: GET /insights/platform/summary (admin only).
    app.include_router(routes_insights_platform.router)
    # Portal v2 BFF facade (/v2/*) — compose-only over the engine routers.
    app.include_router(routes_v2_workflows.router)
    app.include_router(routes_v2_runs.router)
    app.include_router(routes_v2_runs_inputs.router)  # spec run-rerun D-2
    app.include_router(routes_v2_sessions.router)
    app.include_router(routes_v2_sessions_actions.router)
    app.include_router(routes_v2_setup.router)
    app.include_router(routes_v2_setup_build.router)
    app.include_router(routes_v2_setup_validation.router)
    app.include_router(routes_v2_setup_recordings.router)
    app.include_router(routes_v2_recording.router)
