"""SR-10 shared policy and final write boundary regressions; no infrastructure."""
from __future__ import annotations

import asyncio
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.api._approval_options import excluded_problems
from services.runtime.activities import mcp_call
from services.runtime.tools import mcp_client_hub as hub
from services.runtime.tools import option_exclusions as exclusions
from services.runtime.tools.mcp_options import OptionsSourceError, parse_source, pick

POLICY = {"option_exclusions": {"system_groups": [
    r"^Access\ Control\ Assistance\ Operators$", r"^account\ operators$"]}}
SOURCE = {"server": "s", "tool": "groups", "items": "/groups", "value": ".", "label": ".",
          "exclude_policy": "system_groups"}
RULE = {"group": {"exclude_policy": "system_groups"}}


@pytest.mark.parametrize("group", ["account operators", " ACCOUNT   Operators ",
                                   "Access Control Assistance Operators"])
def test_one_policy_filters_picker_amendment_and_precheck(group):
    src = parse_source(SOURCE, default_server=None, definition=POLICY)
    assert pick({"groups": [group, "business"]}, src)[0].value == "business"
    allowed = {"group": ({}, {"x-agentos-options-from": SOURCE})}
    # No list fetch: the picker may be down and a typed value is still refused.
    assert "group" in excluded_problems(allowed, {"group": (None, group)}, POLICY)
    with pytest.raises(exclusions.ExclusionError, match="Excluded"):
        exclusions.validate_constraints(POLICY, RULE, {"group": group})
    exclusions.validate_constraints(POLICY, RULE, {"group": "business"})


@pytest.mark.parametrize("policies", [{}, {"system_groups": []},
                                      {"system_groups": ["["]}, {"system_groups": "x"}])
def test_invalid_reference_refuses_picker_amendment_and_precheck(policies):
    definition = {"option_exclusions": policies}
    with pytest.raises(OptionsSourceError):
        parse_source(SOURCE, default_server=None, definition=definition)
    allowed = {"group": ({}, {"x-agentos-options-from": SOURCE})}
    assert excluded_problems(allowed, {"group": (None, "business")}, definition)
    with pytest.raises(exclusions.ExclusionError):
        exclusions.validate_constraints(definition, RULE, {"group": "business"})


class Connection:
    def cursor(self):
        return nullcontext(SimpleNamespace())


def setup_hub(monkeypatch, definition, *, zone="internal"):
    from services.runtime.workflow_versions import runtime_load, store

    monkeypatch.setattr(store, "pinned_definition_for_run", lambda cur, run: definition)
    monkeypatch.setattr(runtime_load, "live_definition", lambda *a: pytest.fail("live fallback"))
    policy = SimpleNamespace(server_key="s", tool_name="grant", tenant_id="t", zone=zone,
                             is_write=True, input_schema={"type": "object"},
                             output_schema=None, token_strategy="user")
    monkeypatch.setattr(hub, "resolve_tool_policy", lambda *a, **kw: policy)
    monkeypatch.setattr(hub, "with_usage_strategy", lambda conn, p, **kw: p)
    auth = AsyncMock(return_value=hub.CallIdentity(kind="user", token="token"))
    dial = AsyncMock(return_value=({"ok": True}, 200))
    monkeypatch.setattr(hub, "_resolve_token", auth)
    monkeypatch.setattr(hub, "_dial", dial)
    monkeypatch.setattr(hub, "resolve_file_inputs", lambda c, p, a, **kw: a)
    if zone == "external":
        from services.runtime.tools import mcp_external_call, mcp_provenance
        monkeypatch.setattr(mcp_external_call, "guard_write", lambda *a, **kw: {})
        monkeypatch.setattr(mcp_provenance, "wrap_output", lambda s, o: o)
    return auth, dial


