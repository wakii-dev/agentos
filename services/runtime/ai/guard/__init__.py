"""Platform content-guardrail layer (spec ``docs/specs/llm-guardrails.html``).

Harness component: **Security** + **Validation** + **Governance**. A single
module every conversational surface (KB chat, teams chat, chat_worker, …) calls so
topic safety is enforced in ONE place, not per-surface (R-1, rules.md §4.5).

Stage 1 (this package so far):

* :mod:`policy_store` — ``guard_policy`` is DATA (categories × action × surface ×
  tenant), seeded from :data:`default_policy.json`, resolved tenant-override →
  platform-default → fixture, cached via ``sot_cache`` (R-2).
* :mod:`prompt` — the guard-model system/user prompts are GENERATED from the
  policy categories + allow examples (not hand-written elsewhere), plus a
  fail-closed JSON verdict parser (R-11/R-12).

``check_input`` / ``check_output`` (the ``GuardVerdict`` contract in the spec
§Design) are the engine entry points every conversational surface calls; they
sit on top of the policy store + prompt modules above.
"""

from .engine import GuardVerdict
from .guard_plane_input import check_input, check_output

#: Surface identifiers passed to ``check_input`` / ``check_output`` — the policy
#: lookup key, the metric label and the ``guard_event.surface`` value. Centralised
#: here so a surface name is spelled ONCE (no stray string literals per caller).
SURFACE_KB_CHAT = "kb_chat"
#: The team-building assistant (``services.runtime.ai.chat_worker``; its
#: ``CHAT_FEATURE`` is ``"teams_chat"``) — ONE engine serving both the "teams chat"
#: route and what the spec calls the ``chat_worker`` surface (R-1).
SURFACE_TEAMS_CHAT = "teams_chat"
#: The RAI Cowork desktop client's chat turn (``POST /chat``). Its guard calls
#: live in the surface adapter ``services.runtime.ai.surface_cowork``, which
#: wraps BOTH directions: ``check_input`` on the person's verbatim text (before
#: redaction, so the guard sees what was really said) and ``check_output`` on the
#: answer the turn is about to stream.
SURFACE_COWORK = "cowork"

#: The registry of conversational surfaces that MUST run the input guard (R-1,
#: rules.md §4.5: topic safety lives in ONE layer every surface calls, never
#: per-surface). Maps the surface id → the importable module that owns the call,
#: so a contract test (``services/tests/test_guard_surfaces.py``) can assert each
#: entry really calls ``guard.check_input`` — a new surface cannot silently skip
#: the guard. ``teams_chat`` (the spec's ``chat_worker`` surface) routes through the
#: ``chat_worker_guard`` adapter module (split out of the ``chat_worker`` engine for
#: the 500-LOC guardrail), which is where its guard calls live.
#: The Intent Gateway (``services.runtime.intent.gateway``) — the routing door the
#: chat surfaces and ``fptchat`` / ``a2a`` turns pass through (TD-0440). It calls
#: ``check_input`` with the CALLER's surface id; registered here so the contract test
#: keeps that call from being dropped.
SURFACE_INTENT = "intent"
#: The end-of-run narrative pushed into the owner's chat as the ``run_result`` card text
#: (spec teach-recorded-workflow-e2e R-14). No person types into it, but the model reads
#: user-authored labels (step titles, workflow name) and its sentence reaches the chat,
#: so both directions are guarded — fail-CLOSED (a fault holds the sentence).
#: Rule-clarification turns (R-9, ``check_rule``) are NOT a new surface: they are turns
#: of ``teams_chat`` and pass its guard.
SURFACE_RUN_SUMMARY = "run_summary"
#: The KB chat run recap (spec kb-chat-run-recap): a model summary of a chat-started run,
#: posted as its own message after the ``run_result``. The model reads step outputs and
#: errors (data from tools) and its text reaches the chat, so both directions are guarded,
#: fail-CLOSED, in ``services.runtime.ai.run_recap``.
SURFACE_RUN_RECAP = "run_recap"
#: Content a digital worker is about to send OUT of the company to a vendor SaaS (a
#: public post, a comment reply, a message to one customer — spec mcp-external-gateway
#: R-6). No person types into it, so there is no input turn to judge: the guard runs on
#: the outbound text only, fail-CLOSED, with its own per-surface policy row
#: (``surface_policies.json`` → ``external_publish``, layered on ``default_policy.json``).
#: Owned by the egress guard ``services.runtime.tools.mcp_egress_guard``, which runs it
#: before any byte leaves.
SURFACE_EXTERNAL_PUBLISH = "external_publish"

CONVERSATIONAL_SURFACES: dict[str, str] = {
    SURFACE_KB_CHAT: "services.runtime.ai.kb_answer",
    SURFACE_TEAMS_CHAT: "services.runtime.ai.chat_worker_guard",
    SURFACE_COWORK: "services.runtime.ai.surface_cowork",
    SURFACE_INTENT: "services.runtime.intent.gateway",
    SURFACE_RUN_SUMMARY: "services.runtime.ai.run_summary_narrative",
    SURFACE_RUN_RECAP: "services.runtime.ai.run_recap",
    SURFACE_EXTERNAL_PUBLISH: "services.runtime.tools.mcp_egress_guard",
}

#: Registered surfaces that emit NO model-generated text (platform-authored cards and
#: copy only), so there is nothing for ``check_output`` to judge. Membership is
#: checked, not trusted: ``test_guard_surfaces`` fails if such a surface's package
#: ever calls a model, at which point it needs an output guard. EMPTY since #1607: the
#: Intent Gateway's light-tier slot fill (``intent.slot_model``) proposes values shown
#: on the plan card, so it runs ``check_output`` itself and ``intent`` is guarded both ways.
INPUT_ONLY_SURFACES: frozenset[str] = frozenset()

#: Registered surfaces with NO person-typed input turn (text the platform composed and is
#: about to send out), so there is nothing for ``check_input`` to judge — the output
#: guard is mandatory instead. Checked, not trusted: ``test_guard_surfaces`` requires
#: each such surface's module to call ``check_output``.
OUTPUT_ONLY_SURFACES: frozenset[str] = frozenset({SURFACE_EXTERNAL_PUBLISH})

__all__ = [
    "CONVERSATIONAL_SURFACES",
    "GuardVerdict",
    "INPUT_ONLY_SURFACES",
    "OUTPUT_ONLY_SURFACES",
    "SURFACE_COWORK",
    "SURFACE_EXTERNAL_PUBLISH",
    "SURFACE_INTENT",
    "SURFACE_KB_CHAT",
    "SURFACE_RUN_RECAP",
    "SURFACE_RUN_SUMMARY",
    "SURFACE_TEAMS_CHAT",
    "check_input",
    "check_output",
]
