"""AD-34 / R-13 (spec ams-inc-08-1-aegis T-19): a write tool receives a platform file by
reference; the bytes exist only in the arguments the hub sends.

Pinned (each red when its guard is removed): the outgoing call carries the base64 and the
real mock accepts it, while the caller's arguments, the output, the audit row and the log hold
none of it; another tenant's ref, a foreign bucket, inline content, an oversized object, a
refused type and a contract with no cap all fail loud with ZERO calls; a tool with no
annotation is untouched; the approval card shows file name + size, never the key or content;
the binding hash covers the ref; a file never leaves for an external server (AD-37).
"""
from __future__ import annotations

import base64
import contextlib
import json
import logging

import pytest

from services.runtime.tools import approval_preview, mcp_client_hub, mcp_egress_guard
from services.runtime.tools import mcp_file_input
from services.runtime.tools.mcp_client_hub import CallIdentity, McpCallError
from services.runtime.tools.mcp_policy import McpPolicyDenied, McpToolPolicy

TENANT, RUN, BUCKET = "fptshop", "run_input_1", "platform-bucket"
KEY = f"tenants/{TENANT}/artifacts/{RUN}/payment-evidence.png"
REF = f"minio://{BUCKET}/{KEY}"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x01" * 2048
B64 = base64.b64encode(PNG).decode()
SERVER, TOOL = "jira-files-write", "jira_add_attachment"
CAP = 5 * 1024 * 1024


def _contract(server: str = SERVER, tool: str = TOOL) -> dict:
    from tools.mcp_mock import load_fixture

    return next(t for t in load_fixture(server)["tools"] if t["name"] == tool)


def _policy(server: str = SERVER, tool: str = TOOL, **over) -> McpToolPolicy:
    decl = _contract(server, tool)
    return McpToolPolicy(**{**dict(
        tenant_id=TENANT, server_key=server, tool_name=tool, base_url="http://mock.test/mcp",
        effects="write", delegation_level="L3", tool_delegation_level="L3",
        idempotency="run_step", token_strategy="approver_pat", timeout_s=30,
        input_schema=decl["input_schema"], output_schema=decl["output_schema"],
        policy_revision="r1", transport="aegis"), **over})


def _args(ref=REF, **over) -> dict:
    return {"issue_key": "FADS-1", "filename": "payment-evidence.png", "mime": "image/png",
            "content_base64": ref, **over}


class _Conn:
    """``rows`` = what was written; ``parents`` = ``runs.parent_run_id`` of the run chain."""

    def __init__(self, parents: dict | None = None):
        self.rows, self.parents, self.read = [], parents or {}, None

    def cursor(self):
        conn = self

        class _Cur:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params):
                if sql.startswith("SELECT parent_run_id FROM runs"):
                    assert params[1] == TENANT
                    conn.read = {"parent_run_id": conn.parents.get(params[0])}
                else:
                    conn.rows.append(params)

            def fetchone(self):
                return conn.read
        return _Cur()


@pytest.fixture
def objects(monkeypatch):
    from services.api import config
    from services.infra import s3_client
    from services.tests._object_store_fixture import InMemoryS3

    store = {f"{BUCKET}/{KEY}": PNG}
    monkeypatch.setattr(s3_client, "get_s3_client", lambda: InMemoryS3(store))
    monkeypatch.setattr(config, "get_s3_bucket", lambda: BUCKET)
    return store


@pytest.fixture
def hub(monkeypatch):
    """The hub with its DB/credential seams stubbed and the REAL mock answering the dial:
    ``sent`` = the arguments that left, each validated by the mock against the fixture."""
    from tools.mcp_mock import MockState, run_call

    sent: list[dict] = []
    current = {"policy": _policy()}

    async def dial(policy, arguments, *, token, idempotency_key, extra_headers=None):
        sent.append(arguments)
        out = run_call(MockState(policy.server_key), policy.server_key, policy.tool_name,
                       dict(arguments), idempotency_key=idempotency_key).output
        return out, 200

    async def token(policy, **_kw):
        return CallIdentity(kind="user", sub="approver", token="pat")

    monkeypatch.setattr(mcp_client_hub, "resolve_tool_policy", lambda *a, **k: current["policy"])
    monkeypatch.setattr(mcp_client_hub, "with_usage_strategy", lambda c, p, **k: p)
    monkeypatch.setattr(mcp_client_hub, "_resolve_token", token)
    monkeypatch.setattr(mcp_client_hub, "_dial", dial)
    return sent, current


