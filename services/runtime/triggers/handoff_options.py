"""The optional per-step switches of a ``handoff`` step — ONE list (#2376).

``activities.handoff_compile`` emits them into the compiled step and
``triggers.workflows.handoff_payload`` forwards every one that is set to
``start_handoff``. Before this list a switch the payload did not name (``single_card``,
``business_keys``) was silently dropped, so the run-time never saw it. Pure module: it is
imported by workflow (sandboxed) code.
"""
from __future__ import annotations

OPTION_KEYS: tuple[str, ...] = (
    "single_card", "business_keys",   # #2259: one open card per item
    "allow_reentry",                  # #2373: continuation boundary
    "rerun_on_target_upgrade",        # #2379: a newer target re-runs a finished hand
    "rerun_limit_per_day",            # #2375: daily cap on automatic re-hands of an item
    "on_no_handback",                 # #2517: what the child does when it hands nothing back
)

__all__ = ["OPTION_KEYS"]
