"""AMS finished packs edited by hand (#2480): no longer draft + overlay.

The W1 overlay says it outright ("chỉ sửa ở finished pack", #2154 / #2378): W1-01 ships
35 steps on a 17-step draft, so every hand-off contract the finisher widens differs too.
The "finished == draft + overlay" invariant tests skip ONLY these packs, and
:func:`assert_still_hand_edited` keeps the list honest — a pack pulled back into its
draft/overlay must leave this list (the test turns red until it does), never a silent pass.
"""
from __future__ import annotations

ISSUE = "#2480"

#: stem → why it drifts. Remove an entry once its edits live in the draft/overlay.
HAND_EDITED_PACKS: dict[str, str] = {
    "ams-w1-ticket-coordination": "W1-01..04 steps, tables, mcp_servers edited in the pack",
    "ams-w2-order-payment-investigation": "W1-01 widened hand-off inputs; INC-21.1 voucher_code",
    "ams-w3-finance-reconciliation": "W1-01 widened hand-off inputs",
    "ams-w4-channel-integration-check": ("ams_w4_inc_02_3_conclusions 1.2.0 edited in the pack; "
                                         "INC-02.1 display-reading steps hand-synced (#3204)"),
    "ams-w5-customer-vaccination-data": "W1-01 widened hand-off inputs",
    "ams-w6-access-config-admin": "W1-01 widened hand-off inputs",
    "ams-w7-data-export": "W1-01 widened hand-off inputs",
}


def assert_still_hand_edited(stem: str, generated: object, shipped: object) -> None:
    """An exempted pack must still differ; once it matches, drop it from the list."""
    assert generated != shipped, (
        f"{stem} now equals draft + overlay — remove it from HAND_EDITED_PACKS ({ISSUE})")


__all__ = ["HAND_EDITED_PACKS", "ISSUE", "assert_still_hand_edited"]
