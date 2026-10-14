"""Tests for self-healing runbook executor."""
import pytest
from pathlib import Path
from services.runtime.self_healing.runbook_executor import RunbookExecutor


class TestRunbookExecutor:
    def test_parse_runbook(self):
        executor = RunbookExecutor(runbook_dir="docs/runbook/auto")
        steps = executor.parse_runbook(Path("docs/runbook/auto/model-timeout-restart.md"))
        assert len(steps) == 3

    def test_dry_run_execution(self):
        executor = RunbookExecutor(runbook_dir="docs/runbook/auto")
        result = executor.execute("model-timeout-restart.md", dry_run=True)
        assert result.success
        assert all("[DRY-RUN]" in s.output for s in result.steps)

    def test_list_runbooks(self):
        executor = RunbookExecutor(runbook_dir="docs/runbook/auto")
        runbooks = executor.list_runbooks()
        assert "model-timeout-restart.md" in runbooks
        assert "kb-stale-refresh.md" in runbooks
        assert "tenant-cost-overrun-throttle.md" in runbooks

    def test_missing_runbook(self):
        executor = RunbookExecutor(runbook_dir="docs/runbook/auto")
        result = executor.execute("nonexistent.md", dry_run=True)
        assert result.success  # no steps = vacuously true
        assert len(result.steps) == 0

    def test_executions_tracked(self):
        executor = RunbookExecutor(runbook_dir="docs/runbook/auto")
        executor.execute("model-timeout-restart.md", dry_run=True)
        assert len(executor.executions) == 1

    def test_kb_stale_refresh_runbook(self):
        executor = RunbookExecutor(runbook_dir="docs/runbook/auto")
        steps = executor.parse_runbook(Path("docs/runbook/auto/kb-stale-refresh.md"))
        assert len(steps) == 3
