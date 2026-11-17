"""sheet_row_enrich_lib.py — helpers of the ``sheet_row_enrich`` lane (spec cowork-sheet-row-enrich).

What lives here (the lane script holds the scenarios):

* the Cowork door through the ingress — ``POST /api/uploads`` (``conversation_id``) and
  ``POST /api/chat`` (AI-SDK SSE; cards + text collected), retried on 429 only;
* :func:`install_web_scope` — the simulated host's ORIGIN rule, mirrored from
  ``apps/cowork/src-tauri/src/web_scope.rs`` + ``enforcer.rs::decide_in_bounds`` (the
  shared ``device_e2e_policy.decide`` mirrors only the level rule): ``payload.origin`` and
  EVERY replayed ``navigate`` (``${X}`` resolved from ``dynamic_params``) must be in
  ``allowlist.origins``, or in ``allowlist.read_origins`` when the job's web effect is read
  (``payload.effect == "read"`` + no ``confirm`` + H2 on the steps); a ``download_dir`` must
  sit in a ``read_write`` grant (``grant_miss``) and ``approval.write_effects`` must not be
  ``deny`` (``write_denied``). A denied job is reported ``degraded`` with that reason
  BEFORE any step runs — exactly the host's answer;
* workbook builders for the synthetic sheets, the copy reader, the artifact download
  (presigned GET dialled at loopback with the signed ``Host`` kept, like ``device_e2e_lib.upload``).
"""
from __future__ import annotations

import io
import json
import time
import urllib.parse
from typing import Any

import httpx

import device_e2e_lib as L
import e2e_target as T
from teach_recorded_host import LOGIN_PHASE_END, resolve_value

FILLING_ACTIONS = {"input", "select"}
ARTIFACT_ACTIONS = {"download", "read_text", "capture_page"}
REPLAY_KINDS = {"replay_web", "replay_test"}
BROWSER_KINDS = REPLAY_KINDS | {"record_web", "session_probe", "open_login"}


# ── the Cowork door ──────────────────────────────────────────────────────────

def upload(http: httpx.Client, session: L.Session, conversation: str, filename: str,
           body: bytes) -> httpx.Response:
    return http.post("/uploads", headers=session.headers,
                     data={"conversation_id": conversation},
                     files={"file": (filename, io.BytesIO(body), "application/octet-stream")})


def chat(http: httpx.Client, session: L.Session, conversation: str, message: dict, *,
         turn: str | None = None, key: str | None = None, timeout: float = 300) -> dict:
    """One ``/chat`` turn: ``{status, cards, text, parts, error_body}`` (429 ⇒ wait, retry)."""
    body: dict[str, Any] = {"surface": "cowork", "conversation_id": conversation,
                            "message": message}
    if turn:
        body["turn_id"] = turn
    for _ in range(8):
        headers = {**session.headers, **({"Idempotency-Key": key} if key else {})}
        with http.stream("POST", "/chat", headers=headers, json=body,
                         timeout=timeout) as answer:
            if answer.status_code == 429:
                time.sleep(float(answer.headers.get("Retry-After") or 10))
                continue
            if answer.status_code != 200:
                return {"status": answer.status_code, "cards": [], "text": "", "parts": [],
                        "error_body": answer.read().decode("utf-8", "replace")[:600]}
            parts = []
            for line in answer.iter_lines():
                if line.startswith("data: ") and line[6:] != "[DONE]":
                    try:
                        parts.append(json.loads(line[6:]))
                    except ValueError:
                        continue
        return {"status": 200, "parts": parts, "error_body": "",
                "cards": [p.get("data") or {} for p in parts if p.get("type") == "data-chat_card"],
                "text": "".join(p.get("delta", "") for p in parts if p.get("type") == "text-delta")}
    raise RuntimeError("/chat stayed rate-limited")


def kinds(reply: dict) -> list[str]:
    return [c.get("card") for c in reply["cards"]]


def card(reply: dict, kind: str) -> dict:
    return next((c for c in reply["cards"] if c.get("card") == kind), {})


# ── site grants ──────────────────────────────────────────────────────────────

def grants(http: httpx.Client, session: L.Session) -> list[dict]:
    answer = http.get("/devices/site-grants", headers=session.headers)
    answer.raise_for_status()
    return answer.json()["items"]


def revoke_origin(http: httpx.Client, session: L.Session, origin: str) -> list[dict]:
    """Revoke every live grant of ``origin`` (the person's own); the revoke answers."""
    out = []
    for g in grants(http, session):
        if g["origin"] == origin:
            answer = http.delete(f"/devices/site-grants/{g['grant_id']}", headers=session.headers)
            answer.raise_for_status()
            out.append(answer.json())
    return out


async def wait_pack(machine: L.Machine, predicate, *, timeout: float) -> bool:
    """Until the pack the machine HOLDS satisfies ``predicate`` (pushed on a presence beat)."""
    import asyncio

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if machine.pack is not None and predicate(machine.pack):
            return True
        await asyncio.sleep(0.5)
    return False


def read_origins(pack: dict | None) -> list[str]:
    return list(((pack or {}).get("allowlist") or {}).get("read_origins") or [])


# ── the host's origin rule (web_scope.rs) ────────────────────────────────────

def web_origin(raw: str) -> str | None:
    """``web_scope.rs::web_origin`` — ``scheme://host[:port]`` (default port dropped)."""
    parts = urllib.parse.urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    default = {"http": 80, "https": 443}[parts.scheme]
    try:
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname.encode("idna").decode("ascii").lower()
    return f"{parts.scheme}://{host}" + (f":{port}" if port and port != default else "")


def _same(a: str, b: str) -> bool:
    return a.rstrip("/").lower() == b.rstrip("/").lower()


