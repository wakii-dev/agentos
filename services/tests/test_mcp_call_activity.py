"""``mcp_call`` activity — the idempotency ledger, redaction, and the audit row.

The headline property: calling the same (run, step) twice performs exactly ONE
outbound request. That is what makes "approve twice" file one ticket, and it is
asserted by counting the stub gateway's invocations rather than by trusting the
ledger's own bookkeeping.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.activities._ledger_keys import restore_whole_value_keys
from services.runtime.tools import http_gateway, mcp_policy
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT = "fptshop"
IN_SCHEMA = (
    '{"type":"object","required":["requester"],'
    '"properties":{"requester":{"type":"string"},"note":{"type":"string"}}}'
)
OUT_SCHEMA = (
    '{"type":"object","required":["ticket_id"],'
    '"properties":{"ticket_id":{"type":"string"}}}'
)


@pytest.fixture
def seeded(pg_store):
    """Hub tables + one WRITE tool (``ssc.ticket_create``) on the store's DB."""
    with pg_store._conn() as conn:
        apply_to(conn)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
                " token_strategy, delegation_level, timeout_s) "
                "VALUES ('mcps_1', %s, 'ssc', 'http://ssc.svc.cluster.local:8000', "
                " 'user', 'L3', 30)", (TENANT,))
            cur.execute(
                "INSERT INTO mcp_server_tools (id, tenant_id, server_key, "
                " tool_name, input_schema, output_schema, effects, "
                " delegation_level, idempotency) "
                "VALUES ('mcpt_1', %s, 'ssc', 'ticket_create', %s::jsonb, "
                " %s::jsonb, 'write', 'L3', 'run_step')",
                (TENANT, IN_SCHEMA, OUT_SCHEMA))
        conn.commit()
    mcp_policy.invalidate_policy_cache()
    return pg_store


@pytest.fixture
def gateway(monkeypatch):
    """Count outbound requests through the canonical door."""
    calls: list[str] = []

    async def _fake(client, method, url, **kwargs):
        calls.append(url)
        return HttpFetchResult(status_code=200, body=b'{"ticket_id": "SSC-123"}')

    monkeypatch.setattr(http_gateway, "fetch", _fake)
    return calls


def _ctx(store):
    return {"store": store, "run_id": "run_1", "initiator": "finance.lead",
            "vars": {"chain": TENANT}, "principal_token": "usertok"}


async def _call(store, *, step_id="create_ticket", arguments=None, **extra):
    kwargs = {
        "run_id": "run_1", "step_id": step_id, "server": "ssc",
        "tool": "ticket_create",
        "arguments": arguments or {"requester": "finance.lead"},
        "idempotency": "run_step",
    }
    kwargs.update(extra)
    return await mcp_call_mod.mcp_call(_ctx(store), **kwargs)


def _rows(store):
    with store._conn() as conn:
        return store._fetchall(
            conn,
            "SELECT idempotency_key, status, attempts, response_redacted, "
            " server_key, tool_name, run_id, step_id FROM tool_invocations "
            "ORDER BY started_at", ())


# ── the idempotency key ──────────────────────────────────────────────────────


def test_key_is_stable_for_the_same_run_and_step():
    first = mcp_call_mod.idempotency_key("run_1", "create_ticket")
    assert first == mcp_call_mod.idempotency_key("run_1", "create_ticket")
    assert first.startswith("sha256:")


def test_key_cannot_collide_by_concatenation():
    """``run1`` + ``a_b`` must not hash the same as ``run1_a`` + ``b``."""
    assert (mcp_call_mod.idempotency_key("run1", "a_b")
            != mcp_call_mod.idempotency_key("run1_a", "b"))


def test_missing_ids_refuse_rather_than_hash_none():
    with pytest.raises(mcp_call_mod.McpCallActivityError) as err:
        mcp_call_mod.idempotency_key("run_1", None)
    assert err.value.reason == "policy"