def invoke(arguments):
    """The hub as ``mcp_call`` reaches it: the constraints of the engine's ``_step_config``."""
    from services.runtime.workflow_versions import store

    step = next(s for s in store.pinned_definition_for_run(None, "r")["steps"]
                if s["id"] == "grant")
    return asyncio.run(hub.call_tool(Connection(), tenant_id="t", server_key="s",
                                    tool_name="grant", arguments=arguments,
                                    run_id="r", workflow_id="w", usage_id="grant",
                                    step_config=step.get("config")))


def definition(rule=RULE):
    return {**POLICY, "steps": [{"id": "grant", "config": {"input_constraints": rule}}]}


@pytest.mark.parametrize("zone", ["internal", "external"])
@pytest.mark.parametrize("group", ["account operators", " Access  Control Assistance Operators "])
def test_hub_blocks_actual_role_fallback_before_auth_or_write(monkeypatch, zone, group):
    auth, dial = setup_hub(monkeypatch, definition(), zone=zone)
    with pytest.raises(hub.McpCallError, match="Excluded") as err:
        invoke({"group": group})
    assert err.value.reason == "not_permitted"
    auth.assert_not_called()
    dial.assert_not_called()


def test_policy_mutation_changes_both_picker_and_actual_write(monkeypatch):
    for patterns, expected in [([r"^account operators$"], ["business"]),
                               ([r"^business$"], ["account operators"])]:
        defn = definition()
        defn["option_exclusions"] = {"system_groups": patterns}
        src = parse_source(SOURCE, default_server=None, definition=defn)
        assert [c.value for c in pick({"groups": ["account operators", "business"]}, src)] == expected
        _, dial = setup_hub(monkeypatch, defn)
        assert invoke({"group": expected[0]}).output == {"ok": True}
        dial.assert_awaited_once()
        with pytest.raises(hub.McpCallError):
            invoke({"group": next(g for g in ["account operators", "business"] if g not in expected)})


def test_no_metadata_leaves_arguments_results_and_errors_unchanged(monkeypatch):
    _, dial = setup_hub(monkeypatch, {"steps": [{"id": "grant"}]})
    args = {"group": "account operators", "other": ["unchanged"]}
    assert invoke(args).output == {"ok": True}
    assert dial.call_args.args[1] == args
    original = hub.McpCallError("upstream failure", reason="http")
    # Refusal at the existing authentication door is unchanged too.
    hub._resolve_token.side_effect = original
    with pytest.raises(hub.McpCallError) as err:
        invoke(args)
    assert err.value is original
    assert args == {"group": "account operators", "other": ["unchanged"]}


def test_copied_permission_provenance_is_required_and_checked():
    rules = {"source_group": {"exclude_policy": "system_groups", "value_from": "read.group"}}
    with pytest.raises(exclusions.ExclusionError, match="Excluded"):
        exclusions.validate_constraints(POLICY, rules, {"permission": "read"},
                                        values={"read": {"group": "account operators"}})
    with pytest.raises(exclusions.ExclusionError, match="Missing"):
        exclusions.validate_constraints(POLICY, rules, {"permission": "read"})
    exclusions.validate_constraints(POLICY, rules, {}, values={"read": {"group": "business"}})


def test_legacy_literal_exclude_does_not_gain_whitespace_normalization():
    src = parse_source({**SOURCE, "exclude_policy": "system_groups"},
                       default_server=None, definition=POLICY)
    assert src.policy_patterns
    legacy = {k: v for k, v in SOURCE.items() if k != "exclude_policy"}
    legacy["exclude"] = ["^account operators$"]
    assert pick({"groups": ["account  operators", "business"]},
                parse_source(legacy, default_server=None))[0].value == "account  operators"


@pytest.mark.parametrize("conn,run", [(None, "r"), ("conn", None)])
def test_a_declared_constraint_the_hub_cannot_resolve_refuses(monkeypatch, conn, run):
    auth, dial = setup_hub(monkeypatch, {"steps": []})
    with pytest.raises(hub.McpCallError, match="Cannot resolve") as err:
        asyncio.run(hub.call_tool(Connection() if conn else None, tenant_id="t",
                                  server_key="s", tool_name="grant",
                                  arguments={"group": "business"}, run_id=run,
                                  usage_id="grant",
                                  step_config={"input_constraints": RULE}))
    assert err.value.reason == "not_permitted"
    auth.assert_not_called()
    dial.assert_not_called()


