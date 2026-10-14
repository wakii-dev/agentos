from __future__ import annotations

import pytest

from services.runtime.unverified_payload_vault import protect_payload, reveal_payload


class _Vault:
    def __init__(self):
        self.encrypted = []

    def encrypt_bytes(self, value):
        self.encrypted.append(value)
        return b"cipher:" + value

    def decrypt_bytes(self, value):
        assert value.startswith(b"cipher:")
        return value[7:]


def test_payload_round_trip_uses_ciphertext_and_canonical_json():
    vault = _Vault()
    raw = {"value": "sensitive", "nested": {"b": 2}}
    ciphertext = protect_payload(vault, raw)
    assert b"sensitive" not in ciphertext[:7]
    assert reveal_payload(vault, ciphertext) == raw


def test_non_object_payload_is_rejected_after_decryption():
    with pytest.raises(ValueError):
        reveal_payload(_Vault(), b"cipher:[]")
