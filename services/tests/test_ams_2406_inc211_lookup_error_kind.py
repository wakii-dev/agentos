"""#2406 (INC-21.1 1.11.0) — a failed lookup never blames the codes without evidence.

Reproduced on CI: FADS-52688 ``run_1e6787568ea2466b`` — every RSA ICT read of the Monitor was
refused by the platform (cross-tenant staff R-7: «Anh/chị … thuộc đơn vị long_chau nên chưa được
làm việc ở đơn vị fptshop …», ``mcp_person_pat_home.park_refusal``); FADS-52423
``run_c748c31735544e7a`` — every getProductBySku answered aegis 503 «failure to get a peer from
the ring-balancer» (code ``upstream_unavailable``). Both runs degraded with «… AMS kiểm tra lại mã
shop / mã sản phẩm rồi chạy lại» — the requester's data blamed for a system / permission fault.

Pinned (red on origin/ci) — a kind only on positive evidence:
  * ``system`` = the hub's code in ``run_faults.SYSTEM_CODES`` or reason ``timeout``, or HTTP 429 /
    5xx through ``ams_tool_error_labels.kind`` ⇒ «hệ thống tra cứu tạm lỗi, chạy lại sau»;
  * ``data`` = code ``not_found`` or HTTP 404 ⇒ «AMS kiểm tra lại mã shop / mã sản phẩm …»;
  * anything else (R-7, R-4, Console, policy, session, the system's own 403, unknown) ⇒ ``refused``:
    the advice is the PLATFORM's own first sentence of the error + « — AMS xử lý theo lỗi trên
    rồi chạy lại» (one source: the platform already words these causes for people);
  * the per-SKU lookup_failed lines (internal) carry the advice; the requester line is unchanged.
Every error is built through the REAL path that raises it on INC-21.1 (item_actor_sso)."""
from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from services.runtime import run_faults
from services.runtime.executor import _resolve_value
from services.runtime.step_for_each import describe_item_error
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.workflow_step_policy import item_error_fields
from services.tests import test_ams_2498_inc211_sku_tokens as fx
from services.tests import test_s3_w2_inc211 as inc21
from services.tests._golden_fake_engine import PACKS

W2 = "ams-w2-order-payment-investigation"
WF = "wf_ams_inc_21_1"
RING = "call failed, status: 503, response: failure to get a peer from the ring-balancer"
SHOP_WRONG = ('call failed, status: 404, response: {"status":404,"code":'
              '"RSA_ADJUST_ORDER_SHOP_CODE_WRONG","message":"Mã shop không đúng"}')
CHECK_CODE = "AMS kiểm tra lại mã shop / mã sản phẩm rồi chạy lại"
SYSTEM = "hệ thống tra cứu tạm lỗi, chạy lại sau"
TAIL = " — AMS xử lý theo lỗi trên rồi chạy lại"


# ── the real paths that raise each error ─────────────────────────────────────────────────────

def _aegis(text: str) -> McpCallError:
    """An aegis tool error (HTTP 200, ``isError``) read by the hub (``tool_error_hook``)."""
    from services.runtime.tools.mcp_aegis_result import tool_error_hook
    from services.runtime.tools.mcp_wire import tool_output

    q = "ict-boom-read.getProductBySku"
    try:
        tool_output({"isError": True, "content": [{"type": "text", "text": text}]}, qualified=q,
                    tool_error=tool_error_hook(qualified=q, output_schema={}, is_write=False))
    except McpCallError as exc:
        return exc
    raise AssertionError("no error raised")


def _tool_meta(code: str) -> McpCallError:
    """A tool's own contract error code (``_meta["io.agentos/error"].code``)."""
    from services.runtime.tools.mcp_wire import ERROR_META_KEY, tool_output

    try:
        tool_output({"isError": True, "content": [{"type": "text", "text": "denied"}],
                     "_meta": {ERROR_META_KEY: {"code": code}}}, qualified="x.y")
    except McpCallError as exc:
        return exc
    raise AssertionError("no error raised")


class _Store:
    @contextmanager
    def _conn(self):
        yield None


def _tenant_refusal() -> McpCallError:
    """FADS-52688: the R-7 refusal — the real ``park_refusal`` on the directory double."""
    from services.runtime.tools.mcp_person_pat_home import park_refusal

    exc = park_refusal(_Store(), person="monitor.test", tenant_id="fptshop")
    assert exc is not None
    return exc


