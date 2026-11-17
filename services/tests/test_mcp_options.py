"""R-4 (spec leave-request-aegis) — choices of an input taken from a READ tool.

Red when reverted:
  * ``pick`` returns ``(value, label)`` from the tool output at the declared pointer;
    a pointer / field the output lacks, a duplicate label, or too many rows ⇒ error
    (never a guessed or truncated list);
  * ``load_options`` refuses a write tool or an approval-level read BEFORE any call,
    and calls the hub as the requester (token + ``compiled_effects="read"``);
  * the pack loader refuses a source that is a write / not declared by the pack;
  * a loaded slot maps a label (accent/case-insensitive) to its VALUE and names no
    value for a phrase outside the list;
  * a declared ``hint`` (spec run-form-options-datepicker R-2) needs ``field`` +
    ``format`` with exactly one ``{value}``; each choice carries its hint, an item
    lacking the field has none; without ``hint`` every choice's hint is ``None``.
Synthetic data only (fixture output, no real system).
"""
from __future__ import annotations

import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from services.runtime.intent.slots import KIND_ENUM, KIND_NONE, spec_from_input, spec_from_property
from services.runtime.tools import mcp_options
from services.runtime.tools.mcp_options import (
    MAX_OPTIONS, MAX_SOURCE_ROWS, OPTIONS_FROM_KEY, Choice, OptionsHint, OptionsSource,
    OptionsSourceError,
    load_options, parse_source, pick,
)
from services.tests._legacy_leave_pack import LEGACY_LEAVE_PACK_PATH

SOURCE = {"server": "hr-svc", "tool": "listTypes", "items": "/types",
          "value": "code", "label": "name"}
OUTPUT = {"owner": "x", "types": [{"code": "ODY", "name": "Phép năm"},
                                  {"code": "SCK", "name": "Nghỉ ốm"}]}


def _src(**over):
    return parse_source({**SOURCE, **over}, default_server=None)


# ── pick: the output is checked against the declaration ─────────────────────

def test_choices_are_read_at_the_pointer_in_the_system_order():
    assert pick(OUTPUT, _src()) == [("ODY", "Phép năm", None), ("SCK", "Nghỉ ốm", None)]
    assert all(c.hint is None for c in pick(OUTPUT, _src()))  # no ``hint``: as before

# ── hint: a note beside the label, display only (run-form-options-datepicker R-2) ──

HINT = {"field": "max", "format": "tối đa {value} ngày"}

def test_a_hint_is_read_per_item_and_an_item_without_it_has_none():
    output = {"types": [{"code": "ODY", "name": "Phép năm", "max": 12},
                        {"code": "SCK", "name": "Nghỉ ốm", "max": "30"},
                        {"code": "KL", "name": "Không lương"},
                        {"code": "X", "name": "Khác", "max": None}]}
    assert pick(output, _src(hint=HINT)) == [
        Choice("ODY", "Phép năm", "tối đa 12 ngày"), Choice("SCK", "Nghỉ ốm", "tối đa 30 ngày"),
        Choice("KL", "Không lương", None), Choice("X", "Khác", None)]

def test_a_hint_is_parsed_onto_the_source():
    assert _src(hint=HINT).hint == OptionsHint("max", "tối đa {value} ngày")
    assert _src().hint is None

@pytest.mark.parametrize("hint,expected", [
    ("max", "hint phải là một đối tượng"),
    ({"format": "tối đa {value} ngày"}, "hint thiếu field"),
    ({"field": "max"}, "hint thiếu format"),
    ({"field": 3, "format": "{value}"}, "hint thiếu field"),
    ({"field": "max", "format": "tối đa ngày"}, "đúng một {value}"),
    ({"field": "max", "format": "{value} / {value}"}, "đúng một {value}"),
])
def test_a_malformed_hint_is_refused(hint, expected):
    with pytest.raises(OptionsSourceError, match=re.escape(expected)):
        _src(hint=hint)


@pytest.mark.parametrize("output,expected", [
    ({"other": []}, "không có"),
    ({"types": {"code": "ODY"}}, "không phải danh sách"),
    ({"types": [{"code": "ODY"}]}, "thiếu trường 'name'"),
    ({"types": [{"code": None, "name": "Phép năm"}]}, "thiếu trường 'code'"),
    ({"types": ["ODY"]}, "không phải đối tượng"),
    ({"types": [{"code": "A", "name": "Phép"}, {"code": "B", "name": "phep"}]}, "trùng"),
    ({"types": []}, "không trả về"),
    ({"types": None}, "không trả về"),
])
def test_an_output_that_does_not_match_fails_loud(output, expected):
    with pytest.raises(OptionsSourceError) as err:
        pick(output, _src())
    assert expected in str(err.value)