async def _call(conn, arguments, **kw):
    return await mcp_client_hub.call_tool(
        conn, tenant_id=TENANT, server_key=SERVER, tool_name=TOOL, arguments=arguments,
        idempotency_key="k1", principal_token="tok", run_id=RUN, **kw)


def _metric(outcome: str) -> float:
    return mcp_file_input.MCP_FILE_INPUT.labels(SERVER, outcome)._value.get()


@pytest.mark.asyncio
async def test_the_call_carries_base64_and_nothing_else_does(hub, objects, caplog):
    sent, _ = hub
    conn, arguments = _Conn(), _args()
    before = _metric("ok")
    with caplog.at_level(logging.DEBUG):
        outcome = await _call(conn, arguments)
    assert sent[0]["content_base64"] == B64 and base64.b64decode(sent[0]["content_base64"]) == PNG
    assert {k: v for k, v in sent[0].items() if k != "content_base64"} == {
        "issue_key": "FADS-1", "filename": "payment-evidence.png", "mime": "image/png"}
    assert arguments == _args()  # the caller's dict (the ledger's request) keeps the ref
    assert outcome.output["attachments"][0]["id"] == "300001"
    assert _metric("ok") == before + 1
    for where in (json.dumps(outcome.output), json.dumps(outcome.egress), repr(outcome),
                  json.dumps(conn.rows), caplog.text):
        assert B64 not in where and B64[:64] not in where
    (run, payload, tenant), = conn.rows
    assert (run, tenant) == (RUN, TENANT)
    assert KEY not in payload and json.loads(payload)["size_bytes"] == len(PNG)
    assert KEY not in caplog.text


@pytest.mark.parametrize("ref, why", [
    (f"minio://{BUCKET}/tenants/long_chau/artifacts/x.png", "another tenant"),
    (f"minio://other-bucket/{KEY}", "a foreign bucket"),
    (B64, "inline content"),
    (f"minio://{BUCKET}/tenants/{TENANT}/../long_chau/x.png", "path traversal"),
], ids=["other-tenant", "foreign-bucket", "inline-content", "traversal"])
@pytest.mark.asyncio
async def test_a_ref_the_run_may_not_read_is_refused_with_zero_calls(hub, objects, ref, why):
    objects[f"{BUCKET}/tenants/long_chau/artifacts/x.png"] = PNG
    objects[f"other-bucket/{KEY}"] = PNG
    sent, _ = hub
    conn, before = _Conn(), _metric("schema")
    with pytest.raises(McpCallError) as err:
        await _call(conn, _args(ref))
    assert sent == [], why
    assert err.value.reason == "schema" and _metric("schema") == before + 1
    assert "long_chau" not in str(err.value) and KEY not in str(err.value)
    assert conn.rows == []  # nothing audited as outbound


@pytest.mark.parametrize("key", [
    f"tenants/{TENANT}/runs/run_other/s03c/evidence.png",   # another person's run, same tenant
    f"tenants/{TENANT}/mcp/hr/ingest/run_other/abc/cv.pdf",
    f"tenants/{TENANT}/uploads/u1/{RUN}.png",               # the name is not a path segment match
])
@pytest.mark.asyncio
async def test_a_file_of_the_tenant_that_no_run_of_this_chain_wrote_is_refused(hub, objects, key):
    """AD-40: ``handoff_only`` hides an input from the forms, a direct POST /runs can still set
    it. Same tenant is not enough: the approver would attach whatever the runner named."""
    sent, _ = hub
    objects[f"{BUCKET}/{key}"] = PNG
    with pytest.raises(McpCallError, match="lượt chạy") as refused:
        await _call(_Conn(), _args(f"minio://{BUCKET}/{key}"))
    assert refused.value.reason == "schema" and key not in str(refused.value)
    assert sent == []


