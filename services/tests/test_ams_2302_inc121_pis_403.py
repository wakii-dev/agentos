"""#2302 G8 fix6 F-101 — the system's business error code survives the ``item_actor_sso`` refusal.

PIS answers an order without a transaction with HTTP 403 + ``PISCoreAPI:00404`` (AD-5). Under
``item_actor_sso`` the platform replaces the system's 403 with a neutral sentence (#2082: never the
system's text, never "Monitor thiếu quyền"), so a step that read the code from the text concluded
``lookup_error`` on every such ticket. Generic fix: the aegis parser keeps the body's error CODE
(only a whole match of ``workflow_step_policy.UPSTREAM_CODE_RE``, never message / details /
validationErrors) on ``McpCallError.upstream_code``; it rides the existing structured path
(``McpCallActivityError`` details → ``item_error_fields`` → ``report[].upstream_code``) and
``s04b_pis_facts`` reads it there. PG-free (``--noconftest`` safe). Red when reverted:

* the parser / hook keeps the bounded code only → ``test_upstream_code_*``, ``test_the_hook_*``
* the bound at the sandbox side → ``test_item_error_fields_*``
* ``refused_for_item_actor`` keeps it beside the neutral sentence → ``test_item_actor_sso_*``
* the rewrites before it keep it → ``test_scrub_*``; across Temporal → ``test_activity_error_*``
* boundary (#2323, quy chuẩn §7.1): the whole INC-12.1 golden through the compiled pack + the
  real hook + the real refusal mapping of every ``item_actor_sso`` server → ``test_boundary_*``
  (and that 403 stays a business answer for the #2352 hold: ``run_faults.classify``)
* F-104: no AMS-sheet step number in a sentence → ``test_no_sheet_step_number_*``
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from temporalio.api.failure.v1 import Failure
from temporalio.converter import DataConverter
from temporalio.exceptions import ApplicationError

from services.runtime.activities.mcp_call import McpCallActivityError
from services.runtime.run_faults import BUSINESS, classify
from services.runtime.tools import mcp_person_pat
from services.runtime.tools.mcp_aegis_result import tool_error_hook, upstream_code
from services.runtime.tools.mcp_client_hub import CallIdentity, McpCallError
from services.runtime.tools.mcp_credentials_call import scrub_secrets
from services.runtime.tools.mcp_gateway_deny import GATEWAY_FORBIDDEN
from services.runtime.tools.mcp_item_actor_sso import ITEM_ACTOR_SSO, refused_for_item_actor
from services.runtime.workflow_step_policy import UPSTREAM_CODE_RE, item_error_fields
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import GoldenMocks, compile_workflows, run_golden
from services.tests._w3_inc121_doubles import INC121, doubles

PIS = "PISCoreAPI:00404"
BODY = {"error": {"code": PIS, "message": "Không tìm thấy thông tin Giao dịch với mã (mẫu)",
                  "details": "chi tiết (mẫu)", "validationErrors": [{"message": "mẫu"}]}}
TEXT_403 = "call failed, status: 403, response: " + json.dumps(BODY, ensure_ascii=False)
SYSTEM = "Hệ thống PIS (mẫu)"
MONITOR = "monitor.mau01@mock.example"
POLICY = SimpleNamespace(token_strategy=ITEM_ACTOR_SSO, tenant_id="fptshop",
                         server_key="ict-pis-read", transport="aegis", zone="internal")
WHO = CallIdentity(kind="user", sub=MONITOR, token="")
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{INC121}.jsonl"
PACK_ID = "ams-w3-finance-reconciliation"


@pytest.fixture()  # not autouse: the plain runner (compare_tests) resolves named fixtures only
def system(monkeypatch):
    monkeypatch.setattr(mcp_person_pat, "system_of", lambda conn, **kw: "pis")
    monkeypatch.setattr(mcp_person_pat, "system_label", lambda conn, **kw: SYSTEM)


def _refusal(text: str = TEXT_403) -> McpCallError:
    """What the hub's aegis hook raises for this tool error (the real hook)."""
    hook = tool_error_hook(qualified="ict-pis-read.getTransactionStatusByOrderCode",
                           output_schema={}, is_write=False)
    with pytest.raises(McpCallError) as exc:
        hook({"isError": True, "content": [{"type": "text", "text": text}]})
    return exc.value


# ── the parser: the bounded code only ─────────────────────────────────────────

