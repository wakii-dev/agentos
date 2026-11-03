"""AD-S5-2 (OQ-E4-2): a system file a tool returns as a ref reaches the next step as a
PLATFORM ref — fetched through the hub's one door, guarded, stored under the tenant.

E2E-4 on kind: ``inside.fetch_report`` / ``ssc.get_ticket`` / ``long-chill.list_uploads``
answer ``minio://mock/…``; ``object_refs`` refuses any bucket that is not the platform's,
so WF-HR-08 / HR-10 / HR-13 could never complete. Pinned (red when the ingest is removed):

* through ``call_tool`` (the canonical http door, the real mock answering): the declared
  ref comes back as ``minio://<platform bucket>/tenants/<t>/mcp/<server>/ingest/…``, and
  ``read_ref`` (the reader the next step uses) returns the mock's file bytes;
* the download is attributed to the run (``X-AgentOS-Run``), audited without key/content,
  metered;
* guards refuse (nothing stored): too large (streamed, not the declared size), a content
  type outside the allow-list, a zip bomb, a ref with no declared download tool; a ref
  that is already a platform ref of the tenant is left alone (no download);
* the pack seed allows the declared download tool with the tool that names it.
"""
from __future__ import annotations

import base64
import io
import json
import zipfile

import pytest

from services.runtime.tools import http_gateway, mcp_client_hub, mcp_file_ingest
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT, RUN = "fptshop", "run_ingest_1"
BUCKET = "platform-bucket"
REF = f"minio://mock/tenants/{TENANT}/mcp/inside/report-mock-2026-10.csv"


def _contract(server: str, tool: str) -> dict:
    from tools.mcp_mock import load_fixture

    return next(t for t in load_fixture(server)["tools"] if t["name"] == tool)


@pytest.fixture
def store(monkeypatch):
    from services.api import config
    from services.infra import s3_client
    from services.tests._object_store_fixture import InMemoryS3

    objects: dict[str, bytes] = {}
    monkeypatch.setattr(s3_client, "get_s3_client", lambda: InMemoryS3(objects))
    monkeypatch.setattr(config, "get_s3_bucket", lambda: BUCKET)
    return objects


@pytest.fixture
def hub_db(pg_conn):
    apply_to(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
                    "token_strategy, delegation_level, timeout_s) VALUES ('mcps_i', %s, "
                    "'inside', 'http://inside.svc.cluster.local:8000', 'user', 'L0', 30)",
                    (TENANT,))
        for i, name in enumerate(("fetch_report", "download_file")):
            decl = _contract("inside", name)
            cur.execute("INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                        "input_schema, output_schema, effects, delegation_level, idempotency) "
                        "VALUES (%s, %s, 'inside', %s, %s::jsonb, %s::jsonb, 'read', 'L0', "
                        "'none')", (f"mcpt_{i}", TENANT, name, json.dumps(decl["input_schema"]),
                                    json.dumps(decl["output_schema"])))
    pg_conn.commit()
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    return pg_conn


@pytest.fixture
def mock_wire(monkeypatch):
    """The canonical http door answered by the REAL mock (``run_call``), headers kept."""
    from tools.mcp_mock import MockState, run_call

    state, seen = MockState("inside"), []

    async def fetch(client, method, url, *, cap, policy=None, headers=None, json_body=None,
                    **_kw):
        tool = url.rsplit("/", 1)[1]
        seen.append({"tool": tool, "headers": dict(headers or {})})
        out = run_call(state, "inside", tool, dict(json_body or {}), idempotency_key=None,
                       tenant=(headers or {}).get("X-AgentOS-Tenant"),
                       run_id=(headers or {}).get("X-AgentOS-Run")).output
        return HttpFetchResult(status_code=200, body=json.dumps(out).encode())

    monkeypatch.setattr(http_gateway, "fetch", fetch)
    return state, seen


