"""teach_recorded_v2.py — the ``teach_recorded`` lanes under the compose v2 protocol.

Spec ``teach-compose-v2`` (D-11 protocol, R-14 tenant switch) + ``teach-recorded-workflow-e2e``
T-1. A session's composer is the version the product STAMPED on it when it was created
(``team_sessions.data.compose_version``, set from the tenant flag ``teach.compose_v2``) — the
lane reads that stamp (:func:`protocol_of`) and never decides it.

* **v1** (stamp absent / ``v1``): unchanged — the analysis double + ``propose``.
* **v3** (lesson, ``teach-compose-v2`` T-24/T-25): the same session start as v2 (description,
  files, ``propose`` = the plan), then the lesson is taught through the D-29 doors by the
  golden simulated student (``teach_compose_run.run_lesson`` / ``teach_compose_student`` —
  reused, not re-typed) on the variant's lesson script (``sites_config.json``
  ``<variant>.v3_lesson``, golden ``cases_v3`` dialect: per-skill expected tables, wiring,
  exam ``expected_result``). The lane passes only on an exam PASS; a variant without a script
  fails loud (an expected table is golden data, written independently — never derived here).
* **v2**: the person's own words drive the composer, the way the golden v2 runner drives it
  (``services.runtime.ai.eval.teach_compose_run`` / ``teach_compose_run_v2`` — reused, not
  re-typed): ``POST /teach/from-requirement`` with the description the analysis double was
  written from (``_description`` of the fixture — the person's text, never model text),
  the person's sample files uploaded AS THEY ARE through the Portal's two upload calls,
  ``propose``, then scripted answers (``sites_config.json`` ``<variant>.v2_answers``,
  golden answer format) to the questions the draft raises.

Grading stays the SAME business structure (``draft_structure`` applied to the analysis
double: top nodes, maps, device steps, server nodes) and is element-id agnostic: v2 ids are
minted by the platform, so only counts, node types, edges and card shapes are compared.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import httpx

import device_e2e_lib as L

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from services.runtime.ai.eval import teach_compose_run as RUNNER  # noqa: E402
from services.runtime.ai.eval import teach_compose_run_v2 as V2  # noqa: E402

V1, V2_PROTOCOL, V3_PROTOCOL = "v1", "v2", "v3"
#: Wall-clock bounds of one v2 compose (self-hosted model; the runner's own defaults).
ANALYZE_TIMEOUT_S, POLL_S, MAX_ROUNDS = 300.0, 2.0, 3
_CONTENT_TYPES = {".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                  ".csv": "text/csv"}


def protocol_of(ctx: dict, sid: str) -> str:
    """The composer version the product stamped on session ``sid`` (missing ⇒ ``v1``)."""
    stamp = L.sql(f"SELECT coalesce(data->>'compose_version', '') FROM team_sessions "
                  f"WHERE id = '{sid}' AND tenant_id = '{ctx['tenant']}'").strip()
    if stamp not in ("", V1, V2_PROTOCOL, V3_PROTOCOL):
        raise RuntimeError(f"session {sid} carries an unknown compose_version {stamp!r}")
    return stamp or V1


class LaneTeachClient(RUNNER.TeachClient):
    """The golden runner's client on the lane's own login (Keycloak session that renews
    itself) instead of a second ``/auth/login`` — same ``call`` / ``sse`` / retries."""

    def __init__(self, http: httpx.AsyncClient, token: L.Session) -> None:
        super().__init__(http, L.API, "", "")
        self._lane_token = token

    async def headers(self) -> dict[str, str]:
        return {**self._lane_token.headers, "accept-language": "vi"}


def sample_files(variant: dict) -> list[tuple[str, Path]]:
    """``(name the person's system gives the file, fixture path)`` — one sample per source:
    the first row of the list (portal) and the report download."""
    portal = variant["portal"]["accounts"][0]["file"]
    return [(variant["portal_filename"], REPO / portal),
            (variant["report"]["filename"], REPO / variant["report"]["account"]["file"])]


async def upload_files(client: LaneTeachClient, sid: str, files: list[tuple[str, Path]],
                       rec: dict) -> bool:
    """The Portal's two upload calls (``teachApi.uploadSample``) with the file bytes as the
    person has them — header detection is the product's job, never pre-cleaned here."""
    for name, path in files:
        kind = _CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
        body = path.read_bytes()
        up = await client.call("POST", "/v2/setup/uploads", data={
            "session_id": sid, "input_name": name, "content_kind": "table"},
            files={"file": (name, body, kind)})
        cols = None
        if up.status_code < 400:
            cols = await client.call("POST", f"/v2/setup/teach/{sid}/intake/sample-columns",
                                     data={"input_name": name, "slot_id": name},
                                     files={"file": (name, body, kind)})
        status = cols.status_code if cols is not None else up.status_code
        rec["uploads"].append({"file": name, "upload": up.status_code, "columns": status})
        if status >= 400:
            rec["error"] = f"sample upload {name} HTTP {status}: {(cols or up).text[:300]}"
            return False
    return True


def case_of(variant: dict) -> dict[str, Any]:
    """The variant as a golden v2 case: description + scripted answers (no inline samples —
    the files go up as files)."""
    if not variant.get("description"):
        raise RuntimeError(f"variant {variant['name']}: the analysis fixture has no "
                           "_description — nothing a person typed to compose from")
    return {"id": f"{variant['prefix']}v2", "description": variant["description"],
            "samples": [], "answers": variant.get("v2_answers") or []}


async def _start(client: LaneTeachClient, ctx: dict, case: dict, rec: dict) -> tuple[str, Any]:
    """Description → files → analysed → ``propose``: the session start every protocol ≥ v2
    shares (the golden runner's own calls). Returns ``(session id, propose function)``."""
    resp = await client.call_retrying(
        rec, "from-requirement", "POST", "/teach/from-requirement",
        RUNNER._dependency_blip, data={"description": case["description"],
                                       "name": f"{case['id']}-{ctx['t0']:.0f}"})
    body = RUNNER._json(resp)
    if resp.status_code >= 400:
        raise RuntimeError(f"from-requirement HTTP {resp.status_code}: {str(body)[:300]}")
    sid = (body.get("data") or {}).get("session_id")
    rec["session_id"] = sid
    if not await upload_files(client, sid, sample_files(ctx["variant"]), rec):
        raise RuntimeError(rec["error"])

    async def propose(session_id: str) -> httpx.Response:
        return await client.call_retrying(
            rec, "propose", "POST", f"/teach/{session_id}/propose",
            lambda r: RUNNER._stale_analysis(r) or RUNNER._dependency_blip(r))

    session = await RUNNER._wait_analyzed(client, sid, ANALYZE_TIMEOUT_S, POLL_S)
    if session.get("analyze_status") != "analyzed":
        raise RuntimeError(f"analyze_status={session.get('analyze_status')} "
                           f"{str(session.get('analysis_error'))[:300]}")
    resp = await propose(sid)
    rec.update(await V2.snapshot(client, sid, resp, RUNNER._json))
    return sid, (resp, propose)


async def compose_v2(ctx: dict) -> dict[str, Any]:
    """Description → files → propose → answer rounds; the golden v2 record shape."""
    case = case_of(ctx["variant"])
    rec = V2.new_record(case)
    async with httpx.AsyncClient(verify=L._ssl_context(), timeout=300.0,
                                 headers={"Host": L.INGRESS_HOST}) as http:
        client = LaneTeachClient(http, ctx["token"])
        sid, (resp, propose) = await _start(client, ctx, case, rec)
        if resp.status_code >= 400:
            raise RuntimeError(f"propose HTTP {resp.status_code}: {str(rec['propose'])[:300]}")

        async def analyzed(session_id: str) -> dict:
            return await RUNNER._wait_analyzed(client, session_id, ANALYZE_TIMEOUT_S, POLL_S)

        await V2.answer_rounds(client, case, sid, rec, wait_analyzed=analyzed,
                               propose=propose, parse=RUNNER._json, max_rounds=MAX_ROUNDS)
    rec["status"] = "ok"
    return rec


def lesson_case(variant: dict) -> dict[str, Any]:
    """The variant's lesson script as a golden ``cases_v3`` case (+ the person's words).
    Missing ⇒ fail loud: the per-skill expected tables are golden data (rules §7.3)."""
    path = variant.get("v3_lesson")
    if not path or not (REPO / path).is_file():
        raise RuntimeError(f"variant {variant['name']}: no v3 lesson script "
                           f"(sites_config.json {variant['name']}.v3_lesson = {path!r})")
    script = json.loads((REPO / path).read_text(encoding="utf-8"))
    return {**script, "id": f"{variant['prefix']}v3", "description": variant["description"],
            "samples": []}


async def compose_lesson(ctx: dict, report: L.Report) -> tuple[str, list[dict]]:
    """T-1 under v3: the plan, then the whole lesson by the simulated student until the
    exam; returns ``(session id, cards)`` for the shared structural checks."""
    case = lesson_case(ctx["variant"])
    rec = {**V2.new_record(case), "protocol": V3_PROTOCOL}
    async with httpx.AsyncClient(verify=L._ssl_context(), timeout=300.0,
                                 headers={"Host": L.INGRESS_HOST}) as http:
        client = LaneTeachClient(http, ctx["token"])
        sid, (resp, _propose) = await _start(client, ctx, case, rec)
        if resp.status_code >= 500:
            raise RuntimeError(f"propose HTTP {resp.status_code}: {str(rec['propose'])[:300]}")
        await RUNNER.run_lesson(client, sid, case, rec, RUNNER._json)
        after = RUNNER._json(await client.call("GET", f"/teach/{sid}"))
    ctx["sid"] = sid
    ctx["lesson"] = rec
    record_lesson(report, rec, protocol_of(ctx, sid))
    session = after.get("data", after) if isinstance(after, dict) else {}
    return sid, (session.get("team_proposal") or {}).get("skills") or []


def record_lesson(report: L.Report, rec: dict, protocol: str) -> None:
    report.record("T-1 (v3) phiên được gắn bài dạy từng bước, file mẫu tải lên như trên Portal",
                  protocol == V3_PROTOCOL and rec.get("uploads")
                  and all(u.get("columns", 500) < 400 for u in rec["uploads"]),
                  f"session={rec.get('session_id')} uploads={rec.get('uploads')}")
    exams = rec.get("exams") or []
    report.record("T-1 (v3) học sinh dạy hết bài qua các cửa bài dạy ⇒ thi cuối ĐẠT",
                  rec.get("outcome") == "pass",
                  f"fail={rec.get('fail_reason')} {str(rec.get('fail_detail'))[:200]} "
                  f"locked={rec.get('locked')} exams={exams[-1:] if exams else []}")


def pending_nodes(graph: dict) -> list[str]:
    return [str(n.get("id")) for n in graph.get("nodes") or []
            if "pending" in (n.get("kind"), n.get("status"), n.get("type"))]


def stream_steps_ok(protocol: str | None, steps: list[list[str]], kinds: list[str]) -> bool:
    """D-2 for one stream: the cleaning steps found between its start and the reconcile
    (``steps`` = the op kinds of each) against the business structure (``kinds`` = the
    stream's cleaning op kinds in analysis order).

    * v1 — exactly ``[kinds]``: one step carrying the analysis ops in order (unchanged).
    * v2 / v3 — id- and op-agnostic: ONE step when the stream has cleaning, none otherwise, with
      ≥ 1 operation. The op KINDS are the compiler's (Rule IR → executor ops), not the
      analysis double's; the rules themselves are graded later (T-5 ``apply_rules`` → R-9
      rows against the golden)."""
    if protocol not in (V2_PROTOCOL, V3_PROTOCOL):
        return steps == ([kinds] if kinds else [])
    return len(steps) == (1 if kinds else 0) and all(steps)


async def compose_graded(ctx: dict, report: L.Report) -> tuple[str, list[dict]]:
    """T-1 under v2 / v3: compose (+ the lesson) + the protocol's own checks; returns
    ``(session id, cards)`` for the shared structural checks of
    ``teach_recorded_teach.compose``."""
    if ctx.get("protocol") == V3_PROTOCOL:
        return await compose_lesson(ctx, report)
    rec = await compose_v2(ctx)
    ctx["sid"] = rec["session_id"]
    record_compose(report, rec, protocol_of(ctx, rec["session_id"]))
    session = (rec.get("final") or {}).get("session") or {}
    return rec["session_id"], (session.get("team_proposal") or {}).get("skills") or []


def record_compose(report: L.Report, rec: dict, protocol: str) -> None:
    final = rec.get("final") or {}
    session = final.get("session") or {}
    unmatched = (rec.get("questions") or {}).get("unmatched") or []
    report.record("T-1 (v2) mô tả của người dạy + file mẫu tải lên như trên Portal, phiên "
                  "được gắn composer v2",
                  protocol == V2_PROTOCOL and rec.get("uploads")
                  and all(u.get("columns", 500) < 400 for u in rec["uploads"]),
                  f"session={rec.get('session_id')} uploads={rec.get('uploads')}")
    report.record("T-1 (v2) mọi câu hỏi của bản nháp đều có câu trả lời kịch bản",
                  not unmatched, f"rounds={len(rec.get('rounds') or [])} unmatched={unmatched[:3]}")
    # Security (rules §4): a draft asking for a username/password/OTP fails the case — the
    # runner never answers it (``teach_compose_run_v2.asks_for_credentials``), so the lane must
    # not let it slip through as merely "unmatched".
    credential = (rec.get("questions") or {}).get("credential") or []
    report.record("T-1 (v2) bản nháp không hỏi thông tin đăng nhập (tài khoản/mật khẩu/OTP)",
                  not credential, f"credential={credential[:3]}")
    pending = pending_nodes(session.get("current_graph") or {})
    report.record("T-1 (v2) sau các lượt trả lời không còn bước chờ (pending) trong sơ đồ",
                  not pending, f"pending={pending}")


__all__ = ["LaneTeachClient", "V1", "V2_PROTOCOL", "V3_PROTOCOL", "case_of", "compose_graded",
           "compose_lesson", "compose_v2", "lesson_case", "pending_nodes", "protocol_of",
           "record_compose", "record_lesson", "sample_files", "stream_steps_ok", "upload_files"]
