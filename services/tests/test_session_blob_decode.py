"""decode_session_blob — the single vault-blob decoder shared by the recording /
portal-fetch paths (was triplicated as json.loads(blob.decode(...)))."""
from __future__ import annotations

from services.runtime.session_vault import decode_session_blob


def test_decodes_bytes_and_str():
    assert decode_session_blob(b'{"cookies": [1, 2]}') == {"cookies": [1, 2]}
    assert decode_session_blob('{"cookies": []}') == {"cookies": []}


def test_empty_or_garbage_returns_empty_dict_not_raise():
    assert decode_session_blob(None) == {}
    assert decode_session_blob(b"") == {}
    assert decode_session_blob(b"not json") == {}
    assert decode_session_blob(b'"a string, not an object"') == {}  # non-dict JSON