# ── the headline property ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_two_identical_calls_make_exactly_one_outbound_request(seeded, gateway):
    first = await _call(seeded)
    second = await _call(seeded)

    assert len(gateway) == 1, "the second attempt must NOT reach upstream"
    assert first["output"] == second["output"] == {"ticket_id": "SSC-123"}
    assert first["reused"] is False and second["reused"] is True
    assert first["idempotency_key"] == second["idempotency_key"]

    rows = _rows(seeded)
    assert len(rows) == 1, "one ledger row per (run, step)"
    assert rows[0]["status"] == "succeeded"


@pytest.mark.asyncio
async def test_a_different_step_is_a_different_key_and_does_call(seeded, gateway):
    await _call(seeded, step_id="create_ticket")
    await _call(seeded, step_id="create_ticket_retry_elsewhere")
    assert len(gateway) == 2
    assert len({r["idempotency_key"] for r in _rows(seeded)}) == 2


@pytest.mark.asyncio
async def test_idempotency_none_still_ledgers_but_does_not_collapse(seeded, gateway):
    """``idempotency='none'`` is for reads: audited, but never deduplicated."""
    await _call(seeded, idempotency="none")
    await _call(seeded, idempotency="none")
    assert len(gateway) == 2
    rows = _rows(seeded)
    assert len(rows) == 2
    assert all(r["idempotency_key"].startswith("once:") for r in rows)


# ── the ledger is written BEFORE the call ────────────────────────────────────


@pytest.mark.asyncio
async def test_a_failed_call_leaves_a_resolvable_failed_row(seeded, monkeypatch):
    async def _boom(client, method, url, **kwargs):
        return HttpFetchResult(status_code=500, body=b"{}")

    monkeypatch.setattr(http_gateway, "fetch", _boom)
    with pytest.raises(mcp_call_mod.McpCallActivityError) as err:
        await _call(seeded)
    assert err.value.reason == "http"

    rows = _rows(seeded)
    assert len(rows) == 1, "the claim row exists even though the call failed"
    assert rows[0]["status"] == "failed"


@pytest.mark.asyncio
async def test_a_retry_after_a_failure_is_allowed_and_counted(seeded, monkeypatch):
    """A crashed/failed attempt must be re-claimable — otherwise a transient
    upstream error would permanently poison the step."""
    state = {"fail": True}

    async def _flaky(client, method, url, **kwargs):
        if state["fail"]:
            state["fail"] = False
            return HttpFetchResult(status_code=503, body=b"{}")
        return HttpFetchResult(status_code=200, body=b'{"ticket_id": "SSC-123"}')

    monkeypatch.setattr(http_gateway, "fetch", _flaky)
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await _call(seeded)
    result = await _call(seeded)

    assert result["output"] == {"ticket_id": "SSC-123"}
    rows = _rows(seeded)
    assert len(rows) == 1 and rows[0]["status"] == "succeeded"
    assert rows[0]["attempts"] == 2, "the re-claim is recorded, not hidden"


@pytest.mark.asyncio
async def test_a_schema_violation_never_reaches_upstream(seeded, gateway):
    with pytest.raises(mcp_call_mod.McpCallActivityError) as err:
        await _call(seeded, arguments={"requester": 42})
    assert err.value.reason == "schema"
    assert gateway == []


# ── audit + redaction ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_ledger_records_identity_and_the_redacted_response(seeded, gateway):
    await _call(seeded)
    row = _rows(seeded)[0]
    assert (row["server_key"], row["tool_name"]) == ("ssc", "ticket_create")
    assert (row["run_id"], row["step_id"]) == ("run_1", "create_ticket")
    # Stored through the redactor; the ticket id carries no PII so it survives.
    assert row["response_redacted"] == {"ticket_id": "SSC-123"}


@pytest.mark.asyncio
async def test_redaction_failure_stores_a_marker_not_the_raw_payload(
    seeded, gateway, monkeypatch,
):
    """Fail-closed: if we cannot prove a payload is clean we must not persist it."""
    import services.runtime.ai.redactor as redactor_mod

    class Exploding:
        def redact(self, *_a, **_k):
            raise RuntimeError("redactor down")

    monkeypatch.setattr(redactor_mod, "Redactor", Exploding)
    await _call(seeded, arguments={"requester": "finance.lead", "note": "x"})
    row = _rows(seeded)[0]
    assert row["response_redacted"] == {"__redaction_failed__": True}


