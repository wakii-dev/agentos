"""The H1 ↔ H2 boundary through the REAL app (spec cowork-sheet-row-enrich Stage 2c):
``POST /uploads`` (``conversation_id``) → ``POST /chat`` attachment turn → the person is
asked for the site → ``POST /devices/site-grants`` → the SAME confirm again → one run
whose upload input is the attachment's object key.

Nothing of the planner is faked: the turn goes through the Intent Gateway, the real
``ai/page_read_plan.propose`` (sheet profile, reader profile, Process-IR compose, teach
session, reader recording) and ``page_read_plan.start`` (canonical activate +
``POST /runs`` implementation). Doubles — only what the unit lane cannot reach:

* the object-store client (MinIO lives in the kind cluster) — ``InMemoryS3``, the same
  seam the upload tests use; the planner reads the attachment back through it;
* the Temporal client (``routes_runs._get_temporal_client``), as the run-start tests do;
* the guard verdict (no model in this lane);
* the chat relay's wait (``relay_run_status`` ``max_seconds`` → 1 s): nothing executes
  the queued run here, so the relay would otherwise hold the response for 150 s.

The workbook is SYNTHETIC, in the sample's shape (Link cells are hyperlinks to
``https://www.facebook.com/reel/<id>`` etc. with short labels as text).

It also proves the Process-IR contract amendment: the IR the real ``propose`` persisted
validates against ``contracts/schemas/process-ir.schema.json`` (``validate.schema_issues``),
while no extraction request schema offers its platform-composed keys to a model.
"""
from __future__ import annotations

import io
import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.runtime.ai import chat_card_schema
from services.tests._kb_doc_fixtures import hdr
from services.tests._object_store_fixture import InMemoryS3
from services.tests.test_page_read_plan import workbook

TENANT = "fptshop"
OWNER = "finance.lead"
ORIGIN = "https://www.facebook.com"
FILENAME = "List - Social post.xlsx"
LINKS = ("https://www.facebook.com/reel/1185226870286434",
         "https://www.facebook.com/pagename/posts/pfbid02abc",
         "https://www.facebook.com/reel/913308754231876")
BUCKET = "test-bucket"


class _FakeTemporal:
    def __init__(self) -> None:
        self.started: list[tuple] = []

    async def start_workflow(self, name, *, args, id, task_queue):  # noqa: A002
        self.started.append((name, args, id, task_queue))


@pytest.fixture
def lane(monkeypatch):
    """The real app with the three doubles + a short relay; ``(client, minio, temporal,
    guard calls)``."""
    from services.api import routes_runs
    from services.api.app import app
    from services.api.teams_session_store import reset_store
    from services.runtime.ai import chat_stream, guard as ai_guard, surface_cowork

    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
    reset_store()
    minio: dict[str, bytes] = {}
    monkeypatch.setattr("services.api.config_infra.get_s3_bucket_if_set", lambda: BUCKET)
    monkeypatch.setattr("services.infra.s3_client.get_s3_client", lambda: InMemoryS3(minio))
    temporal = _FakeTemporal()

    async def _client():
        return temporal

    monkeypatch.setattr(routes_runs, "_get_temporal_client", _client)
    calls: list[str] = []

    def _check_input(text, **_kw):
        calls.append(text)
        return SimpleNamespace(action="allow", category="")

    monkeypatch.setattr(surface_cowork, "check_input", _check_input)
    monkeypatch.setattr(ai_guard, "check_input", _check_input)
    monkeypatch.setattr(surface_cowork, "check_output",
                        lambda *a, **k: SimpleNamespace(action="allow", category=""))
    relay = chat_stream.relay_run_status

    def _short_relay(**kw):
        return relay(**{**kw, "max_seconds": 1.0, "poll_seconds": 0.2})

    monkeypatch.setattr(chat_stream, "relay_run_status", _short_relay)
    yield TestClient(app, raise_server_exceptions=False), minio, temporal, calls
    reset_store()


def _parts(res) -> list[dict]:
    return [json.loads(line[6:]) for line in res.text.splitlines()
            if line.startswith("data: ") and line[6:] != "[DONE]"]


