"""Imported first by every script of this skill: its output is UTF-8 on every OS.

On Windows a pipe (Git Bash, an agent's shell, ``> file``, the answers pasted on stdin)
uses the ANSI code page, which cannot carry Vietnamese text: a print raises
UnicodeEncodeError and pasted answers are read wrongly. Importing this module is the whole job.
"""

from __future__ import annotations

import sys

for _stream in (sys.stdin, sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")