@pytest.mark.asyncio
async def test_audit_event_is_written_for_a_successful_call(seeded, gateway):
    await _call(seeded)
    with seeded._conn() as conn:
        events = seeded._fetchall(
            conn,
            # No LIKE '…%' here: psycopg parses a bare '%' in the SQL as a
            # placeholder and rejects the statement.
            "SELECT event_type, payload_json FROM audit_events "
            "WHERE event_type IN ('tool.call.succeeded','tool.call.failed')", ())
    assert [e["event_type"] for e in events] == ["tool.call.succeeded"]
    payload = events[0]["payload_json"]
    assert payload["server"] == "ssc" and payload["tool"] == "ticket_create"
    # The effective level is recorded so an audit can answer "at what authority?"
    assert payload["delegation_level"] == "L3"


# ── guards on the inputs ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_missing_tenant_is_refused(seeded, gateway):
    with pytest.raises(mcp_call_mod.McpCallActivityError) as err:
        await mcp_call_mod.mcp_call(
            {"store": seeded, "run_id": "run_1", "vars": {}},
            run_id="run_1", step_id="s", server="ssc", tool="ticket_create",
            arguments={"requester": "x"})
    assert err.value.reason == "policy"
    assert gateway == []


@pytest.mark.asyncio
async def test_a_step_input_naming_another_tenant_is_refused_not_followed(seeded, gateway):
    """Senior review 2026-10-25: ``inputs.tenant_id`` used to WIN over the run's chain, so
    an authored value re-pointed the call at another tenant's server and credential."""
    with pytest.raises(mcp_call_mod.McpCallActivityError) as err:
        await _call(seeded, tenant_id="other_tenant")
    assert err.value.reason == "policy" and "đơn vị khác" in str(err.value)
    assert gateway == []


@pytest.mark.asyncio
async def test_missing_server_or_tool_is_refused(seeded, gateway):
    with pytest.raises(mcp_call_mod.McpCallActivityError) as err:
        await mcp_call_mod.mcp_call(
            _ctx(seeded), run_id="run_1", step_id="s", tool="ticket_create",
            arguments={"requester": "x"})
    assert err.value.reason == "policy"
    assert gateway == []


def test_activity_is_registered_under_its_canonical_name():
    from services.runtime.activities import REGISTRY

    assert REGISTRY.get("mcp_call") is mcp_call_mod.mcp_call


@pytest.mark.asyncio
async def test_upstream_error_text_is_redacted_before_it_becomes_the_step_error(
        seeded, monkeypatch):
    """Review Pass 2: a JSON-RPC error / isError text quoted from the company system
    reaches the Portal as the step error — redacted like a response. RED when the
    activity re-raises ``str(exc)`` verbatim."""
    from services.runtime.tools import mcp_client_hub

    async def _refuse(*_a, **_k):
        raise mcp_client_hub.McpCallError(
            "inside báo lỗi: nhân viên nguyen.van.a@fpt.com.vn không tồn tại", reason="http")

    monkeypatch.setattr(mcp_client_hub, "call_tool", _refuse)
    with pytest.raises(mcp_call_mod.McpCallActivityError) as err:
        await _call(seeded)
    assert err.value.reason == "http"
    assert "nguyen.van.a@fpt.com.vn" not in str(err.value)


@pytest.mark.asyncio
async def test_a_system_error_code_rides_the_step_error_details(seeded, monkeypatch):
    """#2302 F-120: the hub error's bounded ``upstream_code`` reaches the step error's details
    (what ``item_error_fields`` reads on the workflow side); a final refusal is not re-run.
    RED when the activity raises without ``upstream_code=``."""
    from services.runtime.tools import mcp_client_hub

    async def _refuse(*_a, **_k):
        err = mcp_client_hub.McpCallError(
            "Hệ thống (mẫu) không trả dữ liệu", reason="not_permitted",
            code="upstream_forbidden", upstream_code="PISCoreAPI:00404")
        err.final = True  # as ``refused_for_item_actor`` marks it
        raise err

    monkeypatch.setattr(mcp_client_hub, "call_tool", _refuse)
    with pytest.raises(mcp_call_mod.McpCallActivityError) as err:
        await _call(seeded)
    assert err.value.details[0] == {"reason": "not_permitted", "code": "upstream_forbidden",
                                    "upstream_code": "PISCoreAPI:00404"}
    assert err.value.non_retryable