def test_a_list_of_texts_is_its_own_values_and_labels_only_when_declared():
    """value/label ``"."`` (``ITSELF``): aegis ``jira_list_groups`` answers group NAMES
    (access-request-chat-self-service T-8). Without the declaration a text still fails."""
    texts = {"types": ["bo-fptshop", "DX all team"]}
    assert pick(texts, _src(value=mcp_options.ITSELF, label=mcp_options.ITSELF)) == [
        ("bo-fptshop", "bo-fptshop", None), ("DX all team", "DX all team", None)]
    for bad in ({"types": ["a", "A"]}, {"types": ["a", ""]}, {"types": [{"code": "a"}]}):
        with pytest.raises(OptionsSourceError):
            pick(bad, _src(value=mcp_options.ITSELF, label=mcp_options.ITSELF))
    with pytest.raises(OptionsSourceError, match="không phải đối tượng"):
        pick(texts, _src(value=mcp_options.ITSELF))  # only one side declared


def test_too_many_choices_is_an_error_not_a_truncation():
    rows = [{"code": f"C{i}", "name": f"Loại {i}"} for i in range(MAX_SOURCE_ROWS + 1)]
    with pytest.raises(OptionsSourceError, match="vượt giới hạn"):
        pick({"types": rows}, _src())


def test_a_real_list_longer_than_one_page_loads_whole():
    """#2027 — Confluence answered 179 groups and the card said "vượt giới hạn 100" for any
    search: the page size (MAX_OPTIONS) capped the source. The source loads whole; the
    card cuts a page with has_more (approval choices)."""
    texts = {"types": [f"group-{i:03d}" for i in range(179)]}
    got = pick(texts, _src(value=mcp_options.ITSELF, label=mcp_options.ITSELF))
    assert len(got) == 179 and got[-1].value == "group-178"
    assert MAX_OPTIONS < 179 <= MAX_SOURCE_ROWS


@pytest.mark.parametrize("raw,expected", [
    ("x", "đối tượng"),
    ({**SOURCE, "label": ""}, "thiếu label"),
    ({**SOURCE, "items": "types"}, "JSON pointer"),
    ({k: v for k, v in SOURCE.items() if k != "server"}, "thiếu server"),
])
def test_a_malformed_declaration_is_refused(raw, expected):
    with pytest.raises(OptionsSourceError, match=expected):
        parse_source(raw, default_server=None)


def test_a_tool_property_defaults_to_its_own_server():
    raw = {k: v for k, v in SOURCE.items() if k != "server"}
    assert parse_source(raw, default_server="own").server == "own"


# ── load_options: policy first, then ONE call as the requester ──────────────

def _policy(effects="read", level="L0"):
    return SimpleNamespace(effects=effects, delegation_level=level)


#: A stand-in vault (identity only: the stubbed call never reads it).
VAULT = object()


def _load(policy, output=OUTPUT):
    calls: list[dict] = []

    async def call(conn, **kw):
        calls.append(kw)
        return SimpleNamespace(output=output)

    result = asyncio.run(load_options(
        None, tenant_id="t1", source=_src(), principal_token="tok-user",
        principal_sub="u1", worker_id="wk1", vault=VAULT,
        resolve=lambda conn, **kw: policy, call=call))
    return result, calls


def test_a_read_source_is_called_as_the_requester():
    result, calls = _load(_policy())
    assert result == [("ODY", "Phép năm", None), ("SCK", "Nghỉ ốm", None)]
    assert calls == [{"tenant_id": "t1", "server_key": "hr-svc", "tool_name": "listTypes",
                      "arguments": {}, "principal_token": "tok-user", "principal_sub": "u1",
                      "worker_id": "wk1", "vault": VAULT, "compiled_effects": "read"}]


def test_a_source_without_a_vault_gets_the_runtime_vault(monkeypatch):
    """T-20: a caller holding no vault (approval card, chat) gets the runtime one — the
    hub's PAT / owner-secret doors refuse ``vault=None`` (red when the default goes)."""
    from services.runtime import session_vault

    monkeypatch.setattr(session_vault, "runtime_vault", lambda: VAULT)
    calls: list[dict] = []

    async def call(conn, **kw):
        calls.append(kw)
        return SimpleNamespace(output=OUTPUT)

    asyncio.run(load_options(None, tenant_id="t1", source=_src(), principal_token=None,
                             resolve=lambda conn, **kw: _policy(), call=call))
    assert calls[0]["vault"] is VAULT


@pytest.mark.parametrize("policy,expected", [
    (_policy("write", "L1"), "không phải công cụ đọc"),
    (_policy("read", "L3"), "cần duyệt"),
])
def test_a_write_or_approval_level_source_is_refused_before_any_call(policy, expected):
    with pytest.raises(OptionsSourceError, match=expected):
        _load(policy)


