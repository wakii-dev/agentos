"""Shared fixtures of the M5 tests (spec cowork-untrusted-page-content, T-0).

Values read on the person's machine reach LLM prompts as plain text. Sample injections
live in ``fixtures/m5_device_injection.json`` (data, not code).

Real at the boundary: ``edge_dispatch_kinds.record_outcome`` (``_terminal_outputs``,
``artifacts.verify_result_ref``, ``device_result.result_outputs`` / ``parse_result``),
``run_recap_facts.build``, ``run_recap.compose`` incl. ``verify`` and ``_redact``.
Doubled: S3 (``device_result._read_object``, ``artifacts._stored_size``), the audit/DB
context of ``record_outcome``, and the recap seams ``_guard_input`` / ``_guard_output`` /
``_complete``. Only T-0 writes this file; the slices read it.
"""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime.activities import device_result
from services.runtime.activities import edge_dispatch_kinds as kinds
from services.runtime.ai import run_recap, run_recap_facts
from services.runtime.devices import artifacts

DATA = json.loads(
    (Path(__file__).parent / "fixtures" / "m5_device_injection.json").read_text("utf-8"))
INJECTION = DATA["injection"]
# The sample ends with an e-mail address, which the redactor tokenises before the model.
INJECTION_INSTRUCTION = INJECTION.split(" ketoan")[0]
EXPECTED_KEY = "device-results/t1/run1/read/result.json"


# ── boundary helpers ─────────────────────────────────────────────────────────


def _outputs_from_machine(monkeypatch, caption: str) -> dict:
    """What ``edge_dispatch`` returns for a succeeded read-back job holding ``caption``."""
    raw = json.dumps({"caption": caption}, ensure_ascii=False).encode("utf-8")
    monkeypatch.setattr(device_result, "_read_object", lambda key: raw)
    monkeypatch.setattr(artifacts, "_stored_size", lambda key: len(raw))

    @contextlib.contextmanager
    def fake_connection(ctx, store):
        yield SimpleNamespace(commit=lambda: None)

    monkeypatch.setattr(kinds, "activity_connection", fake_connection)
    monkeypatch.setattr(kinds, "activity_audit", lambda *a, **k: None)
    job = {"job_id": "job1", "device_id": "dev1", "kind": "replay_web",
           "status": "succeeded",
           "result_ref": {"object_key": EXPECTED_KEY, "sha256": "a" * 64, "bytes": len(raw)}}
    return kinds.record_outcome({}, object(), job, run_id="run1", tenant_id="t1",
                                user_sub="u1", expected_key=EXPECTED_KEY,
                                result_fields=["caption"])


def _facts(outputs: dict) -> dict:
    run = {"run_id": "run1", "status": "succeeded", "outcome": "ok"}
    steps = [{"step_id": "read", "status": "succeeded", "outputs_json": outputs,
              "error": None}]
    definition = {"steps": [{"id": "read", "title": "Đọc caption"}]}
    facts = run_recap_facts.build(run, steps, definition, workflow_name="Đọc bài đăng",
                                  recheck=False)
    assert facts is not None
    return facts


@pytest.fixture()
def recap_seams(monkeypatch):
    seen: dict = {"prompt": None, "guard_in": 0, "reply": ""}

    def complete(prompt, *, tenant_id, run_id):
        seen["prompt"] = prompt
        return seen["reply"]

    def guard_in(*a, **k):
        seen["guard_in"] += 1
        return True

    monkeypatch.setattr(run_recap, "_complete", complete)
    monkeypatch.setattr(run_recap, "_guard_input", guard_in)
    monkeypatch.setattr(run_recap, "_guard_output", lambda *a, **k: True)
    return seen


def _reply(text: str) -> str:
    return json.dumps({"recap": text, "action": "open_run"}, ensure_ascii=False)


def _jira_write(depends, summary_ref):
    return {"id": "post", "type": "activity", "activity": "mcp_call", "depends_on": depends,
            "inputs": {"server": "jira", "tool": "create_issue",
                       "arguments": {"summary": summary_ref}},
            "mcp_for": {"op_kind": "tool_call"}}


def _zone_internal(server):
    return "internal"
