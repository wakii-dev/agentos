"""Capability Registry + capability cards (spec capability-registry-orchestrator).

* :mod:`.registry` — read projection over workers / workflows / skills / MCP tools,
  filtered by ``intent.context.allowed_labels`` (T-4).
* :mod:`.cards` — card generation, review, intent index (T-4b); DDL in
  :mod:`.cards_ddl`; deterministic renderers in :mod:`.card_render`; hand-written
  system cards in :mod:`.system_cards`.

Kept import-light on purpose: ``migrations`` imports :mod:`.cards_ddl` at boot.
"""