def test_a_policy_denial_is_a_source_error():
    from services.runtime.tools.mcp_policy import McpPolicyDenied

    def deny(conn, **kw):
        raise McpPolicyDenied("tắt", reason="tool_disabled")

    with pytest.raises(OptionsSourceError, match="tắt"):
        asyncio.run(load_options(None, tenant_id="t1", source=_src(), principal_token="t",
                                 resolve=deny))


# ── slots: the keyword is read from both contracts; labels map to values ────

def test_the_keyword_is_read_from_an_input_item_and_a_schema_property():
    item = spec_from_input({"name": "kind", "type": "string", OPTIONS_FROM_KEY: SOURCE})
    prop = spec_from_property("kind", {"type": "string", OPTIONS_FROM_KEY: SOURCE},
                              required=True)
    assert item.options_from == SOURCE and prop.options_from == SOURCE
    assert item.kind == KIND_NONE  # not loaded ⇒ never read from the text


def test_a_loaded_slot_maps_a_label_to_its_value_and_rejects_the_rest():
    spec = spec_from_input({"name": "kind", OPTIONS_FROM_KEY: SOURCE}).with_options(
        [(c.value, c.label) for c in pick(OUTPUT, _src())])
    assert spec.kind == KIND_ENUM
    assert spec.choice_for("phep NAM") == "ODY"
    assert spec.choice_for("SCK") == "SCK"
    assert spec.choice_for("Phép bay") is None


# ── pack check: a source is a read/L0 tool the pack declares ────────────────

def _pack_with_source(tmp_path, source):
    from services.runtime.workforce_seed.loader import PACK_DIR

    raw = json.loads(LEGACY_LEAVE_PACK_PATH.read_text())
    for item in raw["workflow"]["definition"]["inputs"]:
        if item["name"] == "leave_type":
            item[OPTIONS_FROM_KEY] = source
    target = tmp_path / "options.json"
    target.write_text(json.dumps(raw, ensure_ascii=False))
    return str(target)


READ_SOURCE = {"server": "lc-inside-service", "tool": "getLeaveTypes", "items": "/leaves",
               "value": "leaveTypeCode", "label": "leaveTypeName"}


def test_the_pack_loader_accepts_a_read_l0_source(tmp_path):
    from services.runtime.workforce_seed.loader import load_pack

    load_pack(_pack_with_source(tmp_path, READ_SOURCE))  # no raise


@pytest.mark.parametrize("over,expected", [
    ({"tool": "createLeaveRequest"}, "không phải công cụ đọc"),
    ({"tool": "notDeclared"}, "does not declare"),
    ({"server": "inside", "tool": "leave_balance"}, None),  # L1 read: allowed
    ({"value": ""}, "thiếu value"),
    ({"hint": {"field": "maxLeaveDays", "format": "tối đa ngày"}}, "đúng một"),
    ({"hint": {"field": "maxLeaveDays", "format": "tối đa {value} ngày"}}, None),
])
def test_the_pack_loader_refuses_a_source_that_is_not_a_declared_read(tmp_path, over,
                                                                      expected):
    from services.runtime.workforce_seed.loader import PackValidationError, load_pack

    path = _pack_with_source(tmp_path, {**READ_SOURCE, **over})
    if expected is None:
        load_pack(path)
        return
    with pytest.raises(PackValidationError, match=expected):
        load_pack(path)


def test_the_same_rule_decides_seed_and_call_time():
    assert mcp_options.source_tool_problem("read", "L2") is None
    assert mcp_options.source_tool_problem("read", "L3")
    assert mcp_options.source_tool_problem("write", "L0")
    assert isinstance(OptionsSource("s", "t", "/x", "v", "l"), OptionsSource)


# ── exclude: values a source never offers (GitLab #2052) ─────────────────────

GROUPS = {"types": ["administrators", "Domain Admins", "confluence-administrators",
                    "DNSAdmins", "Cert Publishers", "dx all team", "bo-fptshop"]}
TEXTS = {"value": mcp_options.ITSELF, "label": mcp_options.ITSELF}


def test_pick_drops_the_excluded_values_and_keeps_the_rest():
    src = _src(**TEXTS, exclude=["admin", "^cert publishers$"])
    assert [c.value for c in pick(GROUPS, src)] == ["dx all team", "bo-fptshop"]
    # without ``exclude`` nothing changes
    assert len(pick(GROUPS, _src(**TEXTS))) == len(GROUPS["types"])
    assert _src().exclude == ()