def _gateway_403(reason: str = "") -> McpCallError:
    """The gateway's 403 (``gateway_refusal``) as INC-21.1's item_actor_sso read sees it
    (``refused_for_item_actor``, the hub's own re-reading — mcp_client_hub call_tool)."""
    from services.runtime.tools import mcp_item_actor_sso as ia
    from services.runtime.tools.mcp_gateway_deny import gateway_refusal

    class _R:
        status_code, content_type, body = 403, "text/plain", b""
        headers = {"x-authz-reason": reason} if reason else {}

    policy = SimpleNamespace(token_strategy=ia.ITEM_ACTOR_SSO, tenant_id="fptshop",
                             server_key="ict-boom-read")
    return ia.refused_for_item_actor(gateway_refusal(_R()), None, policy,
                                     SimpleNamespace(sub="monitor.test"))


def _item_actor_upstream_403() -> McpCallError:
    from services.runtime.tools import mcp_item_actor_sso as ia

    policy = SimpleNamespace(token_strategy=ia.ITEM_ACTOR_SSO, tenant_id="fptshop",
                             server_key="ict-boom-read")
    return ia.refused_for_item_actor(_aegis("call failed, status: 403, response: forbidden"), None,
                                     policy, SimpleNamespace(sub="monitor.test"))


def _policy_denied() -> McpCallError:
    """``McpPolicyDenied`` read by the real ``call_tool`` (reason not_permitted, no code)."""
    from services.runtime.tools import mcp_client_hub as hub
    from services.runtime.tools.mcp_policy import McpPolicyDenied

    def deny(conn, **kw):
        raise McpPolicyDenied("Công cụ ict-boom-read.getProductBySku không nằm trong danh sách "
                              "được phép của đơn vị.")

    orig, hub.resolve_tool_policy = hub.resolve_tool_policy, deny
    try:
        asyncio.run(hub.call_tool(None, tenant_id="fptshop", server_key="ict-boom-read",
                                  tool_name="getProductBySku", arguments={}))
    except McpCallError as exc:
        return exc
    finally:
        hub.resolve_tool_policy = orig
    raise AssertionError("no error raised")


@pytest.fixture(autouse=True)
def _doubles(monkeypatch):
    from services.runtime.tools import mcp_person_pat
    from services.runtime.workers import cross_tenant_staff as xts

    monkeypatch.setattr(xts, "home_identity", lambda person: ((), "long_chau"))
    monkeypatch.setattr(xts, "access", lambda conn, **kw: xts.Access("none"))
    monkeypatch.setattr(xts, "count", lambda *a, **kw: None)
    monkeypatch.setattr(mcp_person_pat, "system_of", lambda conn, **kw: "ict")
    monkeypatch.setattr(mcp_person_pat, "system_label", lambda conn, **kw: "RSA ICT")


def _rep(exc: BaseException | None) -> dict:
    if exc is None:
        return {"index": 0, "status": "succeeded"}
    return {"index": 0, "status": "failed", "error": describe_item_error(exc),
            **item_error_fields(exc)}


def _first_sentence(exc: BaseException) -> str:
    return str(exc).split(". ")[0].rstrip(".")[:200]


#: name → (exception, kind). A refusal's advice = its own first sentence + TAIL.
CASES = {
    "ring_balancer_503": (lambda: _aegis(RING), "system"),
    "timeout": (lambda: McpCallError("Hết thời gian chờ.", reason="timeout"), "system"),
    "aegis_502_generic": (lambda: _aegis("call failed, status: 502, response: bad gateway"),
                          "system"),
    "shop_code_wrong_404": (lambda: _aegis(SHOP_WRONG), "data"),
    "tenant_refusal_fads_52688": (_tenant_refusal, "refused"),
    "gateway_403_r4": (_gateway_403, "refused"),
    "gateway_403_console": (lambda: _gateway_403("UC-FS-021 not allowed on tools ict-boom-read"),
                            "refused"),
    "item_actor_upstream_403": (_item_actor_upstream_403, "refused"),
    "policy_denied": (_policy_denied, "refused"),
    "tool_meta_forbidden": (lambda: _tool_meta("forbidden"), "refused"),
    "gateway_no_status": (lambda: McpCallError("Cổng MCP không phản hồi sau khi thử lại.",
                                               reason="http"), "refused"),
}


def _s03b(reports: list[tuple[dict, dict, dict]], md=({"x": 1},)) -> dict:
    """s03b_sku_list over one SKU per ``(boom, pim, stock)`` report row (its real bindings)."""
    p = fx.pack()
    table = next(t for t in p["tables"] if t["name"] == "ams_tool_error_labels")
    n = len(reports)
    row = {"codes": [f"9900012{i}" for i in range(n)], "ready": 1, "shop": "99901", "skus_text": "x",
           "missing_text": "", "groups_wanted": ["BoomGia"], "groups_named": ["BoomGia"],
           "print_symptom": 0, "boom_items": [{}] * n, "pim_items": [{}] * n, "stock_items": [{}] * n,
           "boom_report": [r[0] for r in reports], "pim_report": [r[1] for r in reports],
           "stock_report": [r[2] for r in reports], "use_case": "INC-21.1", "project": "FADS",
           "ticket_created": "", "md_table": list(md), "err_labels": table["rows"]}
    return inc21._derive(fx.steps(p)["s03b_sku_list"]["params"], row)