def web_denial(pack: dict | None, job: dict) -> str | None:
    """``None`` when the host's origin / folder rules let the job run, else the reason."""
    if pack is None or job.get("kind") not in BROWSER_KINDS:
        return None                      # the level rule (device_e2e_policy) handles it
    payload = job.get("payload") or {}
    allow = pack.get("allowlist") or {}
    general, reads = allow.get("origins") or [], allow.get("read_origins") or []
    steps = [s for s in payload.get("steps") or [] if isinstance(s, dict)]
    marker = next((i for i, s in enumerate(steps) if s.get("action") == LOGIN_PHASE_END), -1)
    replayed = steps[marker + 1:] if job.get("kind") in REPLAY_KINDS else []
    actions = [s.get("action") for s in replayed]
    read = (payload.get("effect") == "read" and "confirm" not in payload
            and not any(a in FILLING_ACTIONS for a in actions)
            and not any(s.get("submits") is True for s in replayed)
            and any(a in ARTIFACT_ACTIONS for a in actions))

    def allowed(origin: str | None) -> bool:
        return origin is not None and (any(_same(o, origin) for o in general)
                                       or (read and any(_same(o, origin) for o in reads)))

    params = {str(k): v for k, v in (payload.get("dynamic_params") or {}).items()}
    navigates = []
    for step in replayed:
        if step.get("action") == "navigate":
            try:
                navigates.append(web_origin(resolve_value(str(step.get("url") or ""), params)))
            except RuntimeError:
                navigates.append(None)
    if not allowed(payload.get("origin")) or not all(allowed(o) for o in navigates):
        return "allowlist_miss"
    folder = payload.get("download_dir")
    if folder:
        roots = [g.get("root") for g in pack.get("grants") or [] if g.get("mode") == "read_write"]
        if not any(str(folder).rstrip("/") == str(r).rstrip("/")
                   or str(folder).startswith(str(r).rstrip("/") + "/") for r in roots):
            return "grant_miss"
        if (pack.get("approval") or {}).get("write_effects") == "deny":
            return "write_denied"
    return None


def install_web_scope(machine: L.Machine, denials: list[dict]) -> None:
    """Gate every leased job through :func:`web_denial` (``Machine.accept_job`` hook)."""

    async def accept(job: dict) -> bool:
        reason = web_denial(machine.pack, job)
        if reason is None:
            return True
        denials.append({"job_id": job.get("job_id"), "run_id": job.get("run_id"),
                        "reason": reason, "at": time.time(),
                        "origin": (job.get("payload") or {}).get("origin")})
        await L.report_job(machine, job, status="degraded", degrade_reason=reason)
        return False

    machine.accept_job = accept


# ── files ────────────────────────────────────────────────────────────────────

def workbook(rows: list[dict], headers: list[str]) -> bytes:
    """A plain synthetic xlsx: header row 1, one row per dict (a ``Link`` is a hyperlink)."""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(headers)
    for row in rows:
        ws.append([row.get(h) for h in headers])
        link = row.get("Link")
        if link:
            ws.cell(row=ws.max_row, column=headers.index("Link") + 1).hyperlink = link
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def cells(data: bytes) -> list[list[Any]]:
    """Every cell value of the first sheet (row-major)."""
    import openpyxl

    ws = openpyxl.load_workbook(io.BytesIO(data)).worksheets[0]
    return [[c.value for c in row] for row in ws.iter_rows()]


def sheet_cells(data: bytes) -> list[list[dict]]:
    """Value + hyperlink target + number format of every cell of the first sheet."""
    import openpyxl

    ws = openpyxl.load_workbook(io.BytesIO(data)).worksheets[0]
    return [[{"v": c.value, "link": c.hyperlink.target if c.hyperlink else None,
              "fmt": c.number_format} for c in row] for row in ws.iter_rows()]


def download_artifact(http: httpx.Client, session: L.Session, artifact_id: Any) -> bytes:
    """``GET /artifacts/{id}/download-url`` → the presigned GET at the resolver's dial
    (``e2e_target.dial_url``: the URL itself on public, loopback on nginx), with its Host."""
    answer = http.get(f"/artifacts/{artifact_id}/download-url", headers=session.headers)
    answer.raise_for_status()
    parsed = urllib.parse.urlsplit(answer.json()["url"])
    if "agentops" in (parsed.hostname or ""):
        raise RuntimeError(f"presigned GET names v2: {parsed.hostname}")
    dialled = T.dial_url(answer.json()["url"])
    with httpx.Client(verify=L._ssl_context(), timeout=60.0) as raw:
        got = raw.get(dialled, headers={"Host": parsed.netloc})
    got.raise_for_status()
    return got.content


def run_rows(run_id: str) -> list[dict]:
    """The run's edge jobs (status, degrade reason, error, origin, url) — read-only SQL."""
    raw = L.sql("SELECT coalesce(json_agg(json_build_object('job_id', job_id, 'status', status, "
                "'degrade_reason', degrade_reason, 'error', error, 'step_id', step_id, "
                "'origin', payload->>'origin', 'url', payload->'dynamic_params'->>'url', "
                "'created_at', created_at, 'finished_at', finished_at) ORDER BY created_at), "
                f"'[]') FROM edge_jobs WHERE run_id = '{run_id}'")
    return json.loads(raw or "[]")


def step_rows(run_id: str) -> list[dict]:
    raw = L.sql("SELECT coalesce(json_agg(json_build_object('step_id', step_id, 'status', "
                "status, 'error', error) ORDER BY id), '[]') FROM run_steps "
                f"WHERE run_id = '{run_id}'")
    return json.loads(raw or "[]")
