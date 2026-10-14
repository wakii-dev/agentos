"""Opaque, tamper-evident cursor primitives for stable ER-2 row ordering."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass


class InvalidCursor(ValueError):
    pass


@dataclass(frozen=True, slots=True, order=True)
class RowPosition:
    status_rank: int
    key_token: str
    row_id: str


def derive_cursor_secret(root_secret: str) -> bytes:
    """Domain-separate a configured root secret for reconciliation cursors."""
    if not root_secret:
        raise ValueError("cursor root secret must be non-empty")
    return hmac.new(
        root_secret.encode("utf-8"),
        b"agentops/reconciliation-cursor/v1",
        hashlib.sha256,
    ).digest()


def encode_cursor(position: RowPosition, secret: bytes) -> str:
    if not secret:
        raise ValueError("cursor secret must be non-empty")
    payload = json.dumps(
        [position.status_rank, position.key_token, position.row_id],
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode()
    signature = hmac.new(secret, payload, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(payload + signature).decode().rstrip("=")


def decode_cursor(value: str, secret: bytes) -> RowPosition:
    if not value or not secret:
        raise InvalidCursor("cursor and secret must be non-empty")
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        payload, signature = raw[:-32], raw[-32:]
        if len(signature) != 32 or not hmac.compare_digest(
            signature, hmac.new(secret, payload, hashlib.sha256).digest()
        ):
            raise InvalidCursor("invalid cursor signature")
        rank, key_token, row_id = json.loads(payload)
        if type(rank) is not int or not isinstance(key_token, str) or not isinstance(row_id, str):
            raise InvalidCursor("invalid cursor payload")
        return RowPosition(rank, key_token, row_id)
    except InvalidCursor:
        raise
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise InvalidCursor("malformed cursor") from exc