def _degrade(s03b: dict) -> str:
    case = fx.steps(fx.pack())["s05h_handoff"]["degrade_when_skipped"]["cases"][0]
    assert case["when"] == "s05c_conclusion_order.rows_sorted.0.check_id == 'lookup_failed'"
    return _resolve_value(case["reason"], {"s03b_sku_list": {"rows_derived": [s03b]}}, fail_loud=True)


# ── the degrade sentence: a kind only on evidence, else the platform's own words ─────────────

@pytest.mark.parametrize("name", list(CASES))
def test_every_sku_failing_says_the_advice_of_its_evidence(name):
    make, kind = CASES[name]
    exc, ok = make(), _rep(None)
    out = _s03b([(ok, _rep(exc), ok), (ok, _rep(exc), ok)])
    assert [s["lookup_kind"] for s in out["skus"]] == [kind, kind]
    want = {"system": SYSTEM, "data": CHECK_CODE}.get(kind) or _first_sentence(exc) + TAIL
    assert out["lookup_kind"] == kind and out["lookup_advice"] == want
    text = _degrade(out)
    assert text.endswith("— chưa kết luận, chưa chuyển WF-W1-02; " + want + ".")
    assert (CHECK_CODE in text) == (kind == "data")


def test_the_real_reasons_of_the_refusals():
    """The bounded fields the hub leaves — why none of them may name a cause by itself."""
    got = {n: (lambda r: (r.get("reason"), r.get("code")))(_rep(CASES[n][0]()))
           for n in ("tenant_refusal_fads_52688", "gateway_403_r4", "gateway_403_console",
                     "item_actor_upstream_403", "policy_denied", "tool_meta_forbidden")}
    assert got == {"tenant_refusal_fads_52688": ("not_permitted", None),
                   "gateway_403_r4": ("not_permitted", "forbidden"),
                   "gateway_403_console": ("not_permitted", "forbidden"),
                   "item_actor_upstream_403": ("not_permitted", "upstream_forbidden"),
                   "policy_denied": ("not_permitted", None),
                   "tool_meta_forbidden": ("http", "forbidden")}


def test_fads_52688_says_the_r7_sentence_never_check_the_codes():
    rep = _rep(_tenant_refusal())
    assert "thuộc đơn vị long_chau nên chưa được làm việc ở đơn vị fptshop" in rep["error"]
    text = _degrade(_s03b([(rep, rep, rep)]))
    assert CHECK_CODE not in text
    assert ("; Anh/chị monitor.test thuộc đơn vị long_chau nên chưa được làm việc ở đơn vị fptshop; "
            "quy trình không dùng mã truy cập hay phiên của người khác" + TAIL + ".") in text


def test_a_refusal_wins_over_a_system_error_and_both_over_data():
    ok, sys_, ref, data = (_rep(None), _rep(_aegis(RING)), _rep(_tenant_refusal()),
                           _rep(_aegis(SHOP_WRONG)))
    out = _s03b([(data, sys_, ok), (ok, ok, data), (ref, ok, data), (ok, ok, ok)])
    assert [s["lookup_kind"] for s in out["skus"]] == ["system", "data", "refused", ""]
    assert [s["lookup_advice"] for s in out["skus"]][:2] == [SYSTEM, CHECK_CODE]
    assert out["skus"][2]["lookup_advice"].endswith(TAIL) and out["skus"][3]["lookup_advice"] == ""
    assert out["lookup_kind"] == "refused" and out["lookup_advice"] == out["skus"][2]["lookup_advice"]
    out = _s03b([(data, sys_, ok), (ok, ok, data)])
    assert (out["lookup_kind"], out["lookup_advice"]) == ("system", SYSTEM)


def test_an_empty_masterdata_table_asks_for_the_table_not_the_codes():
    ok = _rep(None)
    out = _s03b([(ok, ok, ok)], md=())
    assert out["lookup_kind"] == "masterdata"
    assert CHECK_CODE not in _degrade(out) and "ams_boom_masterdata" in out["lookup_advice"]


# ── the ticket_note handed to W1-02 (→ Jira) never carries the raw error ─────────────────────

NEUTRAL = "chưa tra được dữ liệu lúc chạy nên chưa kết luận SKU này — xem lý do ở lượt chạy AgentOS."


