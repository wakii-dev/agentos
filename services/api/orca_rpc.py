"""Orca runtime RPC — Python port of the former ``orca-bridge/`` TS service.

Wire format verified against orca ``src/cli/runtime/connection/transport.ts`` +
``runtime-rpc-envelope.ts`` (smoke-tested against the live Wakii runtime):
request  ``{"id", "authToken", "method", "params"}`` + ``\n`` over the runtime
unix socket; response ``{"id","ok":true,"result","_meta":{"runtimeId"}}`` |
``{"id","ok":false,"error":{"code","message"}}`` | ``{"_keepalive":true}``.
1MB frame cap, 30s idle/call timeout, runtimeId must match the bootstrap
metadata file (``orca-runtime.json``).

Exposed by ``app.py`` as ``POST /rpc/<method>`` (unary, 1:1 with the orca
method catalog). Streaming → SSE (spec T-6) and PTY/binary → WS pass-through
are later tasks; caller scope is pinned per auth (spec R-3) — the runtime
enforces its own per-method permissions.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from services.api.config import get_bridge_scope, get_bridge_token, get_orca_user_data_path

logger = logging.getLogger("agentos.api.orca_rpc")

_FRAME_CAP = 1_048_576
_IDLE_TIMEOUT_S = 30.0

# ── Runtime discovery (mirrors orca runtime-bootstrap.ts) ───────────────────


@dataclass(frozen=True)
class RuntimeMeta:
    runtime_id: str
    auth_token: str
    unix_endpoint: str


def _user_data_candidates() -> list[Path]:
    env = get_orca_user_data_path()
    if env:
        return [Path(env)]
    home = Path.home()
    return [
        home / "Library" / "Application Support" / "wakii",
        home / "Library" / "Application Support" / "orca",
    ]


def read_runtime_meta() -> RuntimeMeta:
    for directory in _user_data_candidates():
        path = directory / "orca-runtime.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        transports = raw.get("transports") or []
        unix = next((t["endpoint"] for t in transports if t.get("kind") == "unix"), None)
        if unix:
            return RuntimeMeta(
                runtime_id=str(raw["runtimeId"]),
                auth_token=str(raw["authToken"]),
                unix_endpoint=str(unix),
            )
    raise RuntimeError(
        "orca-runtime.json not found — is the orca runtime running? "
        "(set ORCA_USER_DATA_PATH to override)"
    )


# ── RPC client ──────────────────────────────────────────────────────────────


class OrcaRpcError(Exception):
    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class OrcaRpcClient:
    """One persistent connection per event loop; NDJSON framing + pending map."""

    def __init__(self, meta: RuntimeMeta | None = None) -> None:
        self._meta = meta
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._pending: dict[str, asyncio.Future[Any]] = {}
        self._buffer = b""
        self._pump_task: asyncio.Task[None] | None = None

    def _meta_or_load(self) -> RuntimeMeta:
        if self._meta is None:
            self._meta = read_runtime_meta()
        return self._meta

    async def _ensure_connection(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        if self._reader is not None and self._writer is not None:
            return self._reader, self._writer
        meta = self._meta_or_load()
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_unix_connection(meta.unix_endpoint, limit=_FRAME_CAP), _IDLE_TIMEOUT_S
        )
        self._pump_task = asyncio.get_running_loop().create_task(self._pump())
        return self._reader, self._writer

    async def _pump(self) -> None:
        """Read frames, route to pending futures. Runs until EOF/error."""
        reader = self._reader
        assert reader is not None
        try:
            while True:
                try:
                    line = await asyncio.wait_for(reader.readline(), _IDLE_TIMEOUT_S)
                except ValueError:
                    # Frame vượt stream limit — drain tới newline, bỏ frame, giữ kết nối.
                    while b"\n" not in self._buffer:
                        chunk = await asyncio.wait_for(reader.read(_FRAME_CAP), _IDLE_TIMEOUT_S)
                        if not chunk:
                            break
                        self._buffer += chunk
                    self._buffer = b""
                    continue
                if not line:  # EOF
                    break
                self._buffer += line
                while b"\n" in self._buffer:
                    frame, self._buffer = self._buffer.split(b"\n", 1)
                    self._on_frame(frame)
                if len(self._buffer) > _FRAME_CAP:
                    self._fail_all(OrcaRpcError("frame exceeded 1MB cap"))
                    break
        except asyncio.TimeoutError:
            self._fail_all(OrcaRpcError("runtime socket idle timeout (30s)"))
        except (ConnectionError, OSError) as exc:
            self._fail_all(OrcaRpcError(f"runtime socket error: {exc}"))
        finally:
            self._fail_all(OrcaRpcError("runtime socket closed"))
            await self._reset()

    def _on_frame(self, frame: bytes) -> None:
        try:
            msg = json.loads(frame)
        except json.JSONDecodeError:
            return  # non-JSON noise — ignore
        if not isinstance(msg, dict) or msg.get("_keepalive"):
            return
        msg_id = msg.get("id")
        fut = self._pending.pop(msg_id, None) if isinstance(msg_id, str) else None
        if fut is None or fut.done():
            return
        rpc_meta = msg.get("_meta") or {}
        if rpc_meta.get("runtimeId") and rpc_meta["runtimeId"] != self._meta_or_load().runtime_id:
            fut.set_exception(
                OrcaRpcError(
                    f"runtimeId mismatch: {rpc_meta['runtimeId']} != {self._meta_or_load().runtime_id}"
                )
            )
            return
        if msg.get("ok") is True:
            fut.set_result(msg.get("result"))
        elif msg.get("ok") is False:
            err = msg.get("error") or {}
            fut.set_exception(OrcaRpcError(err.get("message") or "runtime error", err.get("code")))
        else:
            fut.set_exception(OrcaRpcError("malformed envelope"))

    def _fail_all(self, exc: OrcaRpcError) -> None:
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(exc)
        self._pending.clear()

    async def _reset(self) -> None:
        if self._writer is not None:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except (ConnectionError, OSError):
                pass
        self._reader = None
        self._writer = None
        self._buffer = b""
        if self._pump_task is not None:
            self._pump_task = None

    async def call(
        self,
        method: str,
        params: Any = None,
        timeout_s: float = 30.0,
        envelope_extra: dict[str, Any] | None = None,
    ) -> Any:
        """``envelope_extra``: field top-level của envelope — vd orchestrationRequestId
        (mutation orca như agent.send REFUSE request không khoá idempotency)."""  # naming-ignore: tên RPC của orca
        reader, writer = await self._ensure_connection()
        msg_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[Any] = loop.create_future()
        self._pending[msg_id] = fut
        req = {
            "id": msg_id,
            "authToken": self._meta_or_load().auth_token,
            "method": method,
            "params": params,
            **(envelope_extra or {}),
        }
        writer.write((json.dumps(req) + "\n").encode("utf-8"))
        await writer.drain()
        try:
            return await asyncio.wait_for(fut, timeout_s)
        except asyncio.TimeoutError:
            self._pending.pop(msg_id, None)
            raise OrcaRpcError(f"runtime call {method} timed out after {timeout_s}s") from None

    async def aclose(self) -> None:
        self._fail_all(OrcaRpcError("client closed"))
        await self._reset()


# ── Caller auth (spec R-3: never expose owner scope raw over HTTP) ──────────

CALLER_SCOPES = ("owner", "mobile", "runtime-paired", "bot-share")


def bridge_token() -> str:
    return get_bridge_token()


def authenticate_bearer(header: str | None) -> tuple[bool, str]:
    """v0 static bearer; T-3 upgrades to Keycloak JWT + real callerScope."""
    token = bridge_token()
    value = re.sub(r"(?i)^Bearer\s+", "", header or "").strip()
    if not token or not value or value != token:
        return False, "mobile"
    scope = get_bridge_scope()
    return True, (scope if scope in CALLER_SCOPES else "mobile")


_client: OrcaRpcClient | None = None


def get_client() -> OrcaRpcClient:
    global _client
    if _client is None:
        _client = OrcaRpcClient()
    return _client