@pytest.mark.parametrize(("body", "kept"), [
    (BODY, PIS),                                                    # ABP envelope
    ({"code": PIS, "message": "mẫu"}, PIS),                         # top-level code
    ({"error": {"code": "PISCoreAPI:404"}}, ""),                    # not five digits
    ({"error": {"code": "PISCoreAPI:00404 x"}}, ""),                # not a whole match
    ({"error": {"code": "PIS Core:00404"}}, ""),                    # not letters only
    ({"error": {"code": 404}}, ""),                                 # not text
    ({"error": {"message": PIS}}, ""),                              # a message never counts
    ({"error": {"details": PIS, "validationErrors": [PIS]}}, ""),   # nor details / validation
    ([PIS], ""),                                                    # not an object
])
def test_upstream_code_is_kept_only_in_its_bounded_shape(body, kept):
    assert upstream_code("call failed, status: 403, response: " + json.dumps(body)) == kept


@pytest.mark.parametrize("text", [
    "call failed, status: 403, response: Forbidden " + PIS,         # not JSON
    'call failed, status: 403, response: {"error":{"code":"' + PIS,  # cut short
    "call failed, status: 403",                                      # no body
    'upstream said: response: {"code":"' + PIS + '"}',               # not aegis's form
])
def test_upstream_code_is_empty_without_a_parsable_body(text):
    assert upstream_code(text) == ""


def test_the_hook_keeps_the_code_never_the_message():
    exc = _refusal()
    assert (exc.reason, exc.code, exc.upstream_code) == ("not_permitted", "upstream_forbidden", PIS)
    assert item_error_fields(exc) == {"reason": "not_permitted", "code": "upstream_forbidden",
                                      "upstream_code": PIS}
    plain = _refusal("call failed, status: 403, response: {}")  # no code ⇒ no field
    assert plain.upstream_code == "" and "upstream_code" not in item_error_fields(plain)


def test_item_error_fields_drops_a_value_outside_the_shape():
    for bad in ("Không tìm thấy thông tin Giao dịch", "PISCoreAPI:404", PIS + "\n", 404):
        exc = McpCallError("x", reason="not_permitted", code="upstream_forbidden",
                           upstream_code=bad)  # type: ignore[arg-type]
        assert item_error_fields(exc) == {"reason": "not_permitted", "code": "upstream_forbidden"}
        temporal = ApplicationError("x", {"reason": "http", "upstream_code": bad},
                                    type="McpCallActivityError")
        assert item_error_fields(temporal) == {"reason": "http"}
    assert UPSTREAM_CODE_RE.fullmatch(PIS)


# ── item_actor_sso: neutral sentence + the code beside it ─────────────────────

def test_item_actor_sso_keeps_the_code_beside_the_neutral_sentence(system):
    out = refused_for_item_actor(_refusal(), None, POLICY, WHO)
    assert getattr(out, "final", False) and out.reason == "not_permitted"
    assert out.code == "upstream_forbidden" and out.upstream_code == PIS
    said = str(out)  # #2082 unchanged: the system's text and the person never reach it
    assert SYSTEM in said and "PISCoreAPI" not in said and "Không tìm thấy" not in said
    assert "Monitor" not in said and MONITOR not in said and "không có quyền" not in said
    assert item_error_fields(out) == {"reason": "not_permitted", "code": "upstream_forbidden",
                                      "upstream_code": PIS}


def test_item_actor_sso_gives_no_code_to_a_gateway_refusal(system):
    gateway = McpCallError("x", reason="auth", code=GATEWAY_FORBIDDEN, gateway_reason="UC-x",
                           upstream_code=PIS)  # whatever it carried: the GATEWAY refused
    out = refused_for_item_actor(gateway, None, POLICY, WHO)
    assert out.code == GATEWAY_FORBIDDEN and not getattr(out, "upstream_code", "")


def test_other_strategies_are_unchanged():
    exc = _refusal()
    user = SimpleNamespace(**{**vars(POLICY), "token_strategy": "user"})
    assert refused_for_item_actor(exc, None, user, WHO) is exc  # text keeps the code as before
    assert PIS in str(exc)


def test_scrub_keeps_the_code():
    exc = McpCallError("x tok-secret-1 y", reason="not_permitted", code="upstream_forbidden",
                       upstream_code=PIS)
    out = scrub_secrets(exc, CallIdentity(kind="user", sub=MONITOR, token="tok-secret-1"))
    assert out is not exc and "tok-secret-1" not in str(out) and out.upstream_code == PIS


