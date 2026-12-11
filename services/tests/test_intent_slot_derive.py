"""R-4 / R-5 (spec access-request-chat-self-service) — inputs read out of a pasted link.

Red when reverted:
  * a link is ONE ``url`` candidate: a code / number / date inside it is not offered as
    another value (a pasted ticket never fills an issue-code slot by accident);
  * 8 Jira/Confluence link forms give the right project / space / page id through the
    DATA declared ``x-agentos-derive`` (no use-case code); a host the tenant did not
    declare gives nothing; the hosts come from ``intent.derive_hosts.<name>``;
  * a ``pageId`` link reads the space through a READ tool as the requester; a failed
    read (404) or a space the system does not list leaves the slot asked with a reason;
  * two links naming different values ask; a link value wins over a word of the text;
  * a caller value always wins; one (tool, arguments) is called once per turn;
  * a declaration can never bind the person's login, and the gateway never fills the
    account from it (QĐ-1); a non-read tool is refused before any call;
  * the S0 redactor keeps the link and the account codes the turn carries;
  * R-21: an input is read from ANOTHER input's value (``from_slot`` prefix, a
    ``{slot.x}`` read) in a second pass after the fill; one read per (tool, args) per
    turn; a failed read / a source that does not fit leaves the slot asked with a
    reason naming the source; a caller value wins; a link fills the source and both
    inputs read from it in the same turn; a declaration naming an unknown input or a
    chain is refused at seed time.
Synthetic hosts and data only.
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from services.runtime.intent import config as intent_config
from services.runtime.intent import gateway as intent_gateway
from services.runtime.intent import slot_derive, slot_options, slots
from services.runtime.intent.slot_derive import DERIVE_KEY, DeriveSpecError
from services.runtime.intent.slot_values import extract
from services.runtime.intent.slots import fill_deterministic, spec_from_input
from services.runtime.tools.mcp_client_hub import McpCallError

JIRA = "jira.example.test"
WIKI = "wiki.example.test"
HOSTS = {"jira": frozenset({JIRA}), "confluence": frozenset({WIKI})}

D_PROJECT = {"from_url": {"hosts_config": "jira",
                          "path": ["/browse/{value}-{_}", "/projects/{value}/"]}}
D_SPACE = {"from_url": {"hosts_config": "confluence",
                        "path": ["/display/{value}", "/spaces/{value}/"]},
           "from_tool": [
               {"server": "confluence", "tool": "confluence_get_page",
                "args": {"page_id": "{query.pageId}"}, "take": "/space"},
               {"server": "confluence", "tool": "confluence_list_spaces",
                "args": {"space_key": "{value}"}, "take": "/spaces/*/key",
                "verify": True}]}
D_PAGE = {"from_url": {"hosts_config": "confluence",
                       "path": ["/spaces/{_}/pages/{value}/"], "query": "pageId"}}
DECLARED = {"jira_project": D_PROJECT, "space_key": D_SPACE, "page_id": D_PAGE}

SPECS = (
    spec_from_input({"name": "username", "label": "Tài khoản", "max_length": 128}),
    spec_from_input({"name": "jira_project", "label": "Project Jira", "required": False,
                     "pattern": "^[A-Z][A-Z0-9_]{1,9}$"}),
    spec_from_input({"name": "space_key", "label": "Space Confluence", "required": False,
                     "pattern": "^~?[A-Z][A-Z0-9_]{0,63}$"}),
    spec_from_input({"name": "page_id", "label": "Trang", "required": False,
                     "pattern": "^[1-9][0-9]{0,19}$"}),
)
ISSUES = {"FADS-1234": {"key": "FADS-1234", "issuetype": "Service Request",
                        "summary": "Tra đơn"}}
PAGES = {"900101": {"id": "900101", "title": "Mẫu", "space": "TADS"}}
SPACES = {"TADS", "ABC"}


@pytest.fixture
def calls(monkeypatch):
    seen: list = []

    async def fake(conn, step, args, **kw):
        seen.append((step.tool, dict(args), kw))
        if step.tool == "jira_get_issue":
            if args["issue_key"].startswith("DENY-"):
                raise McpCallError("Không có quyền đọc ticket.", reason="not_permitted")
            if args["issue_key"].startswith("BOOM-"):
                raise RuntimeError("vault not set up")  # an unexpected fault
            if args["issue_key"].endswith("-TEST"):
                raise McpCallError("issue_key: does not match", reason="schema")
            if args["issue_key"] not in ISSUES:
                raise McpCallError("Không tìm thấy ticket.", reason="http")
            return ISSUES[args["issue_key"]]
        if step.tool == "confluence_get_page":
            if args["page_id"] == "500500":
                raise RuntimeError("worker bind failed")
            if args["page_id"] not in PAGES:
                raise McpCallError("Không tìm thấy trang.", reason="http")
            return PAGES[args["page_id"]]
        key = args["space_key"]
        hit = [s for s in SPACES if s.casefold() == key.casefold()]
        return {"start": 0, "size": len(hit), "spaces": [
            {"key": s, "name": s, "type": "global", "url": f"/spaces/{s}/overview"}
            for s in hit]}

    monkeypatch.setattr(slot_derive, "call_read_tool", fake)
    monkeypatch.setattr(slot_derive, "tenant_today", lambda tenant_id: date(2026, 10, 28))
    return seen


def _derive(text, given=None, declared=DECLARED, hosts=HOSTS):
    return slot_derive.prepare(
        None, SPECS, label="workflow:wf", tenant_id="t1", text=text, given=given,
        principal_token="tok", principal_sub="u1", declarations=declared,
        hosts_of=lambda tenant, name: hosts.get(name, frozenset()))


def _filled(text, **kw):
    derived = _derive(text, **kw)
    filled = derived.settle(fill_deterministic(SPECS, text, today=date(2026, 10, 28),
                                               given=derived.given))
    return derived, filled


# --- the url candidate ----------------------------------------------------------------

def test_a_link_is_one_url_value_and_nothing_inside_it_is_another():
    found = extract("xem https://jira.example.test/browse/TADS-65703/2026-10-01, nhé "
                    "TADS-1", today=date(2026, 10, 28))
    assert [f.value for f in found.urls] == [
        "https://jira.example.test/browse/TADS-65703/2026-10-01"]
    assert [f.value for f in found.tokens] == ["xem", "TADS-1"]  # «nhé» is no code (#2099)
    assert found.dates == () and found.numbers == ()


def test_a_ticket_link_no_longer_fills_an_issue_code_slot():
    spec = spec_from_input({"name": "issue_key", "pattern": "^[A-Z]+-[0-9]+$"})
    filled = fill_deterministic((spec,), "em cần quyền https://jira.example.test/browse/"
                                "TADS-65703", today=date(2026, 10, 28))
    assert filled.params == {}


def test_a_redaction_mark_ends_the_link():
    found = extract("https://wiki.example.test/pages/viewpage.action?pageId=«TAXID_1»",
                    today=date(2026, 10, 28))
    assert [f.value for f in found.urls] == [
        "https://wiki.example.test/pages/viewpage.action?pageId="]


# --- 8 link forms -----------------------------------------------------------------------

@pytest.mark.parametrize("link, expected", [
    (f"https://{JIRA}/browse/TADS-65703", {"jira_project": "TADS"}),
    (f"https://{JIRA}/browse/TADS-65703?focusedCommentId=10#c", {"jira_project": "TADS"}),
    (f"https://{JIRA}/projects/TADS/issues/TADS-1", {"jira_project": "TADS"}),
    ("http://JIRA.example.test:8443/browse/ABC-12.", {"jira_project": "ABC"}),
    (f"https://{WIKI}/display/TADS/Quy+trinh", {"space_key": "TADS"}),
    (f"https://{WIKI}/spaces/ABC/pages/987654/Title", {"space_key": "ABC",
                                                       "page_id": "987654"}),
    (f"https://{WIKI}/spaces/abc/overview", {"space_key": "ABC"}),
    (f"https://{WIKI}/pages/viewpage.action?pageId=900101", {"space_key": "TADS",
                                                            "page_id": "900101"}),
])
def test_eight_link_forms_give_the_declared_values(calls, link, expected):
    derived, filled = _filled(f"em cần quyền xem {link} giúp em")
    assert {k: v for k, v in filled.params.items()} == expected
    assert {filled.sources[k] for k in expected} == {slot_derive.SOURCE_LINK}
    assert derived.reasons == {}
    assert "username" not in filled.params


def test_a_host_the_tenant_did_not_declare_gives_nothing(calls):
    derived, filled = _filled("xem https://jira.other.test/browse/TADS-1 và "
                              "https://evil.test/display/TADS")
    assert filled.params == {} and derived.reasons == {} and calls == []


@pytest.mark.parametrize("link", [
    f"https://evil.test\\@{JIRA}/browse/TADS-1",   # a browser goes to evil.test (Pass 1)
    f"https://user@{JIRA}/browse/TADS-1",           # a link naming a user is not read
    f"https://{JIRA}.evil.test/browse/TADS-1",      # suffix
    f"https://x.{JIRA}/browse/TADS-1",              # another host
])
def test_a_spoofed_host_gives_nothing(calls, link):
    derived, filled = _filled(f"xem {link}")
    assert filled.params == {} and derived.reasons == {} and calls == []


def test_a_malformed_pattern_never_breaks_the_turn(calls):
    spec = spec_from_input({"name": "jira_project", "pattern": "([A-Z"})
    assert slot_derive._checked(spec, "TADS") is None  # refused, not re.error


# --- the declaration is checked when the pack is loaded (fail loud, Pass 1) -------------

def _pack_tools(effects="read", level="L0"):
    decl = {"effects": effects, "delegation_level": level}
    return {("confluence", "confluence_get_page"): decl,
            ("confluence", "confluence_list_spaces"): decl}


def test_the_pack_check_accepts_a_declared_read():
    from services.runtime.workforce_seed.pack_checks import check_derive_declarations

    check_derive_declarations({"inputs": [{"name": "space_key", DERIVE_KEY: D_SPACE},
                                          {"name": "page_id", DERIVE_KEY: D_PAGE}]},
                              _pack_tools())


@pytest.mark.parametrize("raw, tools, words", [
    ({"from_url": {"hosts_config": "jira"}}, {}, "không khai cách lấy"),
    (D_SPACE, {}, "does not declare"),
    (D_SPACE, None, "không phải công cụ đọc"),
])
def test_the_pack_check_refuses_a_bad_declaration(raw, tools, words):
    from services.runtime.workforce_seed.pack_checks import check_derive_declarations

    tools = _pack_tools(effects="write", level="L3") if tools is None else tools
    with pytest.raises(ValueError, match=words):
        check_derive_declarations({"inputs": [{"name": "x", DERIVE_KEY: raw}]}, tools)


def test_no_declared_host_means_nothing_is_read(calls):
    derived, filled = _filled(f"xem https://{JIRA}/browse/TADS-1", hosts={})
    assert filled.params == {}


def test_hosts_come_from_the_tenant_setting(monkeypatch):
    stored = {"intent.derive_hosts.jira": f"{JIRA}, Jira2.example.test:8080 bad_host!"}
    monkeypatch.setattr(intent_config, "_tenant_text", lambda key, t: stored.get(key))
    assert intent_config.derive_hosts("t1", "jira") == frozenset(
        {JIRA, "jira2.example.test:8080"})
    assert intent_config.derive_hosts("t1", "confluence") == frozenset()
    assert intent_config.derive_hosts("t1", "../x") == frozenset()


# --- reads as the requester -------------------------------------------------------------

def test_a_page_link_reads_the_space_as_the_requester_once(calls):
    text = (f"xem https://{WIKI}/pages/viewpage.action?pageId=900101 và "
            f"https://{WIKI}/pages/viewpage.action?pageId=900101")
    _, filled = _filled(text)
    assert filled.params["space_key"] == "TADS"
    assert [c[0] for c in calls] == ["confluence_get_page", "confluence_list_spaces"]
    assert calls[0][2] == {"tenant_id": "t1", "principal_token": "tok",
                           "principal_sub": "u1", "worker_id": None}  # no conn: no worker


def test_a_link_that_cannot_be_read_is_not_replaced_by_a_word(calls):
    text = f"xem XYZ https://{WIKI}/display/NOPE"  # "XYZ" alone fits the space slot
    space = (SPECS[2],)
    assert fill_deterministic(space, text, today=date(2026, 10, 28)).params == {
        "space_key": "XYZ"}  # what the text filler would take on its own
    derived = slot_derive.prepare(
        None, space, label="workflow:wf", tenant_id="t1", text=text, given=None,
        principal_token="tok", declarations=DECLARED,
        hosts_of=lambda tenant, name: HOSTS.get(name, frozenset()))
    filled = derived.settle(fill_deterministic(space, text, today=date(2026, 10, 28),
                                               given=derived.given))
    assert filled.params == {} and "space_key" in derived.reasons


def test_a_failed_read_leaves_the_slot_asked_with_a_reason(calls):
    derived, filled = _filled(f"xem https://{WIKI}/pages/viewpage.action?pageId=404404")
    assert "space_key" not in filled.params
    assert derived.reasons["space_key"] == (  # plain words; the system text goes to the log
        "Em chưa đọc được link anh chị gửi lúc này nên chưa biết «Space Confluence» — "
        "anh chị nhập giúp em.")
    assert filled.params == {"page_id": "404404"}  # the id itself is in the link


def test_an_unexpected_fault_of_a_link_read_never_breaks_the_turn(calls, metered, caplog):
    with caplog.at_level("ERROR", logger="agentos.runtime.intent.slot_derive"):
        derived, filled = _filled(f"xem https://{WIKI}/pages/viewpage.action?pageId=500500")
    assert "space_key" not in filled.params
    assert derived.reasons["space_key"].startswith("Em chưa đọc được link anh chị gửi lúc này")
    assert "worker bind failed" not in derived.reasons["space_key"]
    assert ("link", "error") in metered and "worker bind failed" in caplog.text


def test_a_space_the_system_does_not_list_is_not_taken(calls):
    derived, filled = _filled(f"xem https://{WIKI}/display/NOPE/Trang")
    assert "space_key" not in filled.params
    assert "không thấy «NOPE»" in derived.reasons["space_key"]


# --- ambiguity, conflicts, caller ---------------------------------------------------------

def test_two_links_naming_different_values_ask(calls):
    derived, filled = _filled(f"https://{JIRA}/browse/TADS-1 https://{JIRA}/browse/ABC-2")
    assert "jira_project" not in filled.params
    assert "nhiều «Project Jira»" in derived.reasons["jira_project"]


def test_two_links_naming_the_same_value_are_one(calls):
    _, filled = _filled(f"https://{JIRA}/browse/TADS-1 và https://{JIRA}/browse/TADS-2")
    assert filled.params == {"jira_project": "TADS"}


def test_the_link_wins_over_a_word_of_the_text(calls):
    _, filled = _filled(f"xem XYZ https://{WIKI}/display/ABC")  # "XYZ" fits space_key
    assert filled.params["space_key"] == "ABC"
    assert filled.sources["space_key"] == slot_derive.SOURCE_LINK


def test_a_caller_value_wins_over_the_link(calls):
    _, filled = _filled(f"https://{JIRA}/browse/TADS-1", given={"jira_project": "ABC"})
    assert filled.params["jira_project"] == "ABC"
    assert filled.sources["jira_project"] == slots.SOURCE_CALLER


def test_a_value_the_slot_refuses_is_not_taken(calls):
    derived, filled = _filled(f"https://{JIRA}/browse/tads-1")
    assert "jira_project" not in filled.params
    assert "không đúng định dạng" in derived.reasons["jira_project"]


def test_reasons_join_the_options_reasons_for_the_question(calls):
    derived, filled = _filled(f"https://{WIKI}/display/NOPE")
    refs = derived.context_refs(filled, {slot_options.REASONS_KEY: {"kind": "x"}})
    assert set(refs[slot_options.REASONS_KEY]) == {"kind", "space_key"}


# --- declarations: fail loud, never the login ---------------------------------------------

@pytest.mark.parametrize("raw", [
    {},
    {"from_url": {"path": ["/browse/{value}"]}},
    {"from_url": {"hosts_config": "jira", "path": ["browse/{value}"]}},
    {"from_url": {"hosts_config": "jira", "path": ["/browse/{_}"]}},
    {"from_url": {"hosts_config": "jira"}},
    {"from_url": {"hosts_config": "jira"}, "from_tool": {
        "server": "jira", "tool": "jira_get_user", "args": {"u": "{principal.username}"},
        "take": "/name"}},
    {"from_url": {"hosts_config": "jira"}, "from_tool": {
        "server": "jira", "tool": "t", "args": {"u": "{value}"}, "take": "name"}},
])
def test_a_malformed_declaration_is_refused(raw):
    with pytest.raises(DeriveSpecError):
        slot_derive.parse(raw)


def test_a_malformed_declaration_derives_nothing_at_turn_time(calls):
    derived = _derive(f"https://{JIRA}/browse/TADS-1",
                      declared={"jira_project": {"from_url": {"hosts_config": "jira"}}})
    assert derived.derived == () and derived.reasons == {}


def test_a_tool_that_is_not_a_no_approval_read_is_refused_before_any_call(monkeypatch):
    from services.runtime.tools import mcp_client_hub, mcp_options, mcp_policy

    monkeypatch.setattr(mcp_policy, "resolve_tool_policy", lambda conn, **kw: SimpleNamespace(
        effects="write", delegation_level="L1"))

    async def never(*a, **kw):
        raise AssertionError("the hub must not be called")

    monkeypatch.setattr(mcp_client_hub, "call_tool", never)
    step = slot_derive.parse(D_SPACE).steps[0]
    with pytest.raises(mcp_options.OptionsSourceError):
        slot_options._run(slot_derive.call_read_tool(
            None, step, {"page_id": "1"}, tenant_id="t1", principal_token="tok",
            principal_sub="u1"))


# --- R-21: an input read from another input's value (second pass) -----------------------

D_ISSUE = {"from_url": {"hosts_config": "jira", "path": ["/browse/{value}"]}}
D_PREFIX = {"from_slot": {"slot": "issue_key", "pattern": "^(?P<value>[A-Z][A-Z0-9_]*)-"}}
READ_ISSUE = {"server": "jira-requester-read", "tool": "jira_get_issue",
              "args": {"issue_key": "{slot.issue_key}"}}
D_TYPE = {"from_tool": [{**READ_ISSUE, "take": "/issuetype"}]}
D_SUMMARY = {"from_tool": [{**READ_ISSUE, "take": "/summary"}]}
TICKET = {"issue_key": D_ISSUE, "project_key": D_PREFIX, "issue_type": D_TYPE,
          "summary": D_SUMMARY}
TICKET_INPUTS = [
    {"name": "issue_key", "label": "Mã ticket Jira", "pattern": "^[A-Z][A-Z0-9_]+-[A-Z0-9]+$"},
    {"name": "project_key", "label": "Project Jira"},
    {"name": "issue_type", "label": "Loại ticket"},
    {"name": "summary", "label": "Tiêu đề", "required": False},
]
TICKET_SPECS = tuple(spec_from_input(i) for i in TICKET_INPUTS)


def _two_passes(text, given=None, declared=TICKET, specs=TICKET_SPECS):
    derived = _derive_with(specs, text, given, declared)
    filled = derived.settle(fill_deterministic(specs, text, today=date(2026, 10, 28),
                                               given=derived.given))
    from_slots = slot_derive.prepare_from_slots(specs, filled, reads=derived.reads)
    return from_slots, from_slots.settle(filled)


def _derive_with(specs, text, given, declared):
    return slot_derive.prepare(
        None, specs, label="workflow:wf", tenant_id="t1", text=text, given=given,
        principal_token="tok", principal_sub="u1", declarations=declared,
        hosts_of=lambda tenant, name: HOSTS.get(name, frozenset()))


def test_the_project_is_the_prefix_of_the_ticket_typed_in_the_sentence(calls):
    from_slots, filled = _two_passes("tra giúp em ticket FADS-1234",
                                     declared={"project_key": D_PREFIX})
    assert filled.params == {"issue_key": "FADS-1234", "project_key": "FADS"}
    assert filled.sources["project_key"] == slot_derive.SOURCE_SLOT
    assert from_slots.derived_from == {"project_key": "issue_key"}
    assert calls == []  # a prefix is read with no tool


def test_both_inputs_are_read_from_one_ticket_with_one_call(calls):
    from_slots, filled = _two_passes("tra giúp em ticket FADS-1234")
    assert filled.params == {"issue_key": "FADS-1234", "project_key": "FADS",
                             "issue_type": "Service Request", "summary": "Tra đơn"}
    assert {filled.sources[n] for n in ("project_key", "issue_type", "summary")} == {"slot"}
    assert [(c[0], c[1]) for c in calls] == [("jira_get_issue", {"issue_key": "FADS-1234"})]
    assert calls[0][2]["principal_token"] == "tok"  # as the requester
    assert from_slots.reasons == {}


def test_a_jira_link_fills_the_ticket_then_both_inputs_in_the_same_turn(calls):
    from_slots, filled = _two_passes(f"em cần xem https://{JIRA}/browse/FADS-1234")
    assert filled.params["issue_key"] == "FADS-1234"
    assert filled.sources["issue_key"] == slot_derive.SOURCE_LINK
    assert (filled.params["project_key"], filled.params["issue_type"]) == (
        "FADS", "Service Request")
    assert len(calls) == 1


@pytest.mark.parametrize("text", ["tra giúp em đơn này", "ticket fads-1234 nhé"])
def test_no_source_value_means_nothing_is_read(calls, text):
    from_slots, filled = _two_passes(text)
    assert filled.params == {} and from_slots.reasons == {} and calls == []


def test_a_source_that_does_not_fit_the_prefix_is_asked_with_a_reason(calls):
    from_slots, filled = _two_passes("x", given={"issue_key": "1234"},
                                     declared={"project_key": D_PREFIX})
    assert "project_key" not in filled.params and calls == []
    assert from_slots.reasons["project_key"] == (
        "Em không tra được «1234» nên chưa biết «Project Jira» — anh chị nhập giúp em.")


@pytest.mark.parametrize("key, reason", [
    ("FADS-404", "Em chưa đọc được «FADS-404» lúc này nên chưa biết «Loại ticket» — anh chị "
                 "nhập giúp em."),
    ("DENY-1", "Em chưa đọc được «DENY-1» bằng tài khoản của anh chị nên chưa biết «Loại "
               "ticket» — anh chị nhập giúp em. (Lưu kết nối ở «Kết nối của tôi» thì lần sau "
               "em tự điền.)"),
    ("FADS-TEST", "Em không tra được «FADS-TEST» nên chưa biết «Loại ticket» — anh chị nhập "
                  "giúp em."),
])
def test_a_ticket_that_cannot_be_read_leaves_the_type_asked(calls, key, reason):
    from_slots, filled = _two_passes(f"ticket {key}")
    assert filled.params["project_key"] == key.split("-")[0]  # the prefix still holds
    assert "issue_type" not in filled.params
    assert from_slots.reasons["issue_type"] == reason  # no system text
    refs = from_slots.context_refs({slot_options.REASONS_KEY: {"x": "y"}})
    assert {"x", "issue_type", "summary"} <= set(refs[slot_options.REASONS_KEY])


def test_a_typed_value_wins_over_the_derived_one(calls):
    _, filled = _two_passes("ticket FADS-1234",
                            given={"project_key": "OTHER", "issue_type": "Bug"})
    assert (filled.params["project_key"], filled.params["issue_type"]) == ("OTHER", "Bug")
    assert filled.sources["issue_type"] == slots.SOURCE_CALLER


def test_a_model_guess_gives_way_and_is_dropped_on_a_reason(calls):
    guessed = slots.SlotFill({"issue_key": "FADS-404", "issue_type": "Bug"},
                             {"issue_key": "text", "issue_type": slots.SOURCE_MODEL})
    reads = slot_derive.TurnReads(None, "workflow:wf", tenant_id="t1",
                                  principal_token="tok", declarations=TICKET)
    from_slots = slot_derive.prepare_from_slots(TICKET_SPECS, guessed, reads=reads)
    filled = from_slots.settle(guessed)
    assert "issue_type" not in filled.params and "issue_type" in from_slots.reasons


def test_a_model_guess_is_never_a_source(calls):
    guessed = slots.SlotFill({"issue_key": "FADS-1234"}, {"issue_key": slots.SOURCE_MODEL})
    reads = slot_derive.TurnReads(None, "workflow:wf", tenant_id="t1",
                                  principal_token="tok", declarations=TICKET)
    from_slots = slot_derive.prepare_from_slots(TICKET_SPECS, guessed, reads=reads)
    assert from_slots.values == {} and from_slots.reasons == {} and calls == []


@pytest.fixture
def metered(monkeypatch):
    from services.runtime.intent import metrics

    seen: list = []
    monkeypatch.setattr(metrics, "count",
                        lambda counter, **kw: seen.append((kw.get("source"), kw.get("outcome"))))
    return seen


def test_an_unexpected_read_fault_becomes_the_reason(calls, metered, caplog):
    with caplog.at_level("ERROR", logger="agentos.runtime.intent.slot_derive"):
        from_slots, filled = _two_passes("ticket BOOM-1")
    assert filled.params["project_key"] == "BOOM"  # no read needed: still filled
    assert from_slots.reasons["issue_type"] == (
        "Em chưa đọc được «BOOM-1» lúc này nên chưa biết «Loại ticket» — anh chị nhập giúp em.")
    assert ("slot", "error") in metered and "vault not set up" in caplog.text


def test_a_worker_lookup_fault_never_breaks_the_turn(calls, metered, monkeypatch):
    def broken(conn, label, *, tenant_id):
        raise RuntimeError("db down")

    monkeypatch.setattr(slot_derive, "workflow_worker", broken)
    from_slots, filled = _two_passes("ticket FADS-1234")
    assert "issue_type" not in filled.params and "issue_type" in from_slots.reasons
    assert calls == []


def test_a_declarations_fault_never_breaks_the_turn(metered):
    class Broken:
        def cursor(self):
            raise RuntimeError("db down")

    reads = slot_derive.TurnReads(Broken(), "workflow:wf", tenant_id="t1",
                                  principal_token="tok")
    filled = slots.SlotFill({"issue_key": "FADS-1"}, {"issue_key": slots.SOURCE_TEXT})
    assert slot_derive.prepare_from_slots(TICKET_SPECS, filled, reads=reads) == \
        slot_derive.FromSlots()
    assert metered == [("slot", "error")]


def test_a_malformed_declaration_is_metered_once_per_turn(calls, metered):
    bad = {**TICKET, "project_key": {"from_slot": {"slot": "issue_key", "pattern": "(["}}}
    _two_passes("ticket FADS-1234", declared=bad)  # no link: the slot pass meters it
    assert metered.count(("slot", "bad_declaration")) == 1
    metered.clear()
    bad = {**TICKET, "project_key": {"from_url": {"hosts_config": "jira"}}}
    _two_passes(f"https://{JIRA}/browse/FADS-1234", declared=bad)  # the link pass meters
    assert [m for m in metered if m[1] == "bad_declaration"] == [("link", "bad_declaration")]


def test_a_blank_form_value_is_no_value_so_it_is_read(calls):
    _, filled = _two_passes("", given={"issue_key": "FADS-1234", "project_key": "",
                                       "issue_type": " "})
    assert (filled.params["project_key"], filled.params["issue_type"]) == (
        "FADS", "Service Request")
    assert filled.sources["issue_type"] == slot_derive.SOURCE_SLOT


def _ticket_plan(text, given=None):
    from services.runtime.intent.plan import TargetSchema, compile_plan

    from_slots, filled = _two_passes(text, given=given)
    schema = TargetSchema(required=("issue_key", "project_key", "issue_type"),
                          optional=("summary",), source="workflow", fields=TICKET_SPECS)
    return compile_plan(label="workflow:wf", turn_id="t1", label_source="pinned",
                        confidence=1.0, schema=schema, inputs=filled.params,
                        context_refs=from_slots.context_refs(filled.context_refs()))


def _ticket_form(plan, submitted=None):
    from services.runtime.ai.chat_card_form import missing_form

    card = missing_form({"inputs": _with(**TICKET)}, plan, title="Tra ticket", text="",
                        today=date(2026, 10, 28), submitted=submitted)
    return {f["name"]: f for f in card["fields"]}


def test_the_form_lets_the_inputs_read_from_an_asked_ticket_be_left_blank(calls):
    plan = _ticket_plan("tra giúp em ticket")  # no ticket in the sentence
    assert plan.missing == ("issue_key", "project_key", "issue_type")  # never run blank
    fields = _ticket_form(plan)
    assert fields["issue_key"]["required"] is True and "note" not in fields["issue_key"]
    for name in ("project_key", "issue_type"):
        assert fields[name]["required"] is False
    # #2113: one note per source, on its first field — not repeated under each one.
    assert fields["project_key"]["note"] == (
        "Để trống ô này và «Loại ticket», em tự lấy từ «Mã ticket Jira».")
    assert "note" not in fields["issue_type"]


def test_a_ticket_sent_from_the_form_fills_the_blank_inputs(calls):
    plan = _ticket_plan("", given={"issue_key": "FADS-1234", "project_key": "",
                                   "issue_type": ""})
    assert plan.missing == ()
    assert (plan.params["project_key"], plan.params["issue_type"]) == (
        "FADS", "Service Request")


def test_a_ticket_that_cannot_be_read_asks_its_inputs_with_the_reason(calls):
    submitted = {"issue_key": "DENY-1", "project_key": "", "issue_type": ""}
    plan = _ticket_plan("", given=submitted)
    assert plan.missing == ("issue_type",)
    fields = _ticket_form(plan, submitted=submitted)
    assert fields["issue_type"]["required"] is True  # its source is given: asked as usual
    assert fields["issue_type"]["note"].startswith("Em chưa đọc được «DENY-1» bằng tài khoản")


def test_a_chain_is_not_read_at_turn_time(calls):
    chained = {**TICKET, "issue_type": {"from_slot": {"slot": "project_key",
                                                      "pattern": "(?P<value>.+)"}}}
    _, filled = _two_passes("ticket FADS-1234", declared=chained)
    assert "issue_type" not in filled.params


@pytest.mark.parametrize("raw", [
    {"from_slot": {"slot": "issue_key", "pattern": "([A-Z"}},
    {"from_slot": {"slot": "issue_key", "pattern": "^([A-Z]+)-"}},
    {"from_slot": {"slot": "issue key", "pattern": "(?P<value>.+)"}},
    {"from_tool": [{**READ_ISSUE, "args": {"k": "{value}"}, "take": "/x"}]},
    {"from_tool": [{**READ_ISSUE, "args": {"k": "{slot.issue_key}-{query.x}"},
                    "take": "/x"}]},
    {**D_ISSUE, **D_PREFIX, "from_tool": [{**READ_ISSUE, "args": {"k": "{value}"},
                                           "take": "/x"}]},
    # R-21 review: a slot step that can never run (no value is set before it)
    {"from_tool": [{**READ_ISSUE, "args": {"issue_key": "{slot.issue_key}", "t": "{value}"},
                    "take": "/x"}]},
    {"from_tool": [{**READ_ISSUE, "take": "/x", "verify": True}]},
])
def test_a_malformed_slot_declaration_is_refused(raw):
    with pytest.raises(DeriveSpecError):
        slot_derive.parse(raw)


def test_a_value_set_by_an_earlier_slot_step_may_be_used():
    derive = slot_derive.parse({"from_tool": [
        {**READ_ISSUE, "take": "/issuetype"},
        {**READ_ISSUE, "args": {"issue_key": "{slot.issue_key}", "t": "{value}"},
         "take": "/x"}]})
    assert len(derive.slot_steps) == 2


def test_a_slot_declaration_needs_no_link():
    derive = slot_derive.parse(D_TYPE)
    assert derive.hosts_config == "" and derive.steps == ()
    assert derive.sources == ("issue_key",) and len(derive.all_steps) == 1


def _with(**declared):
    return [{**i, DERIVE_KEY: declared[i["name"]]} if i["name"] in declared else i
            for i in TICKET_INPUTS]


def test_the_pack_check_accepts_the_ticket_envelope():
    from services.runtime.workforce_seed.pack_checks import check_derive_declarations

    tools = {("jira-requester-read", "jira_get_issue"): {"effects": "read",
                                                         "delegation_level": "L0"}}
    check_derive_declarations({"inputs": _with(**TICKET)}, tools)
    with pytest.raises(ValueError, match="does not declare"):
        check_derive_declarations({"inputs": _with(**TICKET)}, {})


@pytest.mark.parametrize("declared, words", [
    ({"project_key": {"from_slot": {"slot": "ticket", "pattern": "(?P<value>.+)"}}},
     "không phải đầu vào"),
    ({"project_key": D_PREFIX, "issue_type": {"from_slot": {
        "slot": "project_key", "pattern": "(?P<value>.+)"}}}, "dây chuyền"),
    ({"project_key": {"from_slot": {"slot": "project_key", "pattern": "(?P<value>.+)"}}},
     "dây chuyền"),
])
def test_the_seed_check_refuses_an_unknown_source_or_a_chain(declared, words):
    from services.runtime.workforce_seed.pack_checks import check_derive_declarations

    with pytest.raises(ValueError, match=words):
        check_derive_declarations({"inputs": _with(**declared)}, {})


def test_the_confirm_card_names_the_input_a_value_was_read_from():
    from services.runtime.ai import chat_cards

    plan = SimpleNamespace(params={"issue_key": "FADS-1234", "project_key": "FADS",
                                   "summary": "Tra đơn"},
                           context_refs={"slot_sources": {"issue_key": "text",
                                                          "project_key": "slot",
                                                          "summary": "slot"},
                                         "slot_derived_from": {"project_key": "issue_key"}},
                           plan_hash="h", turn_id="t", label="workflow:wf")
    card = chat_cards.confirm_from_plan(plan, definition={"inputs": TICKET_INPUTS})
    rows = {r["value"]: r["label"] for r in card["rows"]}
    assert rows["FADS"] == "Project Jira (em suy ra từ «Mã ticket Jira» — anh chị kiểm lại)"
    assert rows["Tra đơn"] == "Tiêu đề" + chat_cards.AUTO_FILLED_SUFFIXES["slot"]


# --- through the gateway (PG) --------------------------------------------------------------

TENANT = "fptshop"


class DatNM11:
    username = "DatNM11"
    departments = ("ops",)
    tenant_id = TENANT
    roles = ("finance.operator",)
    groups = ()
    domain = "ops"
    is_admin = False


@pytest.fixture
def derive_db(pg_conn, monkeypatch, calls):
    import json

    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent.schema_ddl import apply_to

    apply_to(pg_conn, get_embedding_dim())
    inputs = [
        {"name": "username", "label": "Tài khoản", "max_length": 128},
        {"name": "jira_project", "label": "Project Jira", "required": False,
         "pattern": "^[A-Z][A-Z0-9_]{1,9}$", DERIVE_KEY: D_PROJECT},
        {"name": "space_key", "label": "Space Confluence", "required": False,
         "pattern": "^~?[A-Z][A-Z0-9_]{0,63}$", DERIVE_KEY: D_SPACE},
    ]
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
            " visibility, status, definition_json) VALUES ('wf_access', %s, 'Xin quyền',"
            " '', %s, 'tenant', 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
            (TENANT, "finance.lead", json.dumps({"inputs": inputs})))
    pg_conn.commit()
    monkeypatch.setattr(slots, "tenant_today", lambda tenant_id, now=None: date(2026, 10, 28))
    monkeypatch.setattr(intent_config, "derive_hosts",
                        lambda tenant, name: HOSTS.get(name, frozenset()))
    return pg_conn


def _turn(conn, text, inputs=None):
    return intent_gateway.gateway_turn(
        conn, principal=DatNM11(), surface="cowork", text=text, tenant_id=TENANT,
        chosen_label="workflow:wf_access", inputs=inputs, audit=False,
        principal_token="tok")


def test_the_gateway_reads_the_project_from_the_link_and_asks_the_account(derive_db):
    outcome = _turn(derive_db, f"em cần quyền xem https://{JIRA}/browse/TADS-65703")
    assert outcome.outcome == intent_gateway.OUTCOME_CLARIFY
    assert outcome.plan.params == {"jira_project": "TADS"}
    assert outcome.plan.missing == ("username",)  # never the login (DatNM11)
    assert outcome.plan.context_refs["slot_sources"] == {"jira_project": "link"}


def test_the_gateway_asks_the_space_with_the_reason_when_the_read_fails(derive_db):
    outcome = _turn(derive_db, f"xem https://{WIKI}/pages/viewpage.action?pageId=404404",
                    inputs={"username": "31184"})
    assert outcome.outcome == intent_gateway.OUTCOME_PLAN
    assert outcome.plan.params == {"username": "31184"}
    assert "Space Confluence" in outcome.plan.context_refs[
        slot_options.REASONS_KEY]["space_key"]


def test_the_redactor_keeps_links_and_account_codes(derive_db):
    for text in (f"em cần quyền xem https://{JIRA}/browse/TADS-65703 cho tài khoản 31184",
                 f"em cần quyền xem https://{WIKI}/display/TADS/Trang tài khoản DatNM11",
                 f"em cần quyền xem https://{WIKI}/pages/viewpage.action?pageId=900101"):
        redacted, _, blocked = intent_gateway._guard_and_redact(
            derive_db, text, surface="cowork", tenant_id=TENANT, turn_id="turn_t")
        assert not blocked and redacted == text


@pytest.mark.parametrize('code,page', [('TBhZF', '341383244'), ('FjLqBg', '116011542')])
def test_opt_in_confluence_tiny_binding(code, page):
    raw = {'from_url': {'hosts_config': 'confluence', 'decoder': 'confluence_tiny'},
           'from_tool': [{'server': 'confluence', 'tool': 'confluence_get_page',
                          'args': {'page_id': '{query.pageId}'}, 'take': '/space'}]}
    assert slot_derive.link_bindings(f'https://{WIKI}/x/{code}', slot_derive.parse(raw),
                                     HOSTS['confluence']) == {'query.pageId': page}

@pytest.mark.parametrize('code,page', [('TBhZF', '341383244'), ('FjLqBg', '116011542')])
def test_tiny_link_page_id_becomes_the_value_of_a_query_input(code, page):
    """#3103: an input declaring ``query: "pageId"`` (no from_tool) is filled with the page id
    decoded from ``/x/<code>`` — the query fallback runs AFTER the decoder."""
    derive = slot_derive.parse({'from_url': {'hosts_config': 'confluence',
                                             'decoder': 'confluence_tiny', 'query': 'pageId'}})
    bound = slot_derive.link_bindings(f'https://{WIKI}/x/{code}', derive, HOSTS['confluence'])
    assert bound == {'query.pageId': page, 'value': page}
    plain = f'https://{WIKI}/pages/viewpage.action?pageId=900101'
    assert slot_derive.link_bindings(plain, derive, HOSTS['confluence'])['value'] == '900101'

@pytest.mark.parametrize('path', ['/x/TBhZFA', '/x/!', '/x/TBhZF/extra'])
def test_tiny_link_noncanonical_code_still_binds_nothing(path):
    derive = slot_derive.parse({'from_url': {'hosts_config': 'confluence',
                                             'decoder': 'confluence_tiny', 'query': 'pageId'}})
    assert slot_derive.link_bindings(f'https://{WIKI}{path}', derive,
                                     HOSTS['confluence']) is None