def _cards(res) -> list[dict]:
    return [p["data"] for p in _parts(res) if p["type"] == "data-chat_card"]


def _text(res) -> str:
    return "".join(p["delta"] for p in _parts(res) if p["type"] == "text-delta")


def _upload(client, conversation: str, body: bytes):
    return client.post("/uploads", headers=hdr(OWNER), data={"conversation_id": conversation},
                       files={"file": (FILENAME, io.BytesIO(body), "application/octet-stream")})


def _chat(client, conversation: str, message: dict, *, turn: str | None = None,
          key: str | None = None):
    body: dict = {"surface": "cowork", "conversation_id": conversation, "message": message}
    if turn:
        body["turn_id"] = turn
    headers = {**hdr(OWNER), **({"Idempotency-Key": key} if key else {})}
    return client.post("/chat", headers=headers, json=body)


def _runs_on(key: str) -> list[dict]:
    from services.api.app import get_store

    store = get_store()
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT run_id, workflow_id, inputs_json, initiator, "
                                  "tenant_id FROM runs WHERE initiator = %s", (OWNER,))
    out = []
    for row in rows:
        row = dict(row)
        inputs = row["inputs_json"]
        inputs = json.loads(inputs) if isinstance(inputs, str) else inputs or {}
        if key in inputs.values():
            out.append({**row, "inputs_json": inputs})
    return out


def _session_ir(proposal_id: str) -> dict:
    from services.api.teams_session_store import get_teams_session_store

    session = get_teams_session_store().get(f"ts_{proposal_id[4:16]}")
    return session["process_ir"]["ir"]


def test_upload_chat_permission_grant_and_the_same_confirm_starts_one_run(lane):
    client, minio, temporal, guard_calls = lane
    conversation = f"conv_{uuid.uuid4().hex[:12]}"

    # 1 — the Cowork host's upload: MinIO-only + an attachment the person owns.
    up = _upload(client, conversation, workbook(links=LINKS))
    assert up.status_code == 200, up.text
    uploaded = up.json()
    key, attachment_id = uploaded["key"], uploaded["attachment_id"]
    assert f"{BUCKET}/{key}" in minio

    # 2 — the attachment turn: preview → plan → confirm → the site question.
    turn = _chat(client, conversation, {"kind": "attachment", "attachment_id": attachment_id,
                                        "text": "cập nhật lượt reaction, comment, share"},
                 turn="turn_r1")
    assert turn.status_code == 200, turn.text
    assert "error" not in [p["type"] for p in _parts(turn)], turn.text
    cards = _cards(turn)
    kinds = [c["card"] for c in cards]
    assert kinds == ["thinking", "sheet_preview", "work_plan", "confirm", "permission_request"]
    for card in cards:
        chat_card_schema.validate_card(card)
    preview, plan, confirm, ask = cards[1], cards[2], cards[3], cards[4]
    assert (preview["attachment_id"], preview["link_column"], preview["row_count"]) == (
        attachment_id, "Link", 3)
    assert plan["file"]["hosts"] == [{"host": "www.facebook.com", "count": 3}]
    device = plan["steps"][1]
    assert (device["badge"], device["origin"], device["reader"]) == (
        "permission", ORIGIN, "facebook-public-post")
    assert [m["step_key"] for m in plan["readiness"]["missing"]] == [
        device["step_key"], "download_folder"]
    assert plan["plan_id"] == confirm["turn_id"] == "turn_r1"
    assert plan["plan_hash"] == confirm["plan_hash"]
    assert (ask["level"], ask["scope"], ask["origin"]) == ("Q1", "read", ORIGIN)
    assert guard_calls and all(FILENAME in c for c in guard_calls)

    # The Process-IR the real planner persisted is inside the (amended) contract.
    from services.runtime.ai.process_ir.validate import schema_issues
    from services.runtime.intent.sheet_page_read import proposal_id_of

    held = _held_confirmation("turn_r1")
    proposal_id = proposal_id_of(held["target"])
    ir = _session_ir(proposal_id)
    assert ir["sources"][1]["page_reader"] == "facebook-public-post"
    assert ir["sources"][1]["map_over"]["from_input"] == ir["sources"][0]["id"]
    assert ir["outputs"][0]["template"]["mode"] == "update_by_key"
    assert schema_issues(ir) == []

    # 3 — "Chạy" before the site is allowed: nothing starts, the question again.
    confirm_msg = {"kind": "confirm", "of_turn": plan["plan_id"],
                   "plan_hash": plan["plan_hash"], "decision": "approve"}
    refused = _chat(client, conversation, confirm_msg, key=f"{conversation}.k1")
    assert refused.status_code == 200, refused.text
    assert [c["card"] for c in _cards(refused)] == ["permission_request"]
    assert "www.facebook.com" in _text(refused)
    assert temporal.started == [] and _runs_on(key) == []

    # 4 — the host's grant (the approval window posts exactly this).
    granted = client.post("/devices/site-grants", headers=hdr(OWNER), json={"origin": ORIGIN})
    assert granted.status_code == 201, granted.text

    # 5 — the very same confirm (same Idempotency-Key) now starts ONE run on the file.
    ran = _chat(client, conversation, confirm_msg, key=f"{conversation}.k1")
    assert ran.status_code == 200, ran.text
    assert "error" not in [p["type"] for p in _parts(ran)], ran.text
    status = [c for c in _cards(ran) if c["card"] == "run_status"]
    assert status, [c["card"] for c in _cards(ran)]
    (run,) = _runs_on(key)
    assert status[0]["run_id"] == run["run_id"]
    assert (run["tenant_id"], run["initiator"]) == (TENANT, OWNER)
    (name, args, temporal_id, _queue), = temporal.started
    assert name == "RunWorkflow" and temporal_id == run["run_id"]
    assert args[1] == run["workflow_id"]
    run_input = next(k for k, v in run["inputs_json"].items() if v == key)
    assert run_input.endswith("_upload") and args[2][run_input] == key