@pytest.mark.asyncio
async def test_the_call_with_no_run_sends_no_file(hub, objects):
    sent, _ = hub
    with pytest.raises(McpCallError, match="lượt chạy"):
        await mcp_client_hub.call_tool(
            _Conn(), tenant_id=TENANT, server_key=SERVER, tool_name=TOOL, arguments=_args(),
            idempotency_key="k1", principal_token="tok", run_id=None)
    assert sent == []


@pytest.mark.asyncio
async def test_the_file_of_the_run_that_handed_over_is_sent(hub, objects):
    """R-13: W1-02 is a child run; the image lies under the W2 run that wrote it."""
    sent, _ = hub
    key = f"tenants/{TENANT}/runs/run_parent/s03c_evidence/evidence.png"
    objects[f"{BUCKET}/{key}"] = PNG
    await _call(_Conn({RUN: "run_parent", "run_parent": None}), _args(f"minio://{BUCKET}/{key}"))
    assert sent[0]["content_base64"] == B64


@pytest.mark.asyncio
async def test_a_cycle_in_the_run_chain_ends(hub, objects):
    sent, _ = hub
    with pytest.raises(McpCallError, match="lượt chạy"):
        await _call(_Conn({RUN: "run_a", "run_a": RUN}),
                    _args(f"minio://{BUCKET}/tenants/{TENANT}/runs/run_other/x.png"))
    assert sent == []


@pytest.mark.asyncio
async def test_over_the_declared_cap_fails_loud_with_zero_calls(hub, objects):
    sent, _ = hub
    objects[f"{BUCKET}/{KEY}"] = b"x" * (CAP + 1)
    with pytest.raises(McpCallError) as err:
        await _call(_Conn(), _args())
    assert sent == [] and err.value.reason == "schema" and str(CAP) in str(err.value)


@pytest.mark.asyncio
async def test_exactly_the_cap_is_sent(hub, objects):
    sent, _ = hub
    objects[f"{BUCKET}/{KEY}"] = b"x" * CAP
    await _call(_Conn(), _args())
    assert len(base64.b64decode(sent[0]["content_base64"])) == CAP


@pytest.mark.asyncio
async def test_a_contract_with_no_cap_is_a_configuration_error(hub, objects):
    sent, current = hub
    schema = json.loads(json.dumps(_contract()["input_schema"]))
    del schema["properties"]["content_base64"]["x-agentos-max-bytes"]
    current["policy"] = _policy(input_schema=schema)
    with pytest.raises(McpCallError) as err:
        await _call(_Conn(), _args())
    assert sent == [] and err.value.reason == "policy"


@pytest.mark.asyncio
async def test_a_type_outside_the_allow_list_is_refused_with_zero_calls(hub, objects):
    sent, _ = hub
    with pytest.raises(McpCallError) as err:
        await _call(_Conn(), _args(mime="application/x-msdownload"))
    assert sent == [] and err.value.reason == "schema"


@pytest.mark.asyncio
async def test_a_tool_with_no_annotation_is_unchanged(hub, objects):
    """A ref in an ordinary argument stays that text; the store is never touched."""
    sent, current = hub
    objects.clear()
    current["policy"] = _policy("jira-write", "jira_add_comment")
    arguments = {"issue_key": "FADS-1", "comment_body": REF}
    conn = _Conn()
    await mcp_client_hub.call_tool(conn, tenant_id=TENANT, server_key="jira-write",
                                   tool_name="jira_add_comment", arguments=arguments,
                                   idempotency_key="k2", principal_token="tok", run_id=RUN)
    assert sent == [arguments] and sent[0] is not None and conn.rows == []
    assert mcp_file_input.resolve_file_inputs(conn, current["policy"], arguments,
                                              run_id=RUN) is arguments