class _Untouchable:
    def cursor(self):
        pytest.fail("an undeclared write touched the database")


def test_an_undeclared_write_makes_zero_extra_queries(monkeypatch):
    """P2-4: no ``input_constraints`` ⇒ the hub's DB trace is exactly HEAD's (here: none,
    the policy/strategy/file seams are stubbed), even on a constrained workflow."""
    from services.runtime.workflow_versions import runtime_load, store

    _, dial = setup_hub(monkeypatch, definition())
    monkeypatch.setattr(store, "pinned_definition_for_run", lambda *a: pytest.fail("pinned"))
    monkeypatch.setattr(runtime_load, "live_definition", lambda *a: pytest.fail("live"))
    out = asyncio.run(hub.call_tool(_Untouchable(), tenant_id="t", server_key="s",
                                    tool_name="grant", arguments={"group": "business"},
                                    run_id="r", workflow_id="w", usage_id="grant"))
    assert out.output == {"ok": True}
    dial.assert_awaited_once()


def test_mcp_call_hands_the_step_config_constraints_to_the_hub(monkeypatch):
    """The engine dispatches ``_step_config`` (workflow.py/executor.py); ``mcp_call``
    hands exactly it to the hub, which reads its ``input_constraints`` (or none)."""
    seen = []

    async def call_tool(conn, **kw):
        seen.append(kw["step_config"])
        raise hub.McpCallError("stop", reason="http")

    from services.runtime.tools import mcp_approval_audit, mcp_credential_gate
    from services.runtime.tools import mcp_external_call, mcp_soft_read

    monkeypatch.setattr(hub, "call_tool", call_tool)
    monkeypatch.setattr(mcp_call, "activity_connection", lambda ctx, s: nullcontext(None))
    monkeypatch.setattr(mcp_call, "_claim_or_reuse", lambda *a, **kw: None)
    monkeypatch.setattr(mcp_call, "_finish", lambda *a, **kw: None)
    monkeypatch.setattr(mcp_call, "activity_audit", lambda *a, **kw: None)
    monkeypatch.setattr(mcp_external_call, "zone_lookup", lambda c, t: lambda s: "internal")
    monkeypatch.setattr(mcp_external_call, "egress_context_for", lambda *a, **kw: None)
    monkeypatch.setattr(mcp_approval_audit, "gating_approval", lambda *a, **kw: None)
    monkeypatch.setattr(mcp_credential_gate, "acting_identity", lambda *a, **kw: None)
    monkeypatch.setattr(mcp_soft_read, "degrade_now", lambda *a: False)
    # b97e86e5 (#2352): the run-fault door reads the ledger first; no fault in this run.
    monkeypatch.setattr(mcp_call, "hold_write_after_fault", lambda *a, **kw: None)
    ctx = {"store": object(), "run_id": "r", "vars": {"chain": "t"}, "vault": object(),
           "principal_token": "tok"}
    for config in [{"input_constraints": RULE}, {}, None]:
        with pytest.raises(Exception):
            asyncio.run(mcp_call.mcp_call(ctx, server="s", tool="grant", step_id="grant",
                                          arguments={"group": "x"}, run_id="r",
                                          compiled_effects="write", _step_config=config))
        assert seen.pop() == config


@pytest.mark.parametrize("rule", ["bad", {"group": {}}, {"group": {"exclude_policy": "missing"}}])
def test_hub_invalid_constraint_fails_before_write(monkeypatch, rule):
    auth, dial = setup_hub(monkeypatch, definition(rule))
    with pytest.raises(hub.McpCallError) as err:
        invoke({"group": "business"})
    assert err.value.reason == "not_permitted"
    auth.assert_not_called()
    dial.assert_not_called()