def _held_confirmation(turn: str) -> dict:
    from services.api.app import get_store

    store = get_store()
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT input_fields FROM human_tasks WHERE task_type='chat_confirm' "
               "AND input_fields @> %s::jsonb", (json.dumps([{"turn_id": turn}]),))
    fields = dict(row)["input_fields"]
    return (json.loads(fields) if isinstance(fields, str) else fields)[0]


def test_no_extraction_request_schema_offers_the_platform_composed_keys():
    """The contract carries ``Source.page_reader`` / ``map_over.{from_input, column,
    on_item_error}`` / ``Output.template``; a model is never offered them (RED when
    ``prompts.PLATFORM_COMPOSED_FIELDS`` stops being stripped)."""
    from services.runtime.ai.process_ir import extract as ex, prompts
    from services.runtime.ai.process_ir.enums import IrElement

    contract = prompts.contract_schema("process-ir.schema.json")["$defs"]
    for def_name, fields in prompts.PLATFORM_COMPOSED_FIELDS.items():
        assert set(fields) <= set(contract[def_name]["properties"]), def_name
    for element in prompts.ELEMENT_DEFS:
        schema = prompts.element_schema(element, turns=1, files=["a.xlsx"],
                                        columns=["Link"], refs=["src_a"],
                                        source_ids=["src_a"], param_keys=["url"])
        for def_name, fields in prompts.PLATFORM_COMPOSED_FIELDS.items():
            body = schema["$defs"].get(def_name)
            if body is not None:
                assert not set(fields) & set(body["properties"]), (element, def_name)
        assert "ProcessIrOutputTemplate" not in schema["$defs"]
    answer = {"items": [{"id": "src_a", "acquire": "device_recording",
                         "page_reader": "facebook-public-post",
                         "evidence": [{"turn": 0, "quote": "x"}]}]}
    problems = ex.schema_problems(prompts.element_schema(IrElement.SOURCE, turns=1), answer)
    assert any("page_reader" in p for p in problems), problems
