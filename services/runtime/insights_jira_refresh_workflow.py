"""Refresh of the Jira status behind the ticket dashboard — workflow side (spec
insights-ticket-dashboard §Design 10, #3387).

Orchestration component of the harness. A Temporal Schedule ``insights-jira-refresh`` (every ten
minutes, ``overlap=SKIP``, armed at worker boot by ``activities.insights_jira_refresh.
arm_insights_jira_refresh``) starts :class:`InsightsJiraRefreshWorkflow`, whose one activity
(:data:`REFRESH_ACTIVITY`) runs ``insights_jira_store.refresh_once`` in the worker process. The
schedule, not an in-process loop, is what makes ONE pass run per round whatever the number of
pods, and what keeps a pass from overlapping the next.

Determinism: no clock, no I/O; the activity is named by STRING (same rule as
``coverage_workflow`` / ``kb_lifecycle_daily_workflow``) so the sandbox never imports the activity
module and its DB dependencies; ``test_insights_jira_refresh_job`` pins the literals to the
registered names.
"""
from __future__ import annotations

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

INSIGHTS_JIRA_REFRESH_WORKFLOW = "InsightsJiraRefreshWorkflow"
INSIGHTS_JIRA_REFRESH_SCHEDULE_ID = "insights-jira-refresh"
#: ``activities.insights_jira_refresh`` registers the activity under this name.
REFRESH_ACTIVITY = "insights_jira_refresh"

#: One pass every ten minutes (B 2026-12-18); a pass longer than this is skipped, not stacked.
REFRESH_EVERY = timedelta(minutes=10)
#: Under the interval, so a stuck pass is cut before the next tick is due.
REFRESH_TIMEOUT = timedelta(minutes=9)
REFRESH_RETRY = RetryPolicy(maximum_attempts=2)


@workflow.defn(name=INSIGHTS_JIRA_REFRESH_WORKFLOW)
class InsightsJiraRefreshWorkflow:
    """One tick: read the Jira status of the dashboard's tickets and store it."""

    @workflow.run
    async def run(self) -> dict:
        return await workflow.execute_activity(
            REFRESH_ACTIVITY, start_to_close_timeout=REFRESH_TIMEOUT,
            retry_policy=REFRESH_RETRY)


INSIGHTS_JIRA_REFRESH_WORKFLOWS = [InsightsJiraRefreshWorkflow]

__all__ = ["INSIGHTS_JIRA_REFRESH_SCHEDULE_ID", "INSIGHTS_JIRA_REFRESH_WORKFLOW",
           "INSIGHTS_JIRA_REFRESH_WORKFLOWS", "InsightsJiraRefreshWorkflow", "REFRESH_ACTIVITY",
           "REFRESH_EVERY", "REFRESH_RETRY", "REFRESH_TIMEOUT"]
