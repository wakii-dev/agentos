"""Plan + open-question sources of the tool contract spec (split from ``_mcp_contracts_model``).

Reads the PUBLISHED onboarding plan (``docs/project/factory-onboarding-plan.html``) for the date
of each workflow, and ``docs/integrations/open-questions-hr-ams.md`` for the open data items.
"""
from __future__ import annotations

import datetime as dt
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PLAN_HTML = ROOT / "docs" / "project" / "factory-onboarding-plan.html"
OPEN_QUESTIONS = ROOT / "docs" / "integrations" / "open-questions-hr-ams.md"


# ── plan + open questions ────────────────────────────────────────────────────────────
class _Rows(HTMLParser):
    """Table rows of the plan: [(cell text, [<code> texts], [<b> texts]) ...]."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[tuple[str, list[str], list[str]]]] = []
        self._cell: list | None = None
        self._tag = ""

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th") and self.rows:
            self._cell = ["", [], []]
        elif tag in ("code", "b"):
            self._tag = tag

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self.rows[-1].append(tuple(self._cell))
            self._cell = None
        elif tag in ("code", "b"):
            self._tag = ""

    def handle_data(self, data):
        if self._cell is None:
            return
        self._cell[0] += data
        if self._tag == "code":
            self._cell[1].append(data)
        elif self._tag == "b":
            self._cell[2].append(data)


def workflow_code(wf_id: str) -> str:
    """Business code of a workflow id (same rule as the onboarding plan generator)."""
    m = re.match(r"wf_ams_(inc|sr)_(\d+)_(\d+)", wf_id)
    if m:
        return f"{m.group(1).upper()}-{m.group(2)}.{m.group(3)}"
    m = re.match(r"wf_hr_(\d+[a-z]?)(?![a-z0-9])", wf_id)  # wf_hr_12a..12d keep distinct codes
    if m:
        return f"WF-HR-{m.group(1)}"
    m = re.match(r"wf_ams_w1_(\d+)", wf_id)
    return f"WF-W1-{m.group(1)}" if m else wf_id


def plan_schedule() -> tuple[dict[str, tuple[str, str]], dict[str, tuple[str, str]]]:
    """({wf_id: (date, dw)}, {code: (blocked reason, dw)}) from the published plan."""
    parser = _Rows()
    parser.feed(PLAN_HTML.read_text(encoding="utf-8"))
    ready, blocked = {}, {}
    for row in parser.rows:
        if len(row) >= 4 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", row[0][0].strip()):
            for code in row[3][1]:
                if code.startswith("wf_"):
                    ready.setdefault(code, (row[0][0].strip(), row[2][0].strip()))
        elif len(row) == 5 and row[1][2] and row[2][0].startswith("chờ"):
            blocked.setdefault(row[1][2][0].strip(), (row[2][0].strip(), row[0][0].strip()))
    return ready, blocked


def working_days_before(day: str, n: int) -> str:
    d = dt.date.fromisoformat(day)
    while n:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d.isoformat()


def open_items() -> list[tuple[str, str]]:
    """(section title, checklist line) of every open data item."""
    out, section = [], ""
    for line in OPEN_QUESTIONS.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        elif line.startswith("- [ ]"):
            out.append((section, line[6:].strip()))
    return out


def _mentions(line: str, server: str, codes: set[str]) -> bool:
    if f"`{server}`" in line or re.search(rf"(?<![\w-]){re.escape(server)}\.", line):
        return True
    for code in codes:
        if re.search(rf"(?<![\w.]){re.escape(code)}(?![\w.])", line):
            return True
        stem = code.rsplit(".", 1)[0]
        if "." in code and re.search(rf"(?<![\w.]){re.escape(stem)}\.x(?![\w.])", line):
            return True
    return False
