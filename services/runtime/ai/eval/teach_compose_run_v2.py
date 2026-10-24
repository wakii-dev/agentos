"""Golden protocol v2 driver — one case through the REAL Portal teach flow (spec D-11).

Exactly what a person does on the "Dạy việc" screen, over HTTP (no in-process client):

1. ``POST /teach/from-requirement`` — the description with the files' header lines, as v1.
2. Every sample file is uploaded as a CSV built from ``samples[].rows`` through the same two
   calls the Portal makes (``teachApi.uploadSample``): ``POST /v2/setup/uploads`` then
   ``POST /v2/setup/teach/{id}/intake/sample-columns`` (the facade of
   ``/teach/{id}/intake/sample-columns``), slot = file name (``sampleSlotId``). Rows are
   never pasted into the chat — that would bypass the data channel (false pass, §7.1).
3. Wait for ``analyze_status`` → ``POST /teach/{id}/propose`` → turn-1 draft.
4. Up to ``max_rounds``: read the open questions of the draft, answer each one that a
   scripted answer matches (keyword first — ``match.about`` folded into the question text —
   ``match.reason`` only breaks a tie) with ``POST /teach/{id}/chat`` (SSE), then propose
   again. A question no answer matches is recorded under ``questions.unmatched`` and left
   unanswered (the scorer fails the case — spec D-11).

The questions of a COMPOSE-v2 draft (``team_proposal.source == "process_ir"``) are its own:
pending nodes + ``rule_questions`` — never the v1 analyzer's ``session.analysis`` (that
analysis still runs on ``from-requirement`` but the v2 draft does not wait on it). A question
that asks for credentials (password, username, OTP …) is NEVER answered — the runner records
it under ``questions.credential`` and the scorer fails the case (answering a credential
prompt is forbidden; a product asking for one is a defect to surface, not to satisfy).

The description's pasted header lines name each file exactly as it is uploaded
(:func:`as_uploaded`) — a person pastes the header of the file they attach.

Date-window cases (``tags`` contains ``run_date``) are authored against a fixed run date;
``shift_samples`` moves their ISO date cells by (today − pinned date) so the window keeps
the same rows whatever day the lane runs (the expectations are untouched).
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import date, timedelta
from pathlib import PurePath
from typing import Any

from .teach_compose_extract import CLARIFY_KEYS, PENDING, _asks

_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
RUN_DATE_TAG = "run_date"
#: ``team_proposal.source`` of a compose-v2 draft (``process_ir.compose``).
V2_SOURCE = "process_ir"
#: Folded phrases of a question asking for credentials — never answered by the runner.
CREDENTIAL_PHRASES = ("mat khau", "password", "passwd", "username", "user name",
                      "ten dang nhap", "thong tin dang nhap", "otp", "ma xac thuc",
                      "credential", "api key")


# ── pure helpers (tested offline) ────────────────────────────────────────────


def fold(text: Any) -> str:
    """Lower case, no diacritics, single spaces — the fuzzy key of answer matching."""
    raw = unicodedata.normalize("NFD", str(text or "")).replace("đ", "d").replace("Đ", "D")
    raw = "".join(ch for ch in raw if unicodedata.category(ch) != "Mn").lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", raw).split())


def match_answer(question: dict, answers: list[dict]) -> dict | None:
    """The scripted answer for one question: every answer whose ``about`` keyword occurs in
    the question text; several ⇒ the one whose ``reason`` equals the question's; still
    several ⇒ the longest keyword (most specific). None when no keyword occurs."""
    text = f" {fold(question.get('text'))} "
    hits = [a for a in answers
            if fold((a.get("match") or {}).get("about"))
            and f" {fold(a['match']['about'])} " in text]
    if len(hits) > 1 and question.get("reason"):
        same = [a for a in hits if (a.get("match") or {}).get("reason") == question["reason"]]
        hits = same or hits
    hits.sort(key=lambda a: -len(fold(a["match"]["about"])))
    return hits[0] if hits else None


def asks_for_credentials(question: dict) -> bool:
    text = f" {fold(question.get('text'))} "
    return any(f" {p} " in text for p in CREDENTIAL_PHRASES)


def is_v2_draft(session: dict) -> bool:
    return (session.get("team_proposal") or {}).get("source") == V2_SOURCE


def open_questions(session: dict, propose: Any) -> list[dict]:
    """Questions the draft puts to the person: pending nodes (D-6) and question objects /
    strings under the clarification keys (minus ``blocking: false`` notes). Deduped. A v2
    draft is read from its own proposal only (module docstring)."""
    found: dict[str, dict] = {}

    def add(text: Any, reason: Any = None, element: Any = None) -> None:
        key = fold(text)
        if key and key not in found:
            found[key] = {"text": str(text), "reason": reason, "element_id": element}

    proposal = session.get("team_proposal") or {}
    for blob in (proposal.get("skills") or [], (session.get("current_graph") or {}).get("nodes")):
        for node in blob or []:
            if isinstance(node, dict) and PENDING in (node.get("kind"), node.get("status"),
                                                      node.get("type")):
                data = node.get("data") if isinstance(node.get("data"), dict) else {}
                add(node.get("question") or data.get("question"),
                    node.get("reason") or data.get("reason"),
                    node.get("ir_element") or node.get("id"))
    blobs = (propose, proposal) if is_v2_draft(session) \
        else (session.get("analysis"), propose, proposal)
    stack = [_asks(b) for b in blobs]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for key, value in cur.items():
                if str(key).lower() in CLARIFY_KEYS:
                    items = value if isinstance(value, list) else [value]
                    for it in items:
                        if isinstance(it, str):
                            add(it)
                        elif isinstance(it, dict):
                            add(it.get("text") or it.get("question"), it.get("reason"),
                                it.get("element_id"))
                else:
                    stack.append(value)
        elif isinstance(cur, list):
            stack.extend(cur)
    return list(found.values())


def shift_samples(case: dict, pinned: date | None, today: date) -> tuple[list[dict], int]:
    """(samples with ISO date cells moved by today − pinned, shift in days). Only for cases
    tagged ``run_date``; others come back unchanged with shift 0."""
    samples = case.get("samples") or []
    if pinned is None or RUN_DATE_TAG not in (case.get("tags") or []):
        return samples, 0
    delta = (today - pinned).days

    def move(cell: Any) -> Any:
        m = _ISO_DATE.match(cell) if isinstance(cell, str) else None
        if not m:
            return cell
        return (date(*map(int, m.groups())) + timedelta(days=delta)).isoformat()

    return [{**s, "rows": [[move(c) for c in row] for row in s.get("rows") or []]}
            for s in samples], delta


def upload_name(sample: dict) -> str:
    """The name a sample is uploaded under (``<stem>.csv`` — the rows travel as CSV)."""
    return f"{PurePath(str(sample['file'])).stem}.csv"


def as_uploaded(case: dict) -> dict:
    """``case`` with each sample named as uploaded (the description's header lines)."""
    return {**case, "samples": [{**s, "file": upload_name(s)} for s in case.get("samples") or []]}


def sample_csv(sample: dict) -> tuple[str, bytes]:
    """(``<stem>.csv``, UTF-8 CSV bytes) of one sample — header + rows."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(sample["columns"])
    writer.writerows(sample.get("rows") or [])
    return upload_name(sample), buf.getvalue().encode("utf-8")


# ── the v2 case run (network) ────────────────────────────────────────────────


async def upload_samples(client: Any, sid: str, samples: list[dict], rec: dict) -> bool:
    for sample in samples:
        if not sample.get("rows"):
            continue
        name, body = sample_csv(sample)
        up = await client.call("POST", "/v2/setup/uploads", data={
            "session_id": sid, "input_name": name, "content_kind": "table"},
            files={"file": (name, body, "text/csv")})
        cols = None
        if up.status_code < 400:
            cols = await client.call(
                "POST", f"/v2/setup/teach/{sid}/intake/sample-columns",
                data={"input_name": name, "slot_id": name},
                files={"file": (name, body, "text/csv")})
        status = cols.status_code if cols is not None else up.status_code
        rec["uploads"].append({"file": name, "upload": up.status_code, "columns": status})
        if status >= 400:
            rec["error"] = f"sample upload {name} HTTP {status}: {(cols or up).text[:300]}"
            return False
    return True


async def snapshot(client: Any, sid: str, propose_resp: Any, parse: Any) -> dict:
    got = await client.call("GET", f"/teach/{sid}")
    session = (parse(got) or {}).get("data") or {}
    specs: dict[str, Any] = {}
    for card in (session.get("team_proposal") or {}).get("skills") or []:
        if isinstance(card, dict) and card.get("id"):
            spec = await client.call("GET", f"/teach/{sid}/skills/{card['id']}/spec")
            if spec.status_code == 200:
                specs[card["id"]] = (parse(spec) or {}).get("data")
    return {"propose_status": propose_resp.status_code, "propose": parse(propose_resp),
            "session": session, "specs": specs}


async def answer_rounds(client: Any, case: dict, sid: str, rec: dict, *, wait_analyzed: Any,
                        propose: Any, parse: Any, max_rounds: int) -> None:
    """Scripted-answer turns after turn 1; fills ``rec["final"]`` / ``questions`` / ``rounds``."""
    answers = case.get("answers") or []
    sent: set[str] = set()
    current = {k: rec[k] for k in ("propose_status", "propose", "session", "specs")}
    for n in range(1, max_rounds + 1):
        questions = open_questions(current["session"], current["propose"])
        todo = []
        for q in questions:
            if asks_for_credentials(q):  # never answered, whatever a script says
                rec["questions"]["asked"].append({**q, "about": None, "round": n})
                if q["text"] not in rec["questions"]["credential"]:
                    rec["questions"]["credential"].append(q["text"])
                continue
            ans = match_answer(q, answers)
            entry = {**q, "about": (ans or {}).get("match", {}).get("about"), "round": n}
            rec["questions"]["asked"].append(entry)
            if ans is None:
                if q["text"] not in rec["questions"]["unmatched"]:
                    rec["questions"]["unmatched"].append(q["text"])
            elif fold(q["text"]) not in sent:
                todo.append((q, ans))
        if not todo:
            break
        turn: dict[str, Any] = {"round": n, "answers": []}
        for q, ans in todo:
            sent.add(fold(q["text"]))
            outcome = await client.sse(f"/teach/{sid}/chat", {"message": ans["text"]})
            turn["answers"].append({"question": q["text"], "about": ans["match"].get("about"),
                                    **outcome})
            if outcome.get("status", 500) >= 400 or outcome.get("final_event") == "error":
                rec["rounds"].append(turn)
                raise RuntimeError(f"chat answer failed: {outcome}")
        await wait_analyzed(sid)
        resp = await propose(sid)
        current = await snapshot(client, sid, resp, parse)
        turn["propose_status"] = resp.status_code
        rec["rounds"].append(turn)
    rec["final"] = current


def new_record(case: dict) -> dict[str, Any]:
    return {"id": case["id"], "category": case.get("category"), "protocol": "v2",
            "status": "error", "error": None, "session_id": None, "propose_status": None,
            "propose": None, "session": None, "specs": {}, "timings": {}, "retries": [],
            "uploads": [], "rounds": [], "final": None,
            "questions": {"asked": [], "unmatched": [], "credential": []}}


__all__ = ["CREDENTIAL_PHRASES", "V2_SOURCE", "answer_rounds", "as_uploaded",
           "asks_for_credentials", "fold", "is_v2_draft", "match_answer", "new_record",
           "open_questions", "sample_csv", "shift_samples", "snapshot", "upload_name",
           "upload_samples"]