def test_activity_error_carries_upstream_code_across_temporal():
    conv = DataConverter.default

    def crossed(err: McpCallActivityError) -> ApplicationError:
        failure = Failure()
        conv.failure_converter.to_failure(err, conv.payload_converter, failure)
        return conv.failure_converter.from_failure(failure, conv.payload_converter)

    back = crossed(McpCallActivityError("x", reason="not_permitted", code="upstream_forbidden",
                                        upstream_code=PIS))
    assert item_error_fields(back) == {"reason": "not_permitted", "code": "upstream_forbidden",
                                       "upstream_code": PIS}
    plain = crossed(McpCallActivityError("x", reason="http", code="upstream_unavailable"))
    assert plain.details == ({"reason": "http", "code": "upstream_unavailable"},)  # as before


# ── boundary (#2323): compiled pack → real hook → real refusal → for_each → s04b ──

def _as_the_hub(monkeypatch, strategies: dict[str, str]) -> None:
    """Every MCP answer of the golden mocks reaches the engine as the hub would let it: an
    ``item_actor_sso`` server's refusal through the real ``refused_for_item_actor``."""
    original = GoldenMocks.run

    def run(self, server, tool, arguments, **kw):
        try:
            return original(self, server, tool, arguments, **kw)
        except McpCallError as exc:
            policy = SimpleNamespace(**{**vars(POLICY), "server_key": server,
                                        "token_strategy": strategies.get(server, "user")})
            mapped = refused_for_item_actor(exc, None, policy, WHO)
            if mapped is exc:
                raise
            raise mapped from None

    monkeypatch.setattr(GoldenMocks, "run", run)


def _results(out: Path) -> dict[str, dict]:
    rows = [json.loads(x) for x in (out / "results.jsonl").read_text("utf-8").splitlines()]
    return {r["id"]: r["run"]["outputs"] for r in rows}


def _first(value):
    rows = value["records"] if isinstance(value, dict) and "records" in value else value
    return rows[0]


def test_boundary_pis_403_under_item_actor_sso_concludes_pis_not_found(tmp_path, monkeypatch,
                                                                       system):
    pack = load_pack(PACK_ID)
    wf = next(w for w in pack["workflows"] if w["id"] == INC121)
    strategies = wf["definition"]["mcp_server_strategies"]
    assert strategies["ict-pis-read"] == ITEM_ACTOR_SSO
    _as_the_hub(monkeypatch, strategies)
    code, scores, _ = run_golden(GOLDEN, tmp_path, compile_workflows(pack, "fptshop"),
                                 tenant="fptshop", **doubles(monkeypatch))
    assert code == 0, [c["id"] for c in scores["cases"] if not c["strict"]]  # every case holds
    outs = _results(tmp_path)
    nf = outs["c121_pis_not_found_403"]
    row = nf["s04a_get_transaction_status_by_order_code"]["report"][0]
    assert row["status"] == "failed" and row["upstream_code"] == PIS
    assert "PISCoreAPI" not in row["error"] and "mã 403 của chính hệ thống" in row["error"]
    assert _first(nf["s04b_pis_facts"]["rows_derived"])["not_found"] == 1
    assert _first(nf["s06a_detect"]["decisions"])["check_id"] == "pis_not_found"
    # #2352 D-2: the system's own 403 is a BUSINESS answer, not a system fault, so this run's
    # W1-04 hand-off is not held (a lookup error's is: golden c121_pis_lookup_error, AD-64)
    assert classify(row["reason"], row["code"]) == BUSINESS
    assert nf["s06f_reply_handoff"]["target_workflow"] == "wf_ams_w1_04"
    both = outs["c121_order_and_pis_not_found"]
    assert _first(both["s06a_detect"]["decisions"])["check_id"] == "need_info"


# ── F-104: no AMS-sheet step number in what a requester / Monitor reads ───────

def test_no_sheet_step_number_reaches_a_requester_or_monitor():
    steps = {s["id"]: s for s in next(
        w for w in load_pack(PACK_ID)["workflows"] if w["id"] == INC121)["definition"]["steps"]}
    said = [r["reason"] for r in steps["s06a_detect"]["params"]["rules"]]
    said += [d["expr"] for d in steps["s06e_ticket_text"]["params"]["derivations"]]
    said += [json.dumps(steps[s].get("degrade_when_skipped"), ensure_ascii=False)
             for s in ("s06f_reply_handoff", "s06g_handoff")]
    assert len(said) > 10
    assert [t for t in said if re.search(r"Bước\s*[0-9]", t)] == []