@pytest.mark.parametrize("name", list(CASES))
def test_a_team_handover_with_a_failing_sku_hands_a_neutral_note(name):
    """A Data conclusion + one SKU whose lookup failed: the note W1-02 writes on Jira (s05f
    ticket_note → s05h ticket_note) names the SKU and nothing of the error — no report[].error
    text, no person, no «McpCallError»; the raw error + advice stay in the s05h degrade reason
    and the AgentOS card (s05g detail)."""
    exc, ok = CASES[name][0](), _rep(None)
    rep = _rep(exc)
    sku = _s03b([(ok, rep, ok)])["skus"][0]
    rows = fx.branch_rows(fx.pack())
    failing = dict(rows["lookup_failed"], sku="99000123", lookup_ok=0, lookup_note=sku["lookup_error"],
                   lookup_kind=sku["lookup_kind"], lookup_advice=sku["lookup_advice"])
    lines, out = fx.render(fx.pack(), [rows["not_in_boom_data"], failing])
    assert out["handoff_pl"] == "Data"
    note = out["ticket_note"]
    assert f"SKU 99000123: {NEUTRAL}" in note.split("\n")
    for leak in (rep["error"], rep["error"].split(": ", 1)[-1][:40], "McpCallError", "monitor.test",
                 "ict-boom-read", sku["lookup_advice"]):
        assert leak not in note, leak
    assert lines[1]["ticket_line"] == lines[1]["team_line"] == f"SKU 99000123: {NEUTRAL}"
    assert lines[1]["detail"] == "Chưa tra được: " + sku["lookup_error"]  # the AgentOS card keeps it
    assert lines[1]["comment_line"] == "SKU 99000123: chưa tra được dữ liệu lúc kiểm nên chưa kết luận."


def test_the_masterdata_empty_line_keeps_its_platform_note():
    base = fx.branch_rows(fx.pack())["lookup_failed"]  # lookup_ok = 1: the table is empty
    lines, _out = fx.render(fx.pack(), [base])
    assert lines[0]["team_line"].endswith("(Bảng tra cứu định nghĩa in boom (ams_boom_masterdata) đang "
                                          "rỗng) nên chưa kết luận SKU này.")


def test_without_any_evidence_the_ticket_advice_is_neutral():
    ok = _rep(None)
    out = _s03b([(ok, ok, ok)])
    assert (out["lookup_kind"], out["lookup_advice"]) == (
        "unknown", "chưa tra được dữ liệu — xem lý do ở lượt chạy AgentOS")


# ── one source, the copies agree ─────────────────────────────────────────────────────────────

def test_only_the_system_codes_and_not_found_are_mapped():
    ders = fx.steps(fx.pack())["s03b_sku_list"]["params"]["derivations"]
    km = inc21._derive({"column_formats": {}, "derivations": [
        next(x for x in ders if x["as"] == "kind_of")]}, {"x": 1})["kind_of"]
    assert {k for k, v in km.items() if v == "system"} == run_faults.SYSTEM_CODES
    assert km == {**{c: "system" for c in run_faults.SYSTEM_CODES}, "not_found": "data"}


def test_the_table_kind_column_and_the_copies_agree():
    fin = fx.pack()
    overlay = json.loads((PACKS / f"authoring/{W2}.json").read_text("utf-8"))
    tables = [next(t for t in p if t["name"] == "ams_tool_error_labels")
              for p in (fin["tables"], overlay["pack"]["tables"])]
    for t in tables:
        assert t["version"] == "1.2.0"
        assert [c["name"] for c in t["columns"]] == ["status", "match", "server", "label", "kind"]
        kinds = {(r["status"], r["match"], r["server"]): r["kind"] for r in t["rows"] if r["kind"]}
        assert kinds == {(s, "", ""): "system" for s in ("429", "500", "502", "503", "504")} \
            | {("404", "", ""): "data"}
    assert tables[0]["rows"] == tables[1]["rows"]
    wf = next(w for w in fin["workflows"] if w["id"] == WF)
    assert wf["version"] == overlay["workflows"][WF]["version"] == "1.13.1"  # #2535: 1.13.0 (không lỗi ⇒ Support Request); #2518: 1.12.0
    assert any(c.startswith("#2406 (2026-11-27") for c in fin["_comment"])
    assert any(c.startswith("#2406 (2026-11-27") for c in overlay["pack"]["_comment"])
    s05h = fx.steps(fin)["s05h_handoff"]["degrade_when_skipped"]["cases"][0]["reason"]
    assert "${s03b_sku_list.rows_derived.0.lookup_advice}" in s05h and CHECK_CODE not in s05h
