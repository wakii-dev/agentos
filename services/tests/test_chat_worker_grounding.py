"""AD-5 Context grounding: the teams-chat turn envelope carries the uploaded samples.

Spec: ``docs/specs/v3-teach-byot.html`` (AD-5). Split from ``test_chat_worker.py`` (800-LOC
test budget, rules §6.2); reuses its scripted-LLM plumbing and PG-backed session fixture.
"""
from __future__ import annotations

import json

from services.runtime.ai.chat_worker import run_chat_turn
from services.tests.test_chat_worker import (  # noqa: F401 - fixtures used by name
    TENANT,
    ScriptedLLM,
    _no_ambient_mock,
    collect,
    final_evt,
    teams_session,
    text_evt,
)

# ``_no_ambient_mock`` is imported ON PURPOSE: it is the autouse fixture that deletes an
# ambient ``LLM_MOCK``, and an autouse fixture only applies to the module it is VISIBLE
# in. Without it this module inherits whatever a co-scheduled module set at import time
# (``test_orchestration_designer`` does ``os.environ.setdefault("LLM_MOCK", "1")``), the
# chat turn takes the mock path, and ``llm.calls`` is empty — an order-dependent failure
# that only shows up when xdist puts the two files on one worker.


def test_envelope_grounds_the_turn_on_the_uploaded_files(monkeypatch, teams_session):
    """AD-5: the files the user already dropped (slot · filename · REAL header) ride in the
    turn envelope, so the analysis names sources/columns that the binder can resolve.
    Red when the ``uploaded_samples`` field is removed from the envelope."""
    store, session_id = teams_session
    store.update(session_id, intake_spec={"sample_columns": {
        "upload_1": {"columns": ["ref", "so_tien"], "filename": None, "files": [
            {"filename": "sao-ke.csv", "columns": ["ref", "so_tien"]}]},
    }})
    llm = ScriptedLLM([[text_evt("Đã xem tệp."), final_evt("end_turn")]])
    llm.install(monkeypatch)
    collect(run_chat_turn(session_id, TENANT, "đối soát giúp em"))
    envelope = json.loads(llm.calls[0]["user_prompt"])
    [sample] = envelope["uploaded_samples"]
    assert sample["slot"] == "upload_1"
    assert sample["columns"] == ["ref", "so_tien"]  # the REAL header, verbatim
    # The filename passes the shared turn redactor like every other user string: either
    # raw or a turn sentinel (mutating tool inputs are unredacted before they hit the
    # store, so the binder still sees the real name).
    assert sample["filename"] == "sao-ke.csv" or sample["filename"].startswith("«")


def test_envelope_without_a_session_still_runs_with_no_samples(monkeypatch):
    """Grounding is best-effort: an unknown session yields ``[]``, the turn still runs."""
    llm = ScriptedLLM([[text_evt("Chào anh."), final_evt("end_turn")]])
    llm.install(monkeypatch)
    events = collect(run_chat_turn("ts_missing", TENANT, "chào"))
    assert events[-1]["event"] == "done"
    assert json.loads(llm.calls[0]["user_prompt"])["uploaded_samples"] == []