@pytest.mark.asyncio
async def test_a_system_file_reaches_the_next_step_as_a_platform_ref(hub_db, store, mock_wire):
    from services.runtime.object_refs import read_ref_bytes
    from tools.mcp_mock import served_file

    state, seen = mock_wire
    outcome = await mcp_client_hub.call_tool(
        hub_db, tenant_id=TENANT, server_key="inside", tool_name="fetch_report",
        arguments={"report_id": "4205", "period": "2026-10"}, principal_token="usertok",
        run_id=RUN)
    ref = outcome.output["dataset_ref"]
    assert ref.startswith(f"minio://{BUCKET}/tenants/{TENANT}/mcp/inside/ingest/{RUN}/")
    want = base64.b64decode(served_file("inside", REF, TENANT)["content_base64"])
    assert read_ref_bytes(ref, max_bytes=10_000, extra={"tenant_id": TENANT}) == want
    assert [s["tool"] for s in seen] == ["fetch_report", "download_file"]
    assert all(s["headers"]["X-AgentOS-Run"] == RUN for s in seen)
    assert state.stats()["calls_by_run"][RUN] == {"inside.fetch_report": 1,
                                                  "inside.download_file": 1}
    with hub_db.cursor() as cur:
        cur.execute("SELECT payload_json FROM audit_events WHERE event_type = "
                    "'mcp.file.ingested' AND run_id = %s", (RUN,))
        [row] = cur.fetchall()
    assert row["payload_json"]["size_bytes"] == len(want)
    assert "report-mock" not in json.dumps(row["payload_json"])  # no key in the audit


def _policy():
    return mcp_client_hub.McpToolPolicy(
        tenant_id=TENANT, server_key="inside", tool_name="fetch_report", base_url="",
        token_strategy="user", timeout_s=30, input_schema={},
        output_schema=_contract("inside", "fetch_report")["output_schema"], effects="read",
        delegation_level="L0", tool_delegation_level="L0", idempotency="none",
        policy_revision="")


def _answer(body: bytes, content_type: str = "text/csv"):
    async def fetch(tool, arguments):
        fetch.calls.append((tool, arguments))
        return {"content_base64": base64.b64encode(body).decode(), "content_type": content_type,
                "size_bytes": 1}  # a declared size that lies: never trusted
    fetch.calls = []
    return fetch


class _Conn:
    def cursor(self):
        raise AssertionError("a refused file is never audited as ingested")


def _zip_bomb() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/sheet.xml", b"0" * (2 * 1024 * 1024))
    return buf.getvalue()


@pytest.mark.asyncio
@pytest.mark.parametrize(("body", "ctype", "cap"), [
    (b"x" * 2048, "text/csv", 1024),                     # over the cap, streamed
    (b"MZ\x90\x00", "application/x-msdownload", None),  # not an allowed type
    (None, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", None),
], ids=["too_large", "content_type", "zip_bomb"])
async def test_guards_refuse_and_store_nothing(store, monkeypatch, body, ctype, cap):
    if cap:
        monkeypatch.setattr(mcp_file_ingest, "INGEST_MAX_BYTES", cap)
    with pytest.raises(mcp_client_hub.McpCallError) as exc:
        await mcp_file_ingest.ingest_file_refs(
            _Conn(), _policy(), {"dataset_ref": REF},
            fetch=_answer(body if body is not None else _zip_bomb(), ctype), run_id=RUN)
    assert exc.value.reason == "schema"
    assert store == {}


@pytest.mark.asyncio
async def test_a_ref_without_a_download_tool_fails_loud(store):
    policy = _policy()
    schema = json.loads(json.dumps(policy.output_schema))
    del schema["properties"]["dataset_ref"]["x-agentos-download-tool"]
    import dataclasses

    with pytest.raises(mcp_client_hub.McpCallError, match="công cụ tải tệp"):
        await mcp_file_ingest.ingest_file_refs(
            _Conn(), dataclasses.replace(policy, output_schema=schema),
            {"dataset_ref": REF}, fetch=_answer(b"a,b\n"), run_id=RUN)


@pytest.mark.asyncio
async def test_a_platform_ref_of_the_tenant_is_kept_without_a_download(store):
    own = f"minio://{BUCKET}/tenants/{TENANT}/mcp/inside/report.csv"
    fetch = _answer(b"a,b\n")
    out = await mcp_file_ingest.ingest_file_refs(_Conn(), _policy(), {"dataset_ref": own},
                                                 fetch=fetch, run_id=RUN)
    assert out == {"dataset_ref": own} and fetch.calls == []


def test_the_seed_allows_the_declared_download_tool_with_its_tool():
    from services.runtime.workforce_seed.pack_tools import tool_index

    pack = {"schema": 2, "mcp_servers": [{"server_key": "inside",
                                          "allow_tools": ["fetch_report"]}]}
    assert set(tool_index(pack)) == {("inside", "fetch_report"), ("inside", "download_file")}


def test_every_mock_ref_is_declared_and_served():
    """Every ``minio://mock`` ref a fixture answers sits in a declared ref field whose
    download tool the same server serves, with a real file behind it."""
    from tools.mcp_mock import load_fixture, served_file, server_keys

    checked = 0
    for key in server_keys():
        doc = load_fixture(key)
        tools = {t["name"]: t for t in doc["tools"]}
        for tool in tools.values():
            found: list = []
            answers = [*(tool.get("fixtures") or {}).values(),
                       *(tool.get("fixture_overrides") or {}).values()]
            for answer in answers:
                mcp_file_ingest._ref_schemas(tool["output_schema"], answer, found)
            for container, slot, schema in found:
                assert tools[schema["x-agentos-download-tool"]].get("serves_files") is True
                ref = str(container[slot]).replace("{tenant}", TENANT)
                assert served_file(key, ref, TENANT)["size_bytes"] > 0, ref
                checked += 1
        assert json.dumps(doc).count("minio://mock") <= checked or "minio://mock" not in \
            json.dumps(doc)
    assert checked >= 21


# ── inline content (jira-files.jira_get_attachment answers the file itself) ─────────────
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _attachment_policy():
    import dataclasses

    return dataclasses.replace(
        _policy(), server_key="jira-files", tool_name="jira_get_attachment",
        output_schema=_contract("jira-files", "jira_get_attachment")["output_schema"])


class _AuditConn:
    def __init__(self):
        self.rows = []

    def cursor(self):
        conn = self

        class _Cur:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params):
                conn.rows.append(params)
        return _Cur()