# ── #2560: a whole-value tracker key survives the ledger redaction ───────────────────────

@pytest.mark.parametrize("key", ["VADS-34802", "TADS-34802"])
def test_a_whole_value_ticket_key_stays_readable_in_the_ledger_copy(key):
    """The key is a lookup key; the NER layer used to mask some keys as a person name."""
    out = mcp_call_mod._redact(
        {"issue_key": key, "nested": {"k": key}, "keys": [key, "free text"],
         "comment_body": "Nguyen Van An said hi"}, TENANT)
    assert out["issue_key"] == key
    assert out["nested"]["k"] == key
    assert out["keys"][0] == key
    assert "Nguyen Van An" not in out["comment_body"]


# ── #3143: the id a tool returns survives the ledger redaction ──────────────────────────
# Evidence: from 2026-12-09 Jira comment ids reached 1680000 and the phone rule masked them
# («PHONE_NUMBER_1»), so _platform_writes lost the bot's own comments ⇒ use cases re-ran.

@pytest.mark.parametrize("cid", ["1680000", "1696291", "1699134"])
def test_a_returned_comment_id_stays_readable_in_the_ledger_copy(cid):
    out = mcp_call_mod._redact(
        {"id": cid, "created": "2026-12-12T11:43:44.120+0700",
         "comment_id": cid, "attachments": [{"id": cid, "filename": "a.png"}]}, TENANT)
    assert out["id"] == cid
    assert out["comment_id"] == cid
    assert out["attachments"][0]["id"] == cid


def test_a_phone_number_outside_an_id_key_stays_masked():
    phone = "0912345678"
    out = mcp_call_mod._redact(
        {"id": "1696291", "phone": phone, "comment_body": f"gọi em số {phone} nhé"}, TENANT)
    assert out["id"] == "1696291"
    assert phone not in json.dumps(out, ensure_ascii=False)


def test_only_a_bare_number_under_an_id_key_is_restored_by_the_helper():
    assert restore_whole_value_keys({"id": "1696291"}, {"id": "«PHONE_NUMBER_1»"}) \
        == {"id": "1696291"}
    assert restore_whole_value_keys({"note": "1696291"}, {"note": "«PHONE_NUMBER_1»"}) \
        == {"note": "«PHONE_NUMBER_1»"}
    assert restore_whole_value_keys({"id": "id 0912345678"}, {"id": "id «PHONE_NUMBER_1»"}) \
        == {"id": "id «PHONE_NUMBER_1»"}


def test_a_key_inside_free_text_is_not_restored_by_the_helper():
    raw = "see VADS-34802 please"
    assert restore_whole_value_keys({"t": raw}, {"t": "see «NAME_1» please"}) \
        == {"t": "see «NAME_1» please"}
    assert restore_whole_value_keys({"t": "VADS-34802"}, {"t": "«NAME_1»"}) \
        == {"t": "VADS-34802"}


def test_a_shape_mismatch_keeps_the_redacted_node():
    assert restore_whole_value_keys(
        {"k": ["VADS-1", "VADS-2"]}, {"k": ["«NAME_1»"]}) == {"k": ["«NAME_1»"]}
    assert restore_whole_value_keys("VADS-1", {"k": "«NAME_1»"}) \
        == {"k": "«NAME_1»"}


def test_the_redaction_marker_path_never_restores_a_key(monkeypatch):
    import services.runtime.ai.redactor as redactor_mod

    class Exploding:
        def redact(self, *_a, **_k):
            raise RuntimeError("redactor down")

    monkeypatch.setattr(redactor_mod, "Redactor", Exploding)
    assert mcp_call_mod._redact({"issue_key": "VADS-34802"}, TENANT) == {
        "__redaction_failed__": True}
