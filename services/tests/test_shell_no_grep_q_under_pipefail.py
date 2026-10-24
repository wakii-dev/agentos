"""TD-1148: no ``producer | grep -q`` in shell scripts that run under ``set -o pipefail``.

``grep -q`` exits at the first match; a producer still writing (kubectl, kind, curl, …)
then dies of SIGPIPE, and ``pipefail`` turns a FOUND match into a failure — a
timing-dependent false negative (``local-ca.sh`` reported "kube context kind-agentos not
found" for a context that existed, 2026-10-23). Use ``grep >/dev/null …`` instead: grep
reads the whole stream, so the producer always finishes.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIPE_GREP_Q = re.compile(r"\|\s*grep\s+-[A-Za-z]*q")


def _pipefail_scripts() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "scripts", "infra", ".githooks"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    paths = [ROOT / p for p in out.split() if p.endswith(".sh") or p.startswith(".githooks/")]
    return [p for p in paths if p.is_file() and "pipefail" in p.read_text(errors="replace")]


def test_no_pipe_into_grep_q_under_pipefail():
    offenders = [
        f"{p.relative_to(ROOT)}:{n}: {line.strip()}"
        for p in _pipefail_scripts()
        for n, line in enumerate(p.read_text(errors="replace").splitlines(), 1)
        if PIPE_GREP_Q.search(line) and not line.lstrip().startswith("#")
    ]
    assert not offenders, "use `grep >/dev/null …` (TD-1148):\n" + "\n".join(offenders)


def test_the_guard_catches_the_pattern():
    assert PIPE_GREP_Q.search('kubectl config get-contexts -o name | grep -qx "$K"')
    assert PIPE_GREP_Q.search("printf x | grep -Eiq 'y'")
    assert not PIPE_GREP_Q.search('kubectl get x | grep >/dev/null -x "$K"')