@pytest.mark.asyncio
async def test_an_upstream_error_quoting_the_content_is_masked(hub, objects, monkeypatch):
    async def dial(policy, arguments, **_kw):
        raise McpCallError(f"call failed, response: {arguments['content_base64'][:600]}",
                           reason="http", gateway_reason=arguments["content_base64"][:600])

    monkeypatch.setattr(mcp_client_hub, "_dial", dial)
    with pytest.raises(McpCallError) as err:
        await _call(_Conn(), _args())
    assert B64[:64] not in str(err.value) and B64[:64] not in err.value.gateway_reason
    assert mcp_file_input.CONTENT_MASK in str(err.value) and err.value.reason == "http"


# ── the approval card ────────────────────────────────────────────────────────────────────
def _row(files=None, arguments=None):
    candidate = {"step_id": "s05", "server": SERVER, "tool": TOOL,
                 "arguments": arguments or _args()}
    return approval_preview.describe_action(candidate, strategy="approver_pat", owner="",
                                            runner="", browse_url="", files=files)


def test_the_card_never_shows_a_ref_even_with_no_contract_at_hand():
    shown = json.dumps(_row(arguments={"issue_key": "FADS-1", "content_base64": REF,
                                       "nested": {"a": [REF]}}), ensure_ascii=False)
    assert KEY not in shown and "minio://" not in shown
    assert approval_preview.REF_MASK in shown


def _card(objects, monkeypatch, arguments):
    from services.api import config_integrations
    from services.runtime.tools import mcp_credentials_resolve
    from services.runtime.triggers import targets

    monkeypatch.setattr(mcp_file_input, "resolve_tool_policy", lambda *a, **k: _policy())
    monkeypatch.setattr(mcp_credentials_resolve, "usage_strategies",
                        lambda *a, **k: {SERVER: "approver_pat"})
    monkeypatch.setattr(targets, "worker_owner", lambda *a, **k: "owner")
    monkeypatch.setattr(config_integrations, "get_ticket_browse_url", lambda: "")

    class Store:
        def get_run(self, run_id):
            return {"workflow_id": "wf", "tenant_id": TENANT, "initiator": "runner"}

        @contextlib.contextmanager
        def _conn(self):
            yield _Conn()

    return approval_preview.planned_actions(
        Store(), RUN, [{"step_id": "s05", "server": SERVER, "tool": TOOL,
                        "arguments": arguments}])


def test_planned_actions_show_file_name_and_size_not_key_or_content(objects, monkeypatch):
    (row,) = _card(objects, monkeypatch, _args())
    assert row["arguments"][approval_preview.FILE_ROW] == "payment-evidence.png (2.0 KB)"
    assert "content_base64" not in row["arguments"]
    shown = json.dumps(row, ensure_ascii=False)
    assert KEY not in shown and "minio://" not in shown and B64[:64] not in shown


def test_a_file_the_card_cannot_read_says_so_without_the_key(objects, monkeypatch):
    foreign = f"minio://{BUCKET}/tenants/long_chau/artifacts/x.png"
    (row,) = _card(objects, monkeypatch, _args(foreign))
    assert row["arguments"][approval_preview.FILE_ROW] == (
        "payment-evidence.png (không đọc được tệp)")
    assert "long_chau" not in json.dumps(row, ensure_ascii=False)


def test_the_card_does_not_vouch_for_a_file_of_another_run(objects, monkeypatch):
    key = f"tenants/{TENANT}/runs/run_other/s/x.png"
    objects[f"{BUCKET}/{key}"] = PNG
    (row,) = _card(objects, monkeypatch, _args(f"minio://{BUCKET}/{key}"))
    assert row["arguments"][approval_preview.FILE_ROW] == (
        "payment-evidence.png (không đọc được tệp)")


def test_a_tool_the_policy_denies_has_no_file_row(monkeypatch):
    def denied(*_a, **_k):
        raise McpPolicyDenied("no")

    monkeypatch.setattr(mcp_file_input, "resolve_tool_policy", denied)
    assert mcp_file_input.describe_file_inputs(
        _Conn(), tenant_id=TENANT, server_key=SERVER, tool_name=TOOL, arguments=_args()) == {}


