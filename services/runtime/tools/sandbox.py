"""Sandbox isolation for high-risk tool execution.

Subprocess isolation with resource limits (CPU/mem/timeout) for risk_level=high|critical.
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 30  # seconds
DEFAULT_MAX_MEMORY_MB = 256


class SandboxError(Exception):
    """Raised when sandbox execution fails."""
    pass


class SandboxResult:
    """Result of sandboxed tool execution."""

    def __init__(self, success: bool, output: Any = None, error: str | None = None, exit_code: int = 0):
        self.success = success
        self.output = output
        self.error = error
        self.exit_code = exit_code


def execute_in_sandbox(
    code: str,
    input_data: dict | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    max_memory_mb: int = DEFAULT_MAX_MEMORY_MB,
) -> SandboxResult:
    """Execute Python code in an isolated subprocess with resource limits.

    Args:
        code: Python code to execute. Must write JSON result to stdout.
        input_data: Input data passed as JSON via stdin.
        timeout: Max execution time in seconds.
        max_memory_mb: Max memory in MB (enforced via ulimit on Unix).

    Returns:
        SandboxResult with success flag, output, and error info.
    """
    # Write code to temp file
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
        f.write(code)
        script_path = f.name

    try:
        # Build command with resource limits
        # Use ulimit for memory on Unix; on Windows, skip resource limits
        if sys.platform != "win32":
            # ulimit -v sets virtual memory limit in KB
            limit_kb = max_memory_mb * 1024
            cmd = [
                "bash", "-c",
                f"ulimit -v {limit_kb} 2>/dev/null; {sys.executable} {script_path}",
            ]
        else:
            cmd = [sys.executable, script_path]

        stdin_data = json.dumps(input_data).encode() if input_data else None

        result = subprocess.run(
            cmd,
            input=stdin_data,
            capture_output=True,
            timeout=timeout,
            text=False,
        )

        stdout = result.stdout.decode("utf-8", errors="replace").strip()
        stderr = result.stderr.decode("utf-8", errors="replace").strip()

        if result.returncode != 0:
            return SandboxResult(
                success=False,
                error=stderr or f"Process exited with code {result.returncode}",
                exit_code=result.returncode,
            )

        # Parse output as JSON
        try:
            output = json.loads(stdout) if stdout else None
        except json.JSONDecodeError:
            output = stdout

        return SandboxResult(success=True, output=output, exit_code=0)

    except subprocess.TimeoutExpired:
        return SandboxResult(success=False, error=f"Execution timed out after {timeout}s", exit_code=-1)
    except OSError as e:
        return SandboxResult(success=False, error=f"Sandbox OS error: {e}", exit_code=-1)
    finally:
        Path(script_path).unlink(missing_ok=True)