def test_hub_copied_group_checks_amended_provenance(monkeypatch):
    from services.runtime import approval_amendments

    rules = {"source": {"exclude_policy": "system_groups", "value_from": "like_group"}}
    auth, dial = setup_hub(monkeypatch, definition(rules))
    monkeypatch.setattr(approval_amendments, "rows_for", lambda *a, **kw: [
        {"input": "like_group", "new": "account operators"}])

    class Cursor:
        def execute(self, *args):
            pass

        def fetchone(self):
            return {"inputs_json": {"like_group": "business"}}

        def fetchall(self):
            return []

    monkeypatch.setattr(Connection, "cursor", lambda self: nullcontext(Cursor()))
    with pytest.raises(hub.McpCallError, match="Excluded"):
        invoke({"permission": "read"})
    auth.assert_not_called()
    dial.assert_not_called()


def test_api_paging_ignores_exact_key_search_and_returns_composite_label(monkeypatch):
    from services.api import _approval_options as api
    from services.runtime.tools import mcp_options
    from services.tests.test_mcp_options import SPACE_SOURCE

    calls = []

    async def call(conn, **kw):
        calls.append(kw["arguments"])
        assert kw["keep_items"] == {"declared": "metadata"}
        return SimpleNamespace(output={"results": [{"key": "ENG", "name": "Engineering"}],
                                       "size": 1})

    from services.runtime import session_vault
    monkeypatch.setattr(session_vault, "runtime_vault", lambda: object())
    monkeypatch.setattr(hub, "call_tool", call)
    monkeypatch.setattr(mcp_options, "owner_usage", lambda *a, **kw: None)
    from services.runtime.tools import mcp_policy
    monkeypatch.setattr(mcp_policy, "resolve_tool_policy", lambda *a, **kw: SimpleNamespace(
        effects="read", delegation_level="L0"))
    store = SimpleNamespace(_conn=lambda: nullcontext(None))
    result = asyncio.run(api._tool_choices(
        store, {**SPACE_SOURCE, "keep_items": {"declared": "metadata"}},
        tenant_id="t", query="engineering", token="token", sub="u",
        owner_of={"run": {}, "definition": {}, "approval_step": "approve"}))
    assert result == [mcp_options.Choice("ENG", "Engineering (ENG)")]
    assert calls == [{"start": 0, "limit": 25}]


def test_api_response_exposes_scan_cap_even_with_no_matches(monkeypatch):
    from services.api import _approval_options as api
    from services.runtime import approval_amendments
    from services.runtime.tools.mcp_options import OptionPage
    from services.runtime.workers import membership
    from services.tests.test_mcp_options import SPACE_SOURCE

    monkeypatch.setattr(api, "_context", lambda *a: ({"run_id": "r"}, {}))
    monkeypatch.setattr(approval_amendments, "editable_inputs", lambda *a: {
        "space": ({}, {"x-agentos-options-from": SPACE_SOURCE})})
    monkeypatch.setattr(membership, "worker_of_run", lambda *a: None)
    monkeypatch.setattr(api, "_bound", lambda *a: ({}, []))
    page = OptionPage()
    page.has_more, page.reason = True, "More results / refine query"
    monkeypatch.setattr(api, "_tool_choices", AsyncMock(return_value=page))
    response = asyncio.run(api.choices(None, {"step_id": "approve"}, "space",
                                      query="missing", token=None, sub="u"))
    assert response == {"items": [], "has_more": True, "reason": page.reason}


# ── review P1-2: the card TEXT names suggestions through the same policy ──────

def _card_step(suggested="${plan.rows.0.holders}", policy="system_groups"):
    source = {**SOURCE, **({"exclude_policy": policy} if policy else {})}
    if not policy:
        source.pop("exclude_policy")
    return {"payload": {"why": f"Gợi ý: «{suggested}»; khác: ${{other}}",
                        "fallback": "Có: ${plan.rows.0.holders || 'không có'}"},
            "editable_inputs": [{"name": "group", "suggested": suggested,
                                 "x-agentos-options-from": source}]}


