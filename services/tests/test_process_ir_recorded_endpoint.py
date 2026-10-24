"""teach-compose-v2 Stage 3 rc1 — v2 propose against RECORDED answers of the real endpoint.

Every earlier v2 test doubled the model above the wire (``invoke_openai_compat`` returning a
schema-conformant ``tool_input``), so the boundary *tool schema → wire → model answer →
extract* was never exercised and the first real deployment composed empty drafts (rc1
handoff, groups A and B). Here only the HTTP endpoint is replaced: ``POST /teach/{id}/propose``
→ gateway (``LLMService`` → ``invoke_openai_compat`` → tool translation) → extraction →
assembly → compiler → dry run → PG persistence all run for real, and the endpoint answers
with what the kind vLLM endpoint actually returned (fixture
``teach_compose_v2_recorded/vllm_extract_answers.json``, synthetic golden data). Like the
real endpoint, it answers a ``$ref``-shaped tool schema with the recorded ref-blind answer.
"""
from __future__ import annotations

import json
import threading
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from services.runtime.ai import llm_openai_compat
from services.runtime.ai import llm_service as gateway
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    auth_headers,
    client,
)

_FIXTURES = Path(__file__).parent / "fixtures"
_RECORDED = json.loads((_FIXTURES / "teach_compose_v2_recorded" / "vllm_extract_answers.json")
                       .read_text(encoding="utf-8"))["cases"]
_CASES = {c["id"]: c for c in json.loads((_FIXTURES / "teach_compose_golden" / "cases_v2.json")
                                         .read_text(encoding="utf-8"))["cases"]}
_TC13 = "tc13-ledger-vs-vat-list-uploads"


class _RecordedEndpoint:
    """An OpenAI-compatible ``/chat/completions`` that replays recorded tool answers.

    Key = (tool, wire form, repair turn); answers of one key are replayed in recorded order
    (the last repeats). A repair turn that was never recorded gets the first-turn answer
    again (the endpoint repeating itself)."""

    def __init__(self, calls: list[dict[str, Any]]) -> None:
        self.queues: dict[tuple[str, str, bool], list[str]] = {}
        for c in calls:
            self.queues.setdefault((c["tool"], c["wire"], c["repair"]), []).append(c["arguments"])
        self.seen: list[dict[str, Any]] = []
        self.lock = threading.Lock()

    def answer(self, body: dict[str, Any]) -> str:
        fn = body["tools"][0]["function"]
        wire = "ref" if "$ref" in json.dumps(fn["parameters"]) else "inline"
        repair = "REJECTED by the schema" in str(body["messages"][-1]["content"])
        with self.lock:
            self.seen.append({"tool": fn["name"], "wire": wire, "repair": repair})
            queue = (self.queues.get((fn["name"], wire, repair))
                     or self.queues[(fn["name"], wire, False)])
            return queue.pop(0) if len(queue) > 1 else queue[0]

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        name = body["tools"][0]["function"]["name"]
        return httpx.Response(200, json={
            "choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
                {"id": "call_0", "type": "function",
                 "function": {"name": name, "arguments": self.answer(body)}}]},
                "finish_reason": "tool_calls"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50}})


@pytest.fixture
def endpoint(monkeypatch):
    """Real gateway (tier → openai_compat), the endpoint replaced at the HTTP seam only."""
    monkeypatch.setattr(gateway, "_resolve_tier_config", lambda *a, **k: (
        "standard", {"model": "recorded", "provider": gateway._LLM_PROVIDER_OPENAI_COMPAT,
                     "base_url": "http://llm.test/v1"}))
    for name in ("_check_breaker", "_record_success", "_record_failure"):
        monkeypatch.setattr(gateway, name, lambda *_: None)
    monkeypatch.setattr(gateway, "llm_slot", lambda *_: nullcontext())

    def install(case_id: str) -> _RecordedEndpoint:
        rec = _RecordedEndpoint(_RECORDED[case_id])
        transport = httpx.MockTransport(rec.handler)
        monkeypatch.setattr(llm_openai_compat, "httpx", SimpleNamespace(
            Client=lambda **kw: httpx.Client(transport=transport, timeout=kw.get("timeout")),
            Timeout=httpx.Timeout))
        return rec
    return install


def _v2_session(case: dict[str, Any]) -> str:
    from services.api.teams_session_store import get_teams_session_store

    store = get_teams_session_store()
    sid = store.create_session("fptshop", owner="finance.lead", name=case["id"][:30])
    slots = {s["file"]: {"files": [{
        "filename": s["file"], "columns": s["columns"],
        "row_sample": [dict(zip(s["columns"], r)) for r in s["rows"]]}]}
        for s in case["samples"]}
    store.update(sid, compose_version="v2", typed_description=case["description"],
                 intake_spec={"sample_columns": slots})
    return sid


def test_recorded_endpoint_answers_compose_a_draft_with_sources_steps_and_output(
        client, auth_headers, endpoint):
    """Group A (self-contained wire schema) + group B (platform-minted ids): the real answers
    become a draft whose element kinds are NOT questions; red when either fix is reverted."""
    from services.api.teams_session_store import get_teams_session_store

    rec = endpoint(_TC13)
    sid = _v2_session(_CASES[_TC13])
    resp = client.post(f"/teach/{sid}/propose", headers=auth_headers)
    assert resp.status_code == 200, resp.text

    state = get_teams_session_store().get(sid)["process_ir"]
    ir = state["ir"]
    assert [s["id"] for s in ir["sources"]] == ["src_so_cai_doanh_thu", "src_bang_ke_gtgt"]
    assert {s["sample_file"] for s in ir["sources"]} == {"so_cai_doanh_thu.xlsx",
                                                         "bang_ke_gtgt.xlsx"}
    assert [s["kind"] for s in ir["steps"]] == ["clean", "reconcile"]
    assert all(s["id"].startswith("stp_") for s in ir["steps"])
    assert [o["id"] for o in ir["outputs"]] == ["out_result_file"]
    kind_questions = {q["element_id"] for q in ir["questions"]} & {
        "param", "source", "step", "output", "notification", "approval"}
    assert kind_questions == set()
    nodes = get_teams_session_store().get(sid)["current_graph"]["nodes"]
    assert len(nodes) >= 4  # 2 sources' reads + clean + reconcile (+ output), not an empty graph
    assert rec.seen and {s["wire"] for s in rec.seen} == {"inline"}  # no $ref on the wire