# ── the egress guard (external zone) ─────────────────────────────────────────────────────
@pytest.fixture
def guarded(hub, monkeypatch):
    """The REAL ``enforce_egress`` (hash + approval match), its model-backed stages stubbed."""
    sent, current = hub
    current["policy"] = _policy(zone="external")
    approved = mcp_egress_guard.approval_binding(
        step_id="s05", server_key=SERVER, tool_name=TOOL, arguments=_args())
    evidence = [{**approved, "approval_id": "ap1", "decided_by": "human"}]
    monkeypatch.setattr(mcp_egress_guard, "load_approval_evidence", lambda *a, **k: evidence)
    monkeypatch.setattr(mcp_egress_guard, "_check_data_classes", lambda req: ["c"])
    monkeypatch.setattr(mcp_egress_guard, "_check_identifiers", lambda req: [])

    def guard_write(conn, policy, arguments, *, egress, requester, identity):
        request = mcp_egress_guard.EgressRequest(
            tenant_id=TENANT, server_key=SERVER, tool_name=TOOL, arguments=arguments,
            policy=mcp_egress_guard.ToolEgressPolicy(audience="none"), data_classes=("c",),
            run_id=RUN, step_id="s05", delegation_level="L3")
        decision = mcp_egress_guard.enforce_egress(conn, request, audit=lambda *a: None)
        return dict(decision.audit_fields)

    from services.runtime.tools import mcp_external_call

    monkeypatch.setattr(mcp_external_call, "guard_write", guard_write)
    return sent, approved


@pytest.mark.asyncio
async def test_an_approval_does_not_open_the_external_zone_to_a_file(guarded, objects):
    """AD-37: the guard passes on the approved hash, yet no byte of the file leaves."""
    sent, _ = guarded
    with pytest.raises(McpCallError) as err:
        await _call(_Conn(), _args())
    assert err.value.reason == "policy" and sent == []


@pytest.mark.asyncio
async def test_another_file_than_the_approved_one_is_blocked(guarded, objects):
    sent, _ = guarded
    other = f"minio://{BUCKET}/tenants/{TENANT}/artifacts/other.png"
    objects[f"{BUCKET}/tenants/{TENANT}/artifacts/other.png"] = PNG
    with pytest.raises(mcp_egress_guard.EgressBlocked) as err:
        await _call(_Conn(), _args(other))
    assert err.value.reason == "content_changed" and sent == []


def test_the_binding_card_hides_the_key_but_the_hash_covers_it():
    one = mcp_egress_guard.approval_binding(step_id="s", server_key=SERVER, tool_name=TOOL,
                                            arguments=_args())
    two = mcp_egress_guard.approval_binding(step_id="s", server_key=SERVER, tool_name=TOOL,
                                            arguments=_args(REF + "2"))
    assert KEY not in json.dumps(one, ensure_ascii=False)
    assert one["arguments"]["content_base64"] == approval_preview.REF_MASK
    assert one["content_hash"] != two["content_hash"]


def test_a_catalog_refresh_from_the_real_server_keeps_the_annotation():
    """The live tool publishes no annotation; the wire name is the same, so the stored
    contract key survives ``mcp_catalog_sync`` (why the field keeps its aegis name)."""
    from services.runtime.tools.mcp_contract_keys import refreshed_contract_schema

    upstream = {"type": "object", "properties": {"issue_key": {"type": "string"},
                                                 "filename": {"type": "string"},
                                                 "mime": {"type": "string"},
                                                 "content_base64": {"type": "string"}}}
    merged = refreshed_contract_schema(
        {"input_schema": _contract()["input_schema"], "source": "seed"},
        {"server_key": SERVER, "tool_name": TOOL, "input_schema": upstream})
    field = merged["properties"]["content_base64"]
    assert field["format"] == "agentos-object-content"
    assert field[mcp_file_input.MAX_BYTES_KEY] == CAP


def test_a_file_to_an_external_server_is_refused_before_it_is_read():
    with pytest.raises(McpCallError) as err:
        mcp_file_input.resolve_file_inputs(_Conn(), _policy(zone="external"), _args(), run_id=RUN)
    assert err.value.reason == "policy"