@pytest.mark.asyncio
async def test_inline_image_content_becomes_a_platform_ref(store):
    from services.runtime.object_refs import read_ref_bytes

    answer = {"attachment_id": "10009", "filename": "man hinh loi.png", "mime_type": "image/png",
              "size_bytes": 1, "encoding": "base64", "truncated": False, "text": None,
              "base64": base64.b64encode(PNG).decode()}
    conn, fetch = _AuditConn(), _answer(b"")
    out = await mcp_file_ingest.ingest_file_refs(conn, _attachment_policy(), answer,
                                                 fetch=fetch, run_id=RUN)
    ref = out["base64"]
    assert ref.startswith(f"minio://{BUCKET}/tenants/{TENANT}/mcp/jira-files/ingest/{RUN}/")
    assert ref.endswith("/man-hinh-loi.png")  # read_ref sees the extension
    assert read_ref_bytes(ref, max_bytes=10_000, extra={"tenant_id": TENANT}) == PNG
    assert fetch.calls == [] and len(conn.rows) == 1  # no second call; audited once
    assert answer["base64"] != ref  # the caller's dict is not mutated


@pytest.mark.asyncio
async def test_a_text_attachment_is_left_as_text(store):
    answer = {"attachment_id": "10001", "filename": "a.txt", "mime_type": "text/plain",
              "encoding": "text", "text": "hi", "base64": None, "truncated": False}
    out = await mcp_file_ingest.ingest_file_refs(_Conn(), _attachment_policy(), answer,
                                                 fetch=_answer(b""), run_id=RUN)
    assert out == answer and store == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(("mime", "cap"), [("application/zip", None), ("image/png", 16)],
                         ids=["type", "too_large"])
async def test_inline_content_guards_refuse(store, monkeypatch, mime, cap):
    if cap:
        monkeypatch.setattr(mcp_file_ingest, "INGEST_MAX_BYTES", cap)
    answer = {"attachment_id": "1", "filename": "x", "mime_type": mime,
              "base64": base64.b64encode(PNG).decode()}
    with pytest.raises(mcp_client_hub.McpCallError) as exc:
        await mcp_file_ingest.ingest_file_refs(_Conn(), _attachment_policy(), answer,
                                               fetch=_answer(b""), run_id=RUN)
    assert exc.value.reason == "schema" and store == {}


@pytest.mark.asyncio
async def test_inline_content_without_a_type_field_fails_loud(store):
    import dataclasses

    policy = _attachment_policy()
    schema = json.loads(json.dumps(policy.output_schema))
    del schema["properties"]["base64"]["x-agentos-content-type-field"]
    with pytest.raises(mcp_client_hub.McpCallError, match="kiểu tệp"):
        await mcp_file_ingest.ingest_file_refs(
            _Conn(), dataclasses.replace(policy, output_schema=schema),
            {"attachment_id": "1", "base64": "AAAA"}, fetch=_answer(b""), run_id=RUN)