def _render(step, vars_, definition=POLICY):
    from services.runtime.workflow_resolve import _resolve

    return exclusions.card_text(step, vars_, definition, _resolve)


ENVELOPE = {"plan": {"rows": {"__kind__": "agentos.frame_envelope/v1", "columns": ["holders"],
                              "records": [{"holders": [" ACCOUNT  operators", "business"]}]}},
            "other": "account operators"}


def test_the_card_text_shows_suggestions_through_the_pickers_policy():
    card = _render(_card_step(), ENVELOPE)
    assert card["why"] == "Gợi ý: «business»; khác: account operators"  # only suggestions
    assert card["fallback"] == "Có: business"
    # only system groups suggested ⇒ the fallback names it empty, never the system group
    only = {"plan": {"rows": [{"holders": ["Access Control Assistance Operators"]}]}}
    assert _render(_card_step(), only)["fallback"] == "Có: không có"


def test_a_suggestion_with_no_policy_or_no_step_renders_exactly_as_before():
    step = _card_step(policy=None)
    payload, vars_ = exclusions.card_view(step, ENVELOPE, POLICY)
    assert payload is step["payload"] and vars_ is ENVELOPE
    assert "ACCOUNT  operators" in _render(step, ENVELOPE)["why"]
    bare = {"payload": {"why": "${plan}"}}
    assert exclusions.card_view(bare, ENVELOPE, POLICY) == (bare["payload"], ENVELOPE)


def test_an_unresolvable_policy_shows_no_suggestion_rather_than_an_unfiltered_one():
    assert _render(_card_step(), ENVELOPE, {})["why"] == "Gợi ý: «»; khác: account operators"


# ── delta P2: a policy on the WORKFLOW INPUT (entry carries no source) binds both renderers ──

def _input_policy_definition(policy):
    source = {**SOURCE, "exclude_policy": policy}
    return {**POLICY, "inputs": [{"name": "group", "type": "string",
                                  "x-agentos-options-from": source}],
            "steps": [{"id": "approve", "type": "approval", "payload": {
                "why": "Gợi ý: «${s.groups}»"},
                "editable_inputs": [{"name": "group", "suggested": "${s.groups}"}]}]}


def _input_policy_fields(monkeypatch, definition, board):
    from services.api import _approval_options as api
    from services.runtime import approval_amendments
    from services.runtime.ai import chat_run_followup

    monkeypatch.setattr(api, "_context", lambda *a: ({"run_id": "r"}, definition))
    monkeypatch.setattr(approval_amendments, "effective_inputs", lambda *a: {})
    monkeypatch.setattr(chat_run_followup, "blackboard", lambda *a: (board, None))
    store = SimpleNamespace(list_steps=lambda run_id: [])
    return api.editable_fields(store, {"run_id": "r", "step_id": "approve"})


INPUT_POLICY_CASES = pytest.mark.parametrize(("policy", "shown"), [
    ("system_groups", ["business"]),  # a valid input-level policy filters
    ("missing", []),                   # declared but unresolvable ⇒ no candidate at all
])
BOARD = {"s": {"groups": ["account operators", "business"]}}


@INPUT_POLICY_CASES
def test_an_input_level_policy_filters_the_card_text(policy, shown):
    definition = _input_policy_definition(policy)
    assert excluded_problems(  # the refusal already resolved entry-else-input
        {"group": ({"name": "group"}, definition["inputs"][0])},
        {"group": (None, "account operators")}, definition)
    card = _render(definition["steps"][0], BOARD, definition)
    assert card["why"] == f"Gợi ý: «{', '.join(shown)}»"


@INPUT_POLICY_CASES
def test_an_input_level_policy_filters_the_editable_chips(monkeypatch, policy, shown):
    definition = _input_policy_definition(policy)
    [field] = _input_policy_fields(monkeypatch, definition, BOARD)
    assert field["suggested"] == shown
