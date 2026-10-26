"""Golden runner helpers that drive the platform like the Portal does (factory D-4, D-5).

* **D-5 — file inputs.** A golden writes a file input as its rows (a list of objects, or a
  list of such lists for a ``file[]`` input). The Portal never sends rows: it uploads the
  file (``POST /v2/setup/uploads``) and starts the run with the returned object KEY. The
  runner does the same — it reads the workflow's run-form inputs (``GET /workflows/{id}``,
  ``type`` ``file`` / ``file[]``), writes each table as a CSV and uploads it, so the run
  reads the file through the same upload/tenant-scope/reader path a person's file takes.
  A value that is already a string (a key) is sent as is. A file that is not a table (an
  ``.xlsx`` template, a scan) is written ``{"fixture_file": "<name>"}`` and read from the
  golden set's ``files/`` directory (E2E-4b: HR-08 named a key no tenant owns, refused by
  the object-key scope on the real platform).
* **D-4 — hand-off children.** A ``handoff`` step starts a DETACHED child run and records
  only ``outputs[<id>] = {"handoff": true, "run_id": …}``. :func:`handoff_children` walks
  those (children of children too, bounded) so the case knows every run it caused; the
  mocks count calls per run (``X-AgentOS-Run``) and the score attributes them apart.
"""
from __future__ import annotations

import csv
import io
import mimetypes
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

#: The Portal's upload door (``services/ui-v2/src/lib/api.ts::uploadRunFile``).
UPLOAD_PATH = "/v2/setup/uploads"
FILE_TYPES = {"file": False, "file[]": True}
#: Hand-off chains are short (W2 → W1-04 hand-back); deeper is a loop, not a case.
MAX_HANDOFF_DEPTH = 3

Request = Callable[..., Awaitable[Any]]


#: A golden file input given as a tracked fixture file (not rows): ``{"fixture_file": name}``.
FIXTURE_FILE = "fixture_file"


def _is_table(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(r, dict) for r in value)


def _is_fixture(value: Any) -> bool:
    return isinstance(value, dict) and set(value) == {FIXTURE_FILE} and isinstance(
        value[FIXTURE_FILE], str)


def _is_file_value(value: Any) -> bool:
    return _is_table(value) or _is_fixture(value)


def fixture_bytes(files_dir: Path | None, name: str) -> tuple[str, bytes, str]:
    """``(filename, bytes, content type)`` of a golden fixture file. A name with a path
    part, ``..`` or a leading dot is refused; a missing directory or file fails loud."""
    clean = Path(name).name
    if not clean or clean != name or clean.startswith("."):
        raise ValueError(f"fixture_file {name!r} must be a plain file name")
    if files_dir is None or not (Path(files_dir) / clean).is_file():
        raise ValueError(f"fixture_file {name!r} not found in {files_dir}")
    kind = mimetypes.guess_type(clean)[0] or "application/octet-stream"
    return clean, (Path(files_dir) / clean).read_bytes(), kind


def rows_to_csv(rows: list[dict[str, Any]]) -> bytes:
    """One table → CSV bytes (columns in first-seen order; UTF-8 with BOM for Excel)."""
    columns: list[str] = []
    for row in rows:
        columns.extend(k for k in row if k not in columns)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: "" if row.get(k) is None else row.get(k) for k in columns})
    return buffer.getvalue().encode("utf-8-sig")


async def file_inputs(request: Request, workflow_id: str, user: str) -> dict[str, bool]:
    """``{input name: is_multi}`` of the workflow's file inputs (raises on a refusal)."""
    response = await request("GET", f"/workflows/{workflow_id}", user)
    if response.status_code >= 300:
        raise RuntimeError(f"GET /workflows/{workflow_id} → {response.status_code}")
    out: dict[str, bool] = {}
    for item in (response.json() or {}).get("inputs") or []:
        if isinstance(item, dict) and str(item.get("type")) in FILE_TYPES:
            out[str(item.get("name"))] = FILE_TYPES[str(item.get("type"))]
    return out


async def upload_file_inputs(request: Request, workflow_id: str, user: str,
                             inputs: dict[str, Any], *,
                             files_dir: Path | None = None) -> dict[str, Any]:
    """``inputs`` with every table-valued or fixture-file file input replaced by its
    uploaded key(s). No such input at all ⇒ nothing to upload, no request made."""
    if not any(_is_file_value(v) or (isinstance(v, list) and v
                                     and all(_is_file_value(t) for t in v))
               for v in inputs.values()):
        return inputs
    declared = await file_inputs(request, workflow_id, user)
    out = dict(inputs)
    for name, multi in sorted(declared.items()):
        value = out.get(name)
        items = (value if multi and isinstance(value, list) and value
                 and all(_is_file_value(t) for t in value) else [value])
        if not all(_is_file_value(t) for t in items):
            continue  # a key / path already, or nothing given
        keys = []
        for index, item in enumerate(items):
            upload = (fixture_bytes(files_dir, item[FIXTURE_FILE]) if _is_fixture(item)
                      else (f"{name}-{index + 1}.csv", rows_to_csv(item), "text/csv"))
            files = {"file": upload}
            response = await request("POST", UPLOAD_PATH, user, files=files)
            if response.status_code >= 300:
                raise RuntimeError(f"upload input {name!r} → {response.status_code}: "
                                   f"{response.text[:200]}")
            key = (response.json() or {}).get("key")
            if not isinstance(key, str) or not key:
                raise RuntimeError(f"upload input {name!r}: the platform returned no key")
            keys.append(key)
        out[name] = keys if multi else keys[0]
    return out


def _children_of(run: dict[str, Any]) -> list[str]:
    outputs = run.get("outputs") if run.get("outputs") is not None else run.get(
        "outputs_json")
    found = []
    for value in (outputs or {}).values() if isinstance(outputs, dict) else ():
        if isinstance(value, dict) and value.get("handoff") is True and value.get("run_id"):
            found.append(str(value["run_id"]))
    return found


async def handoff_children(request: Request, run: dict[str, Any], user: str, *,
                           settle: Callable[[str], Awaitable[dict[str, Any] | None]]
                           ) -> list[str]:
    """Every hand-off run the case's run caused (depth ≤ :data:`MAX_HANDOFF_DEPTH`).
    ``settle(run_id)`` waits for a child to end/park and returns it (``None`` = the
    requester cannot read it — still attributed, not walked further)."""
    seen: list[str] = []
    frontier = [(child, 1) for child in _children_of(run)]
    while frontier:
        child, depth = frontier.pop(0)
        if child in seen:
            continue
        seen.append(child)
        settled = await settle(child)
        if settled is not None and depth < MAX_HANDOFF_DEPTH:
            frontier.extend((c, depth + 1) for c in _children_of(settled))
    return seen


__all__ = ["FILE_TYPES", "FIXTURE_FILE", "MAX_HANDOFF_DEPTH", "UPLOAD_PATH", "file_inputs",
           "fixture_bytes", "handoff_children", "rows_to_csv", "upload_file_inputs"]
