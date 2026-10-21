"""TD-0272 — ``kb_conversation.user_sub`` stores ``Principal.username``.

The column name says "sub" but every writer and ownership check uses ``username``. Mixing
the two (one route writing ``p.sub``, another comparing ``p.username``) would lock a user
out of their own conversations, or worse, match a different identity. Until the identity
key is decided (ADR-0056) and the column renamed, this pins ONE key on every KB route.
"""
from __future__ import annotations

import ast
import inspect

import pytest

from services.api import _kb_chat_contract, routes_kb_chat


def _principal_attrs(module) -> set[str]:
    """Attributes read off a ``p`` (Principal) name anywhere in ``module``."""
    tree = ast.parse(inspect.getsource(module))
    return {node.attr for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == "p"}


@pytest.mark.parametrize("module", [routes_kb_chat, _kb_chat_contract])
def test_kb_routes_key_ownership_by_username_only(module):
    attrs = _principal_attrs(module)
    assert "username" in attrs
    assert "sub" not in attrs, f"{module.__name__} reads p.sub — user_sub holds username"


def test_conversation_writer_passes_username():
    src = inspect.getsource(routes_kb_chat)
    assert "user_sub=p.username" in src