def test_excluded_is_a_case_insensitive_search_on_the_value():
    src = _src(**TEXTS, exclude=["admin", "^domain "])
    assert mcp_options.excluded(src, "administrators")
    assert mcp_options.excluded(src, "Confluence-ADMINISTRATORS")  # search, not fullmatch
    assert mcp_options.excluded(src, "Domain Users")               # anchored prefix, any case
    assert not mcp_options.excluded(src, "dx all team")
    assert not mcp_options.excluded(src, "my domain")              # ^ anchors the start
    assert not mcp_options.excluded(_src(**TEXTS), "administrators")  # none declared


def test_a_list_left_empty_by_exclude_is_the_empty_error():
    with pytest.raises(OptionsSourceError, match="không trả về"):
        pick({"types": ["administrators"]}, _src(**TEXTS, exclude=["admin"]))


@pytest.mark.parametrize("bad,expected", [
    ("admin", "exclude"),               # not a list
    (["admin", 3], "exclude"),          # not a list of texts
    ([""], "exclude"),                  # an empty pattern would ban everything
    ({"admin": 1}, "exclude"),
    (["admin", "(unclosed"], "sai cú pháp"),
])
def test_a_malformed_exclude_is_refused_naming_the_key(bad, expected):
    with pytest.raises(OptionsSourceError, match=expected) as err:
        _src(**TEXTS, exclude=bad)
    assert "exclude" in str(err.value)


# SR-10 R-5: opt-in paging, local key/name search, explicit incomplete scans.
SPACE_SOURCE = {"server": "confluence", "tool": "confluence_list_spaces", "items": "/results",
                "value": "key", "label": "name", "search": "space_key",
                "label_fields": ["name", "key"],
                "paging": {"start": "start", "limit": "limit",
                           "results": "/results", "size": "/size"}}


def _paged(rows, query="", *, cap=None, error=None):
    from services.runtime.tools.mcp_options import load_paged_options

    calls = []

    async def call(conn, **kw):
        calls.append(kw["arguments"])
        if error:
            raise error
        start, limit = kw["arguments"]["start"], kw["arguments"]["limit"]
        batch = rows[start:start + limit]
        return SimpleNamespace(output={"results": batch, "size": len(batch)})

    kwargs = {} if cap is None else {"target": cap}
    result = asyncio.run(load_paged_options(
        None, tenant_id="t", source=parse_source(SPACE_SOURCE, default_server=None),
        query=query, principal_token="token", vault=VAULT,
        resolve=lambda *a, **kw: _policy(), call=call, **kwargs))
    return result, calls


def test_paged_space_name_beyond_default_page_and_option_twenty():
    rows = [{"key": f"K{i}", "name": f"Space {i}"} for i in range(60)]
    rows[45]["name"] = "Engineering Knowledge"
    result, calls = _paged(rows, "engineering KNOW")
    assert result == [Choice("K45", "Engineering Knowledge (K45)")]
    assert not result.has_more and result.reason is None
    assert [c["start"] for c in calls] == [0, 25, 50]
    assert all(set(c) == {"start", "limit"} for c in calls)  # no name as spaceKey
    assert _paged(rows, "k45")[0] == result


def test_duplicate_space_names_have_distinct_key_labels():
    result, _ = _paged([{"key": "A", "name": "Same"}, {"key": "B", "name": "Same"}])
    assert result == [Choice("A", "Same (A)"), Choice("B", "Same (B)")]


def test_paged_empty_exhaustion_error_and_scan_cap_are_distinct():
    result, _ = _paged([])
    assert result == [] and not result.has_more and result.reason is None
    result, calls = _paged([{"key": f"K{i}", "name": str(i)} for i in range(1100)], "missing")
    assert result == [] and result.has_more and "refine query" in result.reason
    assert len(calls) == 40
    with pytest.raises(OptionsSourceError, match="cannot verify with this credential"):
        _paged([], error=OptionsSourceError("403: cannot verify with this credential"))


def test_enough_matches_stops_scan_with_more_results():
    rows = [{"key": f"K{i}", "name": str(i)} for i in range(100)]
    result, calls = _paged(rows, cap=21)
    assert len(result) == 25 and result.has_more and len(calls) == 1


@pytest.mark.parametrize("extra", [{"paging": {}}, {"paging": {"start": "start"}},
                                   {"label_fields": ["name"]}])
def test_malformed_paging_declaration_refuses(extra):
    with pytest.raises(OptionsSourceError):
        parse_source({**SPACE_SOURCE, **extra}, default_server=None)


def test_paged_source_remains_hashable_for_existing_slot_cache():
    src = parse_source(SPACE_SOURCE, default_server=None)
    cache = {src: "loaded"}
    assert cache[parse_source(SPACE_SOURCE, default_server=None)] == "loaded"
