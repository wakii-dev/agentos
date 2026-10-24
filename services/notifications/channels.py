"""Notification channel registry — DATA (spec teach-compose-v2 D-9 / R-8c).

Which channels a taught process may send through, and the phrases a person uses to name
each one. The compose v2 governance rule F (``process_ir.governance``) keeps a notification
only when its evidence sentence names a channel listed here, and composes one from an
instruction clause that names it; a channel this registry does not list is never invented.

Keys are the channel ids the notify step delivers through (``service.py`` — FPT Chat).
Phrases are compared accent- and case-folded on word boundaries by the reader, so one
spelling per wording is enough. Adding a channel = adding a row here (and its sender).
"""
from __future__ import annotations

from types import MappingProxyType
from typing import Mapping

#: ``{channel id: phrases that name it}`` — read-only.
CHANNEL_PHRASES: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "fptchat": ("FPT Chat", "FPTChat"),
})

__all__ = ["CHANNEL_PHRASES"]
