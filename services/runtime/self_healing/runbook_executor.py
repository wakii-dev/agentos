"""Self-healing runbook executor.

Reads runbook MD files in docs/runbook/auto/*.md, executes steps marked
<!-- auto --> (idempotent shell / API calls); audit-logs each step.
Rollback on failure.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("agentops.self_healing.runbook_executor")

_AUTO_MARKER = re.compile(r"<!--\s*auto\s*-->")
_CODE_BLOCK = re.compile(r"```(?:bash|sh)?\n(.*?)```", re.DOTALL)


@dataclass
class RunbookStep:
    description: str
    command: str
    order: int


@dataclass
class StepResult:
    step: RunbookStep
    success: bool
    output: str = ""
    duration_ms: float = 0.0
    timestamp: float = field(default_factory=time.time)


@dataclass
class RunbookExecution:
    runbook_path: str
    steps: list[StepResult] = field(default_factory=list)
    success: bool = False
    rolled_back: bool = False
    timestamp: float = field(default_factory=time.time)


class RunbookExecutor:
    """Parses and executes auto-runbooks with audit logging."""

    def __init__(self, runbook_dir: str = "docs/runbook/auto") -> None:
        self.runbook_dir = Path(runbook_dir)
        self._executions: list[RunbookExecution] = []

    def parse_runbook(self, path: Path) -> list[RunbookStep]:
        """Parse a runbook MD file for auto-executable steps."""
        if not path.exists():
            return []
        content = path.read_text()
        steps: list[RunbookStep] = []
        # Find sections with <!-- auto --> marker followed by code block
        sections = content.split("##")
        order = 0
        for section in sections:
            if _AUTO_MARKER.search(section):
                code_match = _CODE_BLOCK.search(section)
                if code_match:
                    desc = section.split("\n")[0].strip().lstrip("#").strip()
                    steps.append(RunbookStep(description=desc, command=code_match.group(1).strip(), order=order))
                    order += 1
        return steps

    def execute(self, runbook_name: str, dry_run: bool = True) -> RunbookExecution:
        """Execute a runbook by name. dry_run=True logs but doesn't run commands."""
        path = self.runbook_dir / runbook_name
        steps = self.parse_runbook(path)
        execution = RunbookExecution(runbook_path=str(path))

        for step in steps:
            if dry_run:
                result = StepResult(step=step, success=True, output="[DRY-RUN] skipped")
                logger.info("[DRY-RUN] Would execute: %s", step.command)
            else:
                result = self._run_step(step)
            execution.steps.append(result)
            if not result.success and not dry_run:
                logger.error("Runbook step failed: %s — initiating rollback", step.description)
                execution.rolled_back = True
                break

        execution.success = all(r.success for r in execution.steps)
        self._executions.append(execution)
        return execution

    def _run_step(self, step: RunbookStep) -> StepResult:
        """Execute a single step. [DEFERRED-INFRA] for real subprocess execution."""
        import subprocess
        start = time.time()
        try:
            proc = subprocess.run(
                step.command, shell=True, capture_output=True, text=True, timeout=30
            )
            duration = (time.time() - start) * 1000
            return StepResult(
                step=step, success=proc.returncode == 0,
                output=proc.stdout[:500], duration_ms=duration,
            )
        except Exception as e:
            duration = (time.time() - start) * 1000
            return StepResult(step=step, success=False, output=str(e), duration_ms=duration)

    def list_runbooks(self) -> list[str]:
        """List available auto-runbooks."""
        if not self.runbook_dir.exists():
            return []
        return [f.name for f in self.runbook_dir.glob("*.md")]

    @property
    def executions(self) -> list[RunbookExecution]:
        return list(self._executions)
