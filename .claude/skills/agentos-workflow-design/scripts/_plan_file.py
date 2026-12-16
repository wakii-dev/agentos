"""The one plan page of a design (spec agentos-process-design-skill R-26): ``plan.html`` is
updated in place after every step. The page carries its own log, one entry per update, so
the number of an update and what led to it survive the overwrite. Stdlib only.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from _spec_common import E

PLAN = "plan.html"
LOG_ID = "agentos-plan-log"
_OPEN = f'<script type="application/json" id="{LOG_ID}">'


def read_log(path: Path, slug: str) -> list[dict]:
    """The updates so far, oldest first; ``[]`` when there is no page yet. Raises
    ``ValueError`` for a file that is not the plan page of ``slug``: it is never overwritten."""
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    start = text.find(_OPEN)
    if start < 0:
        raise ValueError(f"{path} is not a plan page of this skill; not overwritten")
    start += len(_OPEN)
    doc = json.loads(text[start : text.index("</script>", start)])
    if doc.get("slug") != slug:
        raise ValueError(
            f"{path} is the plan of {doc.get('slug')!r}, not {slug!r}; not overwritten"
        )
    return doc["updates"]


def embed(slug: str, updates: list[dict]) -> str:
    data = json.dumps({"slug": slug, "updates": updates}, ensure_ascii=False)
    return _OPEN + data.replace("<", "\\u003c") + "</script>"


def latest(updates: list[dict]) -> str:
    """The line at the top of the page: which update this is and what was just done."""
    u = updates[-1]
    return f'<p class="muted">Cập nhật lần {u["n"]} · {E(u["at"])} · {E(u["note"])}</p>'


def log_table(updates: list[dict]) -> str:
    rows = "".join(
        f"<tr><td>{u['n']}</td><td>{E(u['at'])}</td><td>{E(u['note'])}</td>"
        f"<td>{E(u['status'])}</td></tr>"
        for u in reversed(updates)
    )
    return (
        f'<h3>Nhật ký cập nhật</h3><div class="table-wrap"><table><tr><th>Lần</th><th>Lúc</th>'
        f"<th>Vừa làm</th><th>Trạng thái</th></tr>{rows}</table></div>"
    )


def write(path: Path, page: str) -> None:
    """Replace the page in one move: a failed write leaves the previous one readable."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(page, encoding="utf-8")
    os.replace(tmp, path)
